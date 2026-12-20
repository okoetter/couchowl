"""Reloading titles from TMDB in bulk: the daily sync and the "Refresh all" button.

Rules (see docs/design.md):
- The daily sync (`manage.py sync_tmdb`) reloads every show that someone follows or is
  watching, in the TMDB languages of those users: details, seasons, episodes, air dates,
  streaming providers and recommendations. Shows loaded recently (MAX_AGE) are skipped,
  e.g. when someone opened them shortly before.
- It also reloads titles someone likes (movies too), whose recommendations are missing,
  older than RECOMMENDATIONS_MAX_AGE or lack the language of one of those users: they
  are the sources of that user's recommendations.
- "Refresh all" (page "Upcoming") reloads the shows the user follows, in their language.
  Ended and canceled shows are skipped there: they get no new dates.
- An error with one title doesn't stop the others.
"""

import logging
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import timedelta

from django.db.models import Q
from django.utils import timezone

from . import services, tmdb
from .models import FINISHED_STATUSES, Rating, Title, TitleTranslation, UserSeries

logger = logging.getLogger(__name__)

# The daily sync skips shows that were loaded within this time
MAX_AGE = timedelta(hours=6)
# ... and reloads liked titles whose recommendations are older than this (they change
# slowly; liked movies aren't loaded otherwise)
RECOMMENDATIONS_MAX_AGE = timedelta(days=30)


@dataclass
class SyncResult:
    updated: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)
    # Liked titles checked for outdated recommendations (reloaded ones are in `updated`)
    checked: int = 0


def shows_to_sync() -> dict[Title, set[str]]:
    """Shows that someone follows or is watching, with the TMDB languages of those users."""
    active = Q(following=True) | Q(status=UserSeries.Status.WATCHING)
    languages: dict[Title, set[str]] = defaultdict(set)
    for series in UserSeries.objects.filter(active).select_related("title", "user"):
        languages[series.title].add(series.user.effective_tmdb_language)
    return dict(languages)


def liked_titles() -> dict[Title, set[str]]:
    """Titles someone rated "I like it" or "I love it", with the TMDB languages of those
    users (the sources of their recommendations)."""
    languages: dict[Title, set[str]] = defaultdict(set)
    liked = Rating.objects.filter(value__gt=0).select_related("title", "user")
    for rating in liked:
        languages[rating.title].add(rating.user.effective_tmdb_language)
    return dict(languages)


def sync_titles(*, max_age: timedelta | None = MAX_AGE, progress=None) -> SyncResult:
    """Reload all shows from shows_to_sync(), then the liked titles from liked_titles()
    whose recommendations need it (see needs_recommendations). `max_age=None` reloads
    even fresh ones (both).

    `progress(message)` is called after every title (for the command's output).
    Raises tmdb.TMDBNotConfigured if there is no TMDB token.
    """
    tmdb.get_client()  # fail early without a token, even if every show is fresh
    result = SyncResult()
    shows = shows_to_sync()
    for show, languages in _by_name(shows):
        message = _refresh(show, languages, max_age, result)
        if progress:
            progress(message)
    for title, languages in _by_name(liked_titles()):
        if title in shows:  # loaded (or fresh) already, recommendations included
            continue
        result.checked += 1
        if max_age is not None and not needs_recommendations(title, languages):
            continue
        message = _refresh(title, languages, None, result)
        if progress:
            progress(message)
    return result


def needs_recommendations(title: Title, languages: set[str]) -> bool:
    """Whether the recommendations of `title` are missing, older than
    RECOMMENDATIONS_MAX_AGE, or lack names in one of `languages`."""
    loaded = title.recommendations_at
    if loaded is None or loaded < timezone.now() - RECOMMENDATIONS_MAX_AGE:
        return True
    return any(not languages <= entry["names"].keys() for entry in title.recommendations)


def _by_name(targets: dict[Title, set[str]]) -> list[tuple[Title, set[str]]]:
    return sorted(targets.items(), key=lambda item: item[0].original_title.casefold())


def refresh_followed(user) -> SyncResult:
    """ "Refresh all": reload the shows `user` follows (not ended ones) in their language."""
    result = SyncResult()
    shows = (
        Title.objects.filter(user_series__user=user, user_series__following=True)
        .exclude(status__in=FINISHED_STATUSES)
        .order_by("original_title")
    )
    for show in shows:
        _refresh(show, {user.effective_tmdb_language}, None, result)
    return result


def _refresh(title: Title, languages: set[str], max_age, result: SyncResult) -> str:
    """Reload `title` in each of `languages`; record the outcome in `result`."""
    name = f"{title.original_title} ({title.tmdb_id})"
    if max_age is not None and _is_fresh(title, languages, max_age):
        result.skipped.append(name)
        return f"{name}: skipped (loaded recently)"
    try:
        for language in sorted(languages):
            services.fetch_title(title.media_type, title.tmdb_id, language)
    except tmdb.TMDBNotConfigured:
        raise
    except tmdb.TMDBNotFound:
        # Removed from TMDB: keep the stored data, the user can still see what they watched
        logger.warning("%s no longer exists on TMDB", name)
        result.failed.append(name)
        return f"{name}: not found on TMDB"
    except tmdb.TMDBError as error:
        logger.warning("Could not sync %s: %s", name, error)
        result.failed.append(name)
        return f"{name}: failed ({error})"
    result.updated.append(name)
    return f"{name}: updated"


def _is_fresh(show: Title, languages: set[str], max_age: timedelta) -> bool:
    """All `languages` of `show` were loaded within `max_age`, with providers of all
    our regions (a new user's region would be missing otherwise)."""
    since = timezone.now() - max_age
    fresh = TitleTranslation.objects.filter(
        title=show, language__in=languages, fetched_at__gte=since
    ).count()
    return fresh == len(languages) and services.provider_regions() <= show.watch_providers.keys()
