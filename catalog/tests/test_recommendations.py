"""Recommendations and "Rate (n)": the computation and "Discover" on the search page."""

import datetime

import pytest
from django.urls import reverse
from django.utils import timezone

from catalog import lists, ratings, recommendations, shows
from catalog.models import Rating, Title, TitleTranslation
from conftest import load_tmdb_fixture

SEARCH = reverse("catalog:search")
HTMX = {"HX-Request": "true"}
LIKE, LOVE = Rating.Value.LIKE, Rating.Value.LOVE


def entry(tmdb_id, name=None, *, kind="movie", rating=7.0, language="de-DE", poster=""):
    """A recommendation as stored in Title.recommendations."""
    return {
        "id": tmdb_id,
        "type": kind,
        "year": 2000,
        "rating": rating,
        "votes": 100,
        "names": {language: name or f"Film {tmdb_id}"},
        "posters": {language: poster or f"/p{tmdb_id}.jpg"},
    }


def stored(tmdb_id, name, *, kind="movie", recs=(), language="de-DE"):
    """A stored title with a translation and the given recommendations."""
    title = Title.objects.create(
        media_type=kind,
        tmdb_id=tmdb_id,
        original_title=name,
        recommendations=list(recs),
        recommendations_at=timezone.now(),
        release_date=datetime.date(2001, 1, 1),
        vote_average=7.5,
        vote_count=500,
    )
    TitleTranslation.objects.create(
        title=title, language=language, name=name, poster_path=f"/s{tmdb_id}.jpg",
        fetched_at=timezone.now(),
    )  # fmt: skip
    return title


def ids(picks):
    return [pick.tmdb_id for pick in picks]


# --- Computation -----------------------------------------------------------------------------


def test_no_ratings_no_recommendations(user):
    assert recommendations.for_you(user, "de-DE") == []
    assert not recommendations.has_sources(user)


def test_only_liked_titles_are_sources(user):
    for value, tmdb_id in ((Rating.Value.DISLIKE, 1), (Rating.Value.OKAY, 2), (LIKE, 3)):
        source = stored(tmdb_id, f"Quelle {tmdb_id}", recs=[entry(100 + tmdb_id)])
        ratings.set_rating(user, source, value)

    assert ids(recommendations.for_you(user, "de-DE")) == [103]


def test_the_position_in_tmdbs_list_counts(user):
    source = stored(1, "A", recs=[entry(10), entry(11), entry(12)])
    ratings.set_rating(user, source, LIKE)

    assert ids(recommendations.for_you(user, "de-DE")) == [10, 11, 12]


def test_titles_recommended_by_several_sources_rank_higher(user):
    a = stored(1, "A", recs=[entry(10), entry(30)])
    b = stored(2, "B", recs=[entry(20), entry(30)])
    ratings.set_rating(user, a, LIKE)
    ratings.set_rating(user, b, LIKE)

    picks = recommendations.for_you(user, "de-DE")

    # 30: 2 × 1 / 1.2 = 1.67, ahead of 10 and 20 with 1 point each
    assert ids(picks)[0] == 30
    assert picks[0].because == "Weil dir „A“ und „B“ gefallen haben"


def test_love_weighs_more_than_like(user):
    liked = stored(1, "A", recs=[entry(10)])
    loved = stored(2, "B", recs=[entry(20)])
    ratings.set_rating(user, liked, LIKE)
    ratings.set_rating(user, loved, LOVE)

    assert ids(recommendations.for_you(user, "de-DE")) == [20, 10]


def test_one_source_cannot_fill_the_page(user):
    """15 % less for each further pick from the same main source."""
    loved = stored(1, "Batman", recs=[entry(i) for i in range(10, 16)])
    liked = stored(2, "Dark", recs=[entry(20)])
    ratings.set_rating(user, loved, LOVE)
    ratings.set_rating(user, liked, LIKE)

    picks = ids(recommendations.for_you(user, "de-DE"))

    # Plain scores: 10: 2, 11: 1.67, 12: 1.43, 13: 1.25, 14: 1.11, 20: 1.
    # Penalized: 10: 2, 11: 1.42, 12: 1.03, 13: 0.77 → 20 comes before 13
    assert picks[:5] == [10, 11, 12, 20, 13]


def test_ties_go_to_the_better_tmdb_rating(user):
    a = stored(1, "A", recs=[entry(10, rating=6.0)])
    b = stored(2, "B", recs=[entry(20, rating=8.0)])
    ratings.set_rating(user, a, LIKE)
    ratings.set_rating(user, b, LIKE)

    assert ids(recommendations.for_you(user, "de-DE")) == [20, 10]


def test_at_most_40(user):
    for source_id in range(1, 4):
        recs = [entry(source_id * 100 + i) for i in range(20)]
        ratings.set_rating(user, stored(source_id, f"Q{source_id}", recs=recs), LIKE)

    assert len(recommendations.for_you(user, "de-DE")) == recommendations.MAX_PICKS


def test_known_titles_are_filtered_out(user, show):
    """Watched movies, followed or started shows and rated titles (also "Okay", 👎)."""
    recs = [entry(i) for i in (10, 11, 12, 13)] + [
        entry(show.tmdb_id, kind="tv"),
        entry(500, kind="tv"),
        entry(501, kind="tv"),
    ]
    ratings.set_rating(user, stored(1, "Quelle", recs=recs), LIKE)
    lists.mark_watched(user, stored(10, "Gesehen"))
    ratings.set_rating(user, stored(11, "Okay"), Rating.Value.OKAY)
    ratings.set_rating(user, stored(12, "Nein"), Rating.Value.DISLIKE)
    shows.set_following(user, stored(500, "Gefolgt", kind="tv"), True)
    shows.mark_episodes(user, [show.seasons.get(number=1).episodes.first()])

    assert ids(recommendations.for_you(user, "de-DE")) == [13, 501]


def test_titles_on_a_list_stay_and_are_marked(user):
    ratings.set_rating(user, stored(1, "Quelle", recs=[entry(10), entry(11)]), LIKE)
    on_lists = stored(11, "Auf zwei Listen")
    lists.add_to_list(lists.find_or_create_list(user, "Watchlist"), on_lists)
    lists.add_to_list(lists.find_or_create_list(user, "Abends"), on_lists)

    picks = recommendations.for_you(user, "de-DE")

    assert ids(picks) == [10, 11]
    assert picks[0].on_lists == ""
    assert picks[1].on_lists == "Auf deinen Listen „Abends“, „Watchlist“"


def test_type_filter(user):
    recs = [entry(10), entry(20, kind="tv")]
    ratings.set_rating(user, stored(1, "Quelle", recs=recs), LIKE)

    assert ids(recommendations.for_you(user, "de-DE", "tv")) == [20]
    assert ids(recommendations.for_you(user, "de-DE", "movie")) == [10]


def test_names_and_posters_in_the_best_language(user):
    both = entry(10, "Batman (en)", language="en-US", poster="/en.jpg")
    both["names"]["de-DE"] = "Batman (de)"
    both["posters"]["de-DE"] = "/de.jpg"
    english = entry(11, "Only English", language="en-US")
    ratings.set_rating(user, stored(1, "Quelle", recs=[both, english]), LIKE)

    picks = recommendations.for_you(user, "de-AT")

    assert (picks[0].title, picks[0].poster_path) == ("Batman (de)", "/de.jpg")
    assert picks[1].title == "Only English"


def test_the_reason_names_the_strongest_sources(user):
    for tmdb_id, name in ((1, "A"), (2, "B"), (3, "C"), (4, "D")):
        ratings.set_rating(user, stored(tmdb_id, name, recs=[entry(10)]), LIKE)

    pick = recommendations.for_you(user, "de-DE")[0]

    assert pick.because == "Weil dir „A“, „B“ und 2 weitere gefallen haben"


def test_the_short_reason_names_only_the_strongest_source(user):
    ratings.set_rating(user, stored(1, "Gemocht", recs=[entry(10)]), LIKE)
    ratings.set_rating(user, stored(2, "Geliebt", recs=[entry(10)]), LOVE)

    assert recommendations.for_you(user, "de-DE")[0].because_short == "Wegen „Geliebt“"


def test_titles_to_rate(user, show):
    old = stored(1, "Alt")
    new = stored(2, "Neu")
    undated = stored(3, "Ohne Datum")
    rated = stored(4, "Bewertet")
    lists.mark_watched(user, old, datetime.date(2020, 1, 1))
    lists.mark_watched(user, new, datetime.date(2026, 1, 1))
    lists.mark_watched(user, undated, unknown_date=True)
    lists.mark_watched(user, rated)
    ratings.set_rating(user, rated, Rating.Value.OKAY)
    shows.mark_episodes(
        user, [show.seasons.get(number=1).episodes.first()], datetime.date(2024, 1, 1)
    )
    stored(5, "Nicht gesehen")

    picks, count = recommendations.to_rate(user, "de-DE")

    assert [p.title for p in picks] == ["Neu", "Dark", "Alt", "Ohne Datum"]
    assert count == 4
    assert [p.title for p in recommendations.to_rate(user, "de-DE", "tv")[0]] == ["Dark"]


def test_titles_to_rate_are_limited(user, settings, monkeypatch):
    monkeypatch.setattr(recommendations, "MAX_TO_RATE", 2)
    for tmdb_id in range(1, 4):
        lists.mark_watched(user, stored(tmdb_id, f"Film {tmdb_id}"))

    picks, count = recommendations.to_rate(user, "de-DE")

    assert (len(picks), count) == (2, 3)


# --- Dashboard: pick of the day --------------------------------------------------------------

DASHBOARD = reverse("core:dashboard")


@pytest.fixture
def liked(user):
    """A liked title with 20 recommendations (100 to 119, best first)."""
    title = stored(1, "Quelle", recs=[entry(i) for i in range(100, 120)])
    ratings.set_rating(user, title, LIKE)
    return title


def on_day(monkeypatch, day):
    monkeypatch.setattr(recommendations.timezone, "localdate", lambda: day)


def test_the_daily_pick_comes_from_the_best_18_best_first(user, liked, monkeypatch):
    seen = set()
    for day in range(1, 29):
        on_day(monkeypatch, datetime.date(2026, 12, day))
        picks = ids(recommendations.daily(user, "de-DE"))
        assert len(picks) == 6
        assert picks == sorted(picks)
        seen.update(picks)

    assert seen <= set(range(100, 118))
    assert len(seen) > 6


def test_the_daily_pick_stays_the_same_all_day(user, other_user, liked, monkeypatch):
    ratings.set_rating(other_user, liked, LIKE)
    on_day(monkeypatch, datetime.date(2026, 12, 22))
    today = ids(recommendations.daily(user, "de-DE"))

    assert ids(recommendations.daily(user, "de-DE")) == today
    assert ids(recommendations.daily(other_user, "de-DE")) != today
    on_day(monkeypatch, datetime.date(2026, 12, 23))
    assert ids(recommendations.daily(user, "de-DE")) != today


def test_a_rating_replaces_only_that_title_in_the_daily_pick(user, liked, monkeypatch):
    on_day(monkeypatch, datetime.date(2026, 12, 22))
    before = ids(recommendations.daily(user, "de-DE"))

    ratings.set_rating(user, stored(before[0], "Nein"), Rating.Value.DISLIKE)

    after = ids(recommendations.daily(user, "de-DE"))
    assert len(after) == 6
    assert before[0] not in after
    # One title gone, one moved up into the best 18: at least four of the others stay
    assert len(set(before[1:]) & set(after)) >= 4


def test_the_dashboard_shows_the_pick_of_the_day(auth_client, liked, fake_tmdb):
    response = auth_client.get(DASHBOARD)

    content = response.content.decode()
    assert content.count('src="/posters/w185/p1') == 6
    assert 'href="/search/?view=for">Alle Empfehlungen</a>' in content
    assert content.count("Wegen „Quelle“") == 6
    assert "rating-compact" not in content  # no actions here
    assert fake_tmdb.requests == []


def test_the_dashboard_without_liked_titles_links_to_rate(auth_client, user):
    ratings.set_rating(user, stored(1, "Okay", recs=[entry(10)]), Rating.Value.OKAY)

    content = auth_client.get(DASHBOARD).content.decode()

    assert 'href="/search/?view=rate"' in content
    assert "Alle Empfehlungen" not in content


def test_the_dashboard_with_nothing_to_recommend_has_no_section(auth_client, user):
    ratings.set_rating(user, stored(1, "Quelle"), LIKE)

    assert "recommendations-heading" not in auth_client.get(DASHBOARD).content.decode()


# --- "You might like this because …" on the detail page --------------------------------------


def liked_sources(user, *names, target=50, kind="movie"):
    """Liked titles (ids from 1) that all recommend `target`."""
    titles = [
        stored(number, name, kind=kind, recs=[entry(target, kind=kind)])
        for number, name in enumerate(names, start=1)
    ]
    for title in titles:
        ratings.set_rating(user, title, LIKE)
    return titles


@pytest.mark.parametrize(
    ("names", "text"),
    [
        ("A", "Könnte dir gefallen, weil dir „A“ gefallen hat."),
        ("AB", "Könnte dir gefallen, weil dir „A“ und „B“ gefallen haben."),
        ("ABCDE", "Könnte dir gefallen, weil dir „A“, „B“, „C“, „D“ und „E“ gefallen haben."),
        (
            "ABCDEFG",
            "Könnte dir gefallen, weil dir „A“, „B“, „C“, „D“, „E“ und 2 weitere gefallen haben.",
        ),
    ],
)
def test_might_like_names_up_to_five_sources(user, names, text):
    liked_sources(user, *names)

    assert recommendations.might_like(user, stored(50, "Neu"), "de-DE") == text


def test_might_like_names_the_strongest_source_first(user):
    far_down = stored(1, "Weit unten", recs=[*(entry(i) for i in range(10, 20)), entry(50)])
    ratings.set_rating(user, far_down, LOVE)  # 2 / (1 + 10 / 5) = 0.67
    ratings.set_rating(user, stored(2, "Oben", recs=[entry(50)]), LIKE)  # 1

    text = recommendations.might_like(user, stored(50, "Neu"), "de-DE")

    assert "„Oben“ und „Weit unten“" in text


def test_might_like_only_from_own_liked_titles(user, other_user):
    title = stored(50, "Neu")
    ratings.set_rating(user, stored(1, "Okay", recs=[entry(50)]), Rating.Value.OKAY)
    ratings.set_rating(other_user, stored(2, "Eves Film", recs=[entry(50)]), LOVE)
    ratings.set_rating(user, stored(3, "Serie", kind="tv", recs=[entry(50, kind="tv")]), LIKE)

    assert recommendations.might_like(user, title, "de-DE") == ""


def test_might_like_not_for_known_movies(user):
    liked_sources(user, "A")
    title = stored(50, "Neu")
    assert recommendations.might_like(user, title, "de-DE")

    lists.mark_watched(user, title)
    assert recommendations.might_like(user, title, "de-DE") == ""

    lists.unmark_watched(user, title)
    ratings.set_rating(user, title, Rating.Value.OKAY)
    assert recommendations.might_like(user, title, "de-DE") == ""


def test_might_like_not_for_followed_or_started_shows(user, show):
    liked_sources(user, "A", target=show.tmdb_id, kind="tv")
    assert recommendations.might_like(user, show, "de-DE")

    shows.set_following(user, show, True)
    assert recommendations.might_like(user, show, "de-DE") == ""

    shows.set_following(user, show, False)
    shows.mark_episodes(user, [show.seasons.get(number=1).episodes.first()])
    assert recommendations.might_like(user, show, "de-DE") == ""


def test_the_detail_page_says_why_you_might_like_it(auth_client, user, movie):
    assert "might-like" not in auth_client.get(movie.get_absolute_url()).content.decode()
    liked_sources(user, "Heat", target=movie.tmdb_id)

    content = auth_client.get(movie.get_absolute_url()).content.decode()

    assert "Könnte dir gefallen, weil dir „Heat“ gefallen hat." in content


# --- "Similar titles" on the detail page ------------------------------------------------------


def test_similar_titles_in_tmdbs_order_without_any_rating(user):
    # A better TMDB rating doesn't count here
    title = stored(1, "Film", recs=[entry(i, rating=i / 10) for i in range(20, 30)])

    assert ids(recommendations.similar(user, title, "de-DE")) == [20, 21, 22, 23, 24, 25]


def test_similar_titles_leave_out_not_for_me_and_mark_watched(user, other_user):
    title = stored(1, "Film", recs=[entry(i) for i in range(20, 28)])
    ratings.set_rating(user, stored(20, "Nein"), Rating.Value.DISLIKE)
    ratings.set_rating(user, stored(21, "Okay"), Rating.Value.OKAY)
    lists.mark_watched(user, stored(22, "Gesehen"))
    lists.mark_watched(other_user, stored(23, "Von Eve gesehen"))

    picks = recommendations.similar(user, title, "de-DE")

    assert ids(picks) == [21, 22, 23, 24, 25, 26]
    assert [pick.tmdb_id for pick in picks if pick.watched] == [22]


def test_similar_shows_are_watched_when_complete(user, show):
    title = stored(1, "Serie", kind="tv", recs=[entry(show.tmdb_id, kind="tv")])
    seasons = list(show.seasons.filter(number__gt=0))

    shows.mark_season(user, seasons[0])
    assert not recommendations.similar(user, title, "de-DE")[0].watched
    for season in seasons[1:]:
        shows.mark_season(user, season)
    assert recommendations.similar(user, title, "de-DE")[0].watched


def test_a_movie_isnt_mixed_up_with_a_show_of_the_same_id(user):
    title = stored(1, "Film", recs=[entry(20)])
    ratings.set_rating(user, stored(20, "Serie", kind="tv"), Rating.Value.DISLIKE)

    assert ids(recommendations.similar(user, title, "de-DE")) == [20]


def test_similar_titles_in_the_best_language(user):
    both = entry(10, "English", language="en-US", poster="/en.jpg")
    both["names"]["de-DE"] = "Deutsch"
    both["posters"]["de-DE"] = ""  # no German poster: the English one
    title = stored(1, "Film", recs=[both])

    pick = recommendations.similar(user, title, "de-AT")[0]

    assert (pick.title, pick.poster_path) == ("Deutsch", "/en.jpg")


def test_the_detail_page_shows_similar_titles(auth_client, user, movie):
    lists.mark_watched(user, stored(268, "Batman"))

    content = auth_client.get(movie.get_absolute_url()).content.decode()

    section = content[content.index("similar-heading") :]
    assert "Ähnliche Titel" in section
    assert "poster-reason" not in section  # the reason would always be this title
    assert 'href="/movie/268/"' in section
    assert section.count("✓ Gesehen") == 1


def test_similar_titles_of_a_show_come_below_the_seasons(auth_client, show):
    content = auth_client.get(show.get_absolute_url()).content.decode()

    assert content.index('id="seasons"') < content.index("similar-heading")


def test_without_similar_titles_there_is_no_section(auth_client, movie):
    Title.objects.filter(pk=movie.pk).update(recommendations=[])

    assert "similar-heading" not in auth_client.get(movie.get_absolute_url()).content.decode()


def test_titles_from_before_v1_4_are_loaded_once(auth_client, movie, fake_tmdb):
    Title.objects.filter(pk=movie.pk).update(recommendations=[], recommendations_at=None)
    fake_tmdb.add("/3/movie/155", json=load_tmdb_fixture("movie_155"))

    first = auth_client.get(movie.get_absolute_url()).content.decode()
    auth_client.get(movie.get_absolute_url())

    assert "similar-heading" in first
    assert fake_tmdb.paths() == ["/3/movie/155"]


def test_titles_from_before_v1_4_when_tmdb_is_down(auth_client, movie, fake_tmdb):
    Title.objects.filter(pk=movie.pk).update(recommendations=[], recommendations_at=None)
    fake_tmdb.add("/3/movie/155", json={}, status=503)

    response = auth_client.get(movie.get_absolute_url())

    assert response.status_code == 200
    assert "similar-heading" not in response.content.decode()


# --- "Discover" on the search page ------------------------------------------------------------


def test_without_ratings_the_page_opens_on_rate(auth_client, user, fake_tmdb):
    lists.mark_watched(user, stored(1, "Gesehen"))

    content = auth_client.get(SEARCH).content.decode()

    assert "Entdecken" in content
    assert 'aria-current="true">Bewerten (<span id="rate-count">1</span>)' in content
    assert "Gesehen" in content
    assert reverse("imports:page") in content
    assert fake_tmdb.requests == []


def test_with_a_liked_title_the_page_opens_on_for_you(auth_client, user):
    ratings.set_rating(user, stored(1, "Quelle", recs=[entry(10, "Empfohlen")]), LIKE)

    content = auth_client.get(SEARCH).content.decode()

    assert 'aria-current="true">Für dich</a>' in content
    assert "Empfohlen" in content
    assert "Weil dir „Quelle“ gefallen hat" in content
    # Posters only through our proxy
    assert "/posters/w92/p10.jpg" in content


def test_toggles_keep_the_other_choice(auth_client, user):
    ratings.set_rating(user, stored(1, "Quelle", recs=[entry(10), entry(20, kind="tv")]), LIKE)

    content = auth_client.get(SEARCH, {"type": "tv"}, headers=HTMX).content.decode()

    assert "<html" not in content
    assert "Film 20" in content
    assert "Film 10" not in content
    assert 'href="/search/?view=rate&amp;type=tv"' in content
    # The search form's hidden fields are updated, so emptying the field comes back here
    assert '<span id="discover-state" hx-swap-oob="true">' in content
    assert '<input type="hidden" name="type" value="tv">' in content


def test_typing_replaces_discover(auth_client, user, fake_tmdb):
    fake_tmdb.add("/3/search/multi", json=load_tmdb_fixture("search_multi"))
    ratings.set_rating(user, stored(1, "Quelle", recs=[entry(10)]), LIKE)

    content = auth_client.get(SEARCH, {"q": "dark", "view": "rate"}, headers=HTMX).content
    content = content.decode()

    assert "Entdecken" not in content
    assert "The Dark Knight" in content
    assert '<input type="hidden" name="view" value="rate">' in content


def test_a_one_letter_query_still_shows_discover(auth_client, fake_tmdb):
    content = auth_client.get(SEARCH, {"q": "d"}).content.decode()

    assert "Entdecken" in content
    assert fake_tmdb.requests == []


def test_for_you_without_liked_titles_explains_them(auth_client):
    content = auth_client.get(SEARCH, {"view": "for"}).content.decode()

    assert "Empfehlungen kommen von den Titeln, die dir gefallen haben" in content


def test_rate_rows_have_thumbs_but_no_list_menu(auth_client, user):
    lists.mark_watched(user, stored(1, "Gesehen"))

    content = auth_client.get(SEARCH, {"view": "rate"}).content.decode()

    assert 'aria-label="„Gesehen“ bewerten"' in content
    assert 'name="discover" value="rate"' in content
    assert "list-dropdown" not in content


# --- Rating in "Discover" ---------------------------------------------------------------------


def rating_url(media_type, tmdb_id):
    return reverse("catalog:title_rating", args=[media_type, tmdb_id])


def test_rating_removes_the_row_with_undo(auth_client, user):
    lists.mark_watched(user, stored(1, "Gesehen"))
    lists.mark_watched(user, stored(2, "Auch gesehen"))

    response = auth_client.post(
        rating_url("movie", 1), {"rating": "1", "discover": "rate", "type": "all"}, headers=HTMX
    )

    content = response.content.decode()
    assert ratings.rating_of(user, Title.objects.get(tmdb_id=1)) == LIKE
    # Nothing for the row itself (removed), the new count and the toast out of band
    assert content.lstrip().startswith('<span id="rate-count" hx-swap-oob="true">1</span>')
    assert "„Gesehen“ bewertet: Gefällt mir" in content
    assert 'hx-target="#search-results"' in content
    assert '<input type="hidden" name="rating" value="">' in content


def test_undo_removes_the_rating_and_brings_the_row_back(auth_client, user):
    title = stored(1, "Gesehen")
    lists.mark_watched(user, title)
    ratings.set_rating(user, title, LIKE)

    response = auth_client.post(
        rating_url("movie", 1), {"rating": "", "discover": "rate", "type": "all"}, headers=HTMX
    )

    assert ratings.rating_of(user, title) is None
    content = response.content.decode()
    assert 'id="discover-movie-1"' in content
    assert "Entdecken" in content


def test_rating_a_title_that_is_not_stored_loads_it(auth_client, user, fake_tmdb):
    ratings.set_rating(user, stored(1, "Quelle", recs=[entry(155)]), LIKE)
    fake_tmdb.add("/3/movie/155", json=load_tmdb_fixture("movie_155"))

    response = auth_client.post(
        rating_url("movie", 155), {"rating": "-1", "discover": "for"}, headers=HTMX
    )

    assert response.status_code == 200
    movie = Title.objects.get(media_type="movie", tmdb_id=155)
    assert ratings.rating_of(user, movie) == Rating.Value.DISLIKE
    assert "„The Dark Knight“ bewertet: Nicht mein Fall" in response.content.decode()


def test_rating_when_tmdb_is_down_keeps_the_row(auth_client, user, fake_tmdb):
    fake_tmdb.add("/3/movie/155", json={}, status=503)

    response = auth_client.post(
        rating_url("movie", 155), {"rating": "1", "discover": "for"}, headers=HTMX
    )

    assert response["HX-Reswap"] == "none"
    assert "TMDB ist gerade nicht erreichbar" in response.content.decode()
    assert not Rating.objects.exists()


def test_rating_without_javascript_goes_back_to_discover(auth_client, user):
    lists.mark_watched(user, stored(1, "Gesehen"))

    response = auth_client.post(
        rating_url("movie", 1), {"rating": "2", "discover": "rate", "type": "movie"}
    )

    assert response["Location"] == "/search/?view=rate&type=movie"


@pytest.mark.parametrize("post", [{"rating": "1"}, {"rating": "1", "discover": "x"}])
def test_rating_unknown_titles_elsewhere_is_not_found(auth_client, post, fake_tmdb):
    """Only "Discover" shows titles that aren't stored yet."""
    response = auth_client.post(rating_url("movie", 155), post)

    assert response.status_code == 404
    assert fake_tmdb.requests == []
