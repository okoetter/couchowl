"""Recommendations ("Because you liked A and D") and the titles still to rate.

Computed on every page view from the database, never from TMDB: the sources are the
titles the user liked (👍/👍👍), each with TMDB's recommendations stored on it
(Title.recommendations, see catalog.services.recommendations). Recommended titles that
aren't stored yet are shown from those basic data (name, poster, year, rating).

Score of a recommended title = sum over the sources recommending it of
rating weight / (1 + rank / RANK_STEP), rank = its position in that source's list
(0 = first). Then picked one by one, best first; each further pick whose main source (the
one that gave it the most points) was picked from before loses DIVERSITY_PENALTY per
earlier pick, so one liked title can't fill the page with its sequels. Ties go to the
better TMDB rating.

Shown on the search page ("Discover", for_you), as a daily pick on the dashboard (daily)
and, for one title instead of all liked ones, as "Similar titles" on its page (similar).
A detail page also says why the user might like the title (might_like).
"""

import hashlib
from collections import Counter
from dataclasses import dataclass

from django.db.models import Max
from django.db.models.functions import Lower
from django.utils import timezone
from django.utils.text import get_text_list
from django.utils.translation import gettext as _
from django.utils.translation import ngettext

from . import lists, services
from .models import (
    ListItem,
    MediaType,
    Rating,
    Title,
    UserSeries,
    WatchedEpisode,
    WatchedMovie,
)

# At most this many recommendations are shown
MAX_PICKS = 40
# The position in a source's list counts: the 6th title (rank 5) gets half the points
RANK_STEP = 5
# Each further pick from the same main source keeps 85 % of its score per earlier pick
DIVERSITY_PENALTY = 0.15
# "Rate": at most this many titles at once (an import can mark hundreds as watched)
MAX_TO_RATE = 50
# Dashboard: this many posters per day, drawn from the best DAILY_POOL recommendations
DAILY_PICKS = 6
DAILY_POOL = 18
# "Similar titles" on a detail page
MAX_SIMILAR = 6
# "You might like this because you liked …" on a detail page: names before "and 2 more"
MAX_REASON_NAMES = 5


@dataclass
class Pick:
    """A recommendation, a title to rate ("Discover" on the search page) or a similar title.

    Field names like SearchResult's, so the template tags `poster` and `rating` work.
    """

    media_type: str
    tmdb_id: int
    title: str
    year: int | None
    poster_path: str
    vote_average: float | None
    vote_count: int
    # "Because you liked “A” and “D”" (recommendations only)
    because: str = ""
    # "Because of “A”": the strongest source only, for the dashboard's narrow posters
    because_short: str = ""
    # "On your list “Watchlist”" (recommendations only)
    on_lists: str = ""
    # The user has watched it (similar titles only; the others leave these out)
    watched: bool = False

    @property
    def key(self) -> str:
        """Unique across movies and shows, e.g. "tv-70523" (like SearchResult.key)."""
        return f"{self.media_type}-{self.tmdb_id}"

    @property
    def media_type_label(self) -> str:
        return MediaType(self.media_type).label


def has_sources(user) -> bool:
    """Whether the user liked anything, i.e. whether there can be recommendations."""
    return Rating.objects.filter(user=user, value__gt=0).exists()


# --- Recommendations -------------------------------------------------------------------------


class _Candidate:
    """A recommended title while scoring: its points per source and its basic data."""

    def __init__(self, entry: dict):
        self.entry = entry
        self.names: dict[str, str] = {}
        self.posters: dict[str, str] = {}
        self.points: dict[int, float] = {}  # source title id → points

    def add(self, source_id: int, points: float, entry: dict) -> None:
        self.points[source_id] = self.points.get(source_id, 0) + points
        # Sources loaded in different languages bring different names and posters
        self.names |= _filled(entry.get("names"))
        self.posters |= _filled(entry.get("posters"))

    @property
    def score(self) -> float:
        return sum(self.points.values())

    @property
    def main_source(self) -> int:
        """The source that gave the most points (ties: the smaller id, to stay stable)."""
        return max(self.points, key=lambda source: (self.points[source], -source))

    @property
    def sources(self) -> list[int]:
        """Source title ids, the strongest first."""
        return sorted(self.points, key=lambda source: (-self.points[source], source))

    def sort_key(self, score: float) -> tuple:
        rating = self.entry.get("rating") or 0
        return (score, rating, self.entry.get("votes") or 0, -self.entry["id"])


def for_you(user, language: str, media_type: str | None = None) -> list[Pick]:
    """Up to MAX_PICKS recommendations for `user`, best first; `media_type` "movie"/"tv"
    or None for both. Names and posters in the best stored language for `language`.
    """
    known = _known_titles(user)
    sources = list(Rating.objects.filter(user=user, value__gt=0).select_related("title"))
    candidates: dict[tuple[str, int], _Candidate] = {}
    for rating in sources:
        for rank, entry in enumerate(rating.title.recommendations or []):
            key = (entry["type"], entry["id"])
            if key in known or (media_type and entry["type"] != media_type):
                continue
            candidate = candidates.get(key)
            if candidate is None:
                candidate = candidates[key] = _Candidate(entry)
            candidate.add(rating.title_id, _points(rating, rank), entry)

    picked = _pick(list(candidates.values()), MAX_PICKS)
    source_names = _names([rating.title for rating in sources], language)
    names_of_lists = _lists_of(user, [c.entry for c in picked])
    return [
        Pick(
            media_type=c.entry["type"],
            tmdb_id=c.entry["id"],
            title=_best(c.names, language),
            year=c.entry.get("year"),
            poster_path=_best(c.posters, language),
            vote_average=c.entry.get("rating"),
            vote_count=c.entry.get("votes") or 0,
            because=because_text([source_names[source] for source in c.sources]),
            because_short=_("Because of %(name)s") % {"name": _quoted(source_names[c.main_source])},
            on_lists=on_lists_text(names_of_lists.get((c.entry["type"], c.entry["id"]), [])),
        )
        for c in picked
    ]


def _points(rating: Rating, rank: int) -> float:
    """What a liked title gives to the title at position `rank` of its recommendations."""
    return rating.value / (1 + rank / RANK_STEP)


def might_like(user, title: Title, language: str) -> str:
    """ "You might like this because you liked “A”, “B” and “C”." for the page of `title`,
    the strongest sources first. Empty if no liked title recommends it, or if the user
    knows it already (the same rule as for_you).
    """
    key = (title.media_type, title.tmdb_id)
    points: dict[Title, float] = {}
    for rating in Rating.objects.filter(user=user, value__gt=0).select_related("title"):
        for rank, entry in enumerate(rating.title.recommendations or []):
            if (entry["type"], entry["id"]) == key:
                points[rating.title] = _points(rating, rank)
                break
    if not points or key in _known_titles(user):
        return ""
    sources = sorted(points, key=lambda source: (-points[source], source.pk))
    names = _names(sources, language)
    return might_like_text([names[source.pk] for source in sources])


def daily(user, language: str) -> list[Pick]:
    """The dashboard's pick of the day: DAILY_PICKS of the best DAILY_POOL
    recommendations, best first; the same all day, others tomorrow.

    Each title draws a number from user, day and title, and the smallest win. So when the
    pool changes during the day (a new rating), only the titles concerned are replaced; a
    random sample of the pool would be a completely different one.
    """
    today = timezone.localdate()

    def draw(pick: Pick) -> str:
        return hashlib.sha256(f"{user.pk}/{today}/{pick.key}".encode()).hexdigest()

    pool = for_you(user, language)[:DAILY_POOL]
    drawn = {pick.key for pick in sorted(pool, key=draw)[:DAILY_PICKS]}
    return [pick for pick in pool if pick.key in drawn]


def similar(user, title: Title, language: str) -> list[Pick]:
    """ "Similar titles" on the page of `title`: the first MAX_SIMILAR of TMDB's
    recommendations for it, in TMDB's order, whether the user rated anything or not.
    Watched ones stay (marked), those rated "not for me" are left out.
    """
    disliked = set(
        Rating.objects.filter(user=user, value=Rating.Value.DISLIKE).values_list(
            "title__media_type", "title__tmdb_id"
        )
    )
    entries = [
        entry
        for entry in title.recommendations or []
        if (entry["type"], entry["id"]) not in disliked
    ][:MAX_SIMILAR]
    picks = [
        Pick(
            media_type=entry["type"],
            tmdb_id=entry["id"],
            title=_best(_filled(entry.get("names")), language),
            year=entry.get("year"),
            poster_path=_best(_filled(entry.get("posters")), language),
            vote_average=entry.get("rating"),
            vote_count=entry.get("votes") or 0,
        )
        for entry in entries
    ]
    watched = lists.watched_keys(user, picks)
    for pick in picks:
        pick.watched = pick.key in watched
    return picks


def _pick(candidates: list[_Candidate], limit: int) -> list[_Candidate]:
    """Best first, with the penalty for picks from a main source that was picked before.

    The penalty only depends on the main source, so the best remaining candidate of each
    source is all that needs comparing (each source's queue is sorted by plain score).
    """
    queues: dict[int, list[_Candidate]] = {}
    for candidate in sorted(candidates, key=lambda c: c.sort_key(c.score), reverse=True):
        queues.setdefault(candidate.main_source, []).append(candidate)
    picked_from: Counter[int] = Counter()
    result = []
    while queues and len(result) < limit:

        def adjusted(source: int) -> tuple:
            head = queues[source][0]
            return head.sort_key(head.score * (1 - DIVERSITY_PENALTY) ** picked_from[source])

        source = max(queues, key=adjusted)
        result.append(queues[source].pop(0))
        picked_from[source] += 1
        if not queues[source]:
            del queues[source]
    return result


def _known_titles(user) -> set[tuple[str, int]]:
    """(type, TMDB ID) of what the user knows already, so it isn't recommended: watched
    movies, followed or started shows, and every rated title ("Okay" and 👎 too).
    """
    known = set(Rating.objects.filter(user=user).values_list("title__media_type", "title__tmdb_id"))
    known |= {
        (MediaType.MOVIE, tmdb_id)
        for tmdb_id in WatchedMovie.objects.filter(user=user).values_list(
            "title__tmdb_id", flat=True
        )
    }
    known |= {
        (MediaType.TV, tmdb_id)
        for tmdb_id in UserSeries.objects.filter(user=user, following=True).values_list(
            "title__tmdb_id", flat=True
        )
    }
    known |= {
        (MediaType.TV, tmdb_id)
        for tmdb_id in WatchedEpisode.objects.filter(user=user)
        .values_list("episode__season__show__tmdb_id", flat=True)
        .distinct()
    }
    return known


def _lists_of(user, entries: list[dict]) -> dict[tuple[str, int], list[str]]:
    """Names of the user's lists each of these titles is on, by (type, TMDB ID)."""
    items = (
        ListItem.objects.filter(
            user_list__user=user, title__tmdb_id__in={entry["id"] for entry in entries}
        )
        .order_by(Lower("user_list__name"))
        .values_list("title__media_type", "title__tmdb_id", "user_list__name")
    )
    names: dict[tuple[str, int], list[str]] = {}
    for media_type, tmdb_id, name in items:
        names.setdefault((media_type, tmdb_id), []).append(name)
    return names


def _filled(texts: dict[str, str] | None) -> dict[str, str]:
    """Without the languages TMDB has no name or poster for (stored as "")."""
    return {lang: text for lang, text in (texts or {}).items() if text}


def _best(texts: dict[str, str], language: str) -> str:
    """The text of the best language for `language` (see services.language_rank)."""
    if not texts:
        return ""
    return texts[min(texts, key=lambda lang: (services.language_rank(lang, language), lang))]


def _names(titles: list[Title], language: str) -> dict[int, str]:
    """Name of each stored title in the best stored language, by title id."""
    translations = services.best_translations(titles, language)
    return {
        title.pk: translations[title.pk].name if title.pk in translations else title.original_title
        for title in titles
    }


def _quoted(name: str) -> str:
    return _("“%(name)s”") % {"name": name}


def because_text(names: list[str]) -> str:
    """ "Because you liked “A” and “D”": the two strongest sources, then a count."""
    quoted = [_quoted(name) for name in names]
    if not quoted:
        return ""
    if len(quoted) == 1:
        return _("Because you liked %(first)s") % {"first": quoted[0]}
    if len(quoted) == 2:
        return _("Because you liked %(first)s and %(second)s") % {
            "first": quoted[0],
            "second": quoted[1],
        }
    more = len(quoted) - 2
    return ngettext(
        "Because you liked %(first)s, %(second)s and %(count)s more",
        "Because you liked %(first)s, %(second)s and %(count)s more",
        more,
    ) % {"first": quoted[0], "second": quoted[1], "count": more}


def might_like_text(names: list[str]) -> str:
    """ "You might like this because you liked “A”, “B” and “C”.": a detail page has room
    for more names than a row of "Discover" (MAX_REASON_NAMES, then a count).
    """
    parts = [_quoted(name) for name in names[:MAX_REASON_NAMES]]
    more = len(names) - MAX_REASON_NAMES
    if more > 0:
        parts.append(ngettext("%(count)s more", "%(count)s more", more) % {"count": more})
    # The number of names matters in German ("gefallen hat" / "gefallen haben")
    return ngettext(
        "You might like this because you liked %(names)s.",
        "You might like this because you liked %(names)s.",
        len(names),
    ) % {"names": get_text_list(parts, _("and"))}


def on_lists_text(names: list[str]) -> str:
    """ "On your list “Watchlist”" (empty if on no list)."""
    if not names:
        return ""
    return ngettext("On your list %(names)s", "On your lists %(names)s", len(names)) % {
        "names": ", ".join(_quoted(name) for name in names)
    }


# --- Titles to rate --------------------------------------------------------------------------


def to_rate(user, language: str, media_type: str | None = None) -> tuple[list[Pick], int]:
    """Watched movies and started shows the user hasn't rated, the most recently watched
    first (undated ones last), at most MAX_TO_RATE; and how many there are in total.
    """
    rated = Rating.objects.filter(user=user).values("title_id")
    watched: dict[int, tuple] = {}  # title id → sort key (date known, date)
    if media_type in (None, MediaType.MOVIE):
        for title_id, watched_at in (
            WatchedMovie.objects.filter(user=user)
            .exclude(title_id__in=rated)
            .values_list("title_id", "watched_at")
        ):
            watched[title_id] = (watched_at is not None, watched_at)
    if media_type in (None, MediaType.TV):
        for title_id, last in (
            WatchedEpisode.objects.filter(user=user)
            .exclude(episode__season__show_id__in=rated)
            .values_list("episode__season__show_id")
            .annotate(last=Max("watched_at"))
        ):
            watched[title_id] = (last is not None, last)

    titles = list(Title.objects.filter(pk__in=watched))
    translations = services.best_translations(titles, language)

    def name(title: Title) -> str:
        translation = translations.get(title.pk)
        return translation.name if translation else title.original_title

    def order(title: Title) -> tuple:
        known, day = watched[title.pk]
        # Newest first: negate the date's ordinal; undated (imports) last, by name
        return (not known, -day.toordinal() if known else 0, name(title).casefold())

    titles.sort(key=order)
    picks = [
        Pick(
            media_type=title.media_type,
            tmdb_id=title.tmdb_id,
            title=name(title),
            year=title.year,
            poster_path=translations[title.pk].poster_path if title.pk in translations else "",
            vote_average=title.vote_average,
            vote_count=title.vote_count,
        )
        for title in titles[:MAX_TO_RATE]
    ]
    return picks, len(titles)
