"""The user's own ratings: thumbs on the detail page and the question after watching.

(TMDB's ratings are tested in test_ratings.py.)
"""

import pytest
from django.urls import reverse

from catalog import lists, ratings, shows
from catalog.models import Episode, Rating

HTMX = {"HX-Request": "true"}
QUESTION = "Wie fandest du"


def rating_url(title):
    return reverse("catalog:title_rating", args=[title.media_type, title.tmdb_id])


def watch_all_but_last(user, show):
    """Everything of "Dark" watched except S3 E8."""
    for number in (1, 2):
        shows.mark_season(user, show.seasons.get(number=number))
    shows.mark_episodes(user, list(Episode.objects.filter(season__show=show, season__number=3))[:7])


def last_episode(show):
    return Episode.objects.select_related("season").get(
        season__show=show, season__number=3, number=8
    )


# --- Storing ----------------------------------------------------------------------------------


def test_set_change_and_remove_a_rating(user, movie):
    assert ratings.rating_of(user, movie) is None

    ratings.set_rating(user, movie, Rating.Value.LIKE)
    ratings.set_rating(user, movie, Rating.Value.LOVE)
    assert ratings.rating_of(user, movie) == Rating.Value.LOVE
    assert Rating.objects.count() == 1

    ratings.set_rating(user, movie, None)
    assert ratings.rating_of(user, movie) is None


def test_ratings_are_per_user(user, other_user, movie):
    ratings.set_rating(other_user, movie, Rating.Value.DISLIKE)

    assert ratings.rating_of(user, movie) is None


@pytest.mark.parametrize("raw", ["3", "-2", "x", "1.5"])
def test_invalid_values_are_rejected(raw):
    with pytest.raises(ValueError):
        ratings.parse_value(raw)


def test_okay_is_a_rating_of_its_own(user, movie):
    assert ratings.parse_value("0") == Rating.Value.OKAY

    ratings.set_rating(user, movie, Rating.Value.OKAY)

    assert ratings.rating_of(user, movie) == Rating.Value.OKAY


# --- Detail page ------------------------------------------------------------------------------


def test_detail_page_shows_four_thumbs(auth_client, user, movie):
    ratings.set_rating(user, movie, Rating.Value.LIKE)

    content = auth_client.get(movie.get_absolute_url()).content.decode()

    assert 'id="rating"' in content
    assert 'aria-label="Deine Bewertung"' in content
    # In the order of the choices: 👎 · Okay · 👍 · 👍👍
    assert content.index('value="-1"') < content.index('value="0"') < content.index('value=""')
    assert 'value="0" aria-pressed="false"' in content
    assert 'aria-label="Okay" title="Okay"' in content
    # The pressed thumb removes the rating
    assert 'value="" aria-pressed="true" aria-label="Gefällt mir"' in content
    assert "Gefällt mir – zum Entfernen klicken" in content
    assert 'value="2" aria-pressed="false"' in content


def test_shows_can_be_rated_too(auth_client, user, show):
    content = auth_client.get(show.get_absolute_url()).content.decode()

    assert 'id="rating"' in content
    assert content.count('aria-pressed="false"') >= 4


def test_click_rates_and_answers_with_the_thumbs(auth_client, user, movie):
    response = auth_client.post(rating_url(movie), {"rating": "2"}, headers=HTMX)

    assert ratings.rating_of(user, movie) == Rating.Value.LOVE
    content = response.content.decode()
    assert content.lstrip().startswith('<form id="rating"')
    assert 'value="" aria-pressed="true" aria-label="Liebe ich"' in content
    assert "HX-Request" in response["Vary"]


def test_okay_is_shown_as_pressed(auth_client, user, movie):
    response = auth_client.post(rating_url(movie), {"rating": "0"}, headers=HTMX)

    assert ratings.rating_of(user, movie) == Rating.Value.OKAY
    content = response.content.decode()
    assert 'value="" aria-pressed="true" aria-label="Okay"' in content
    assert content.count('aria-pressed="true"') == 1


def test_click_on_the_pressed_thumb_removes_the_rating(auth_client, user, movie):
    ratings.set_rating(user, movie, Rating.Value.LOVE)

    auth_client.post(rating_url(movie), {"rating": ""}, headers=HTMX)

    assert ratings.rating_of(user, movie) is None


def test_rating_without_javascript_redirects_to_the_detail_page(auth_client, user, movie):
    response = auth_client.post(rating_url(movie), {"rating": "-1"})

    assert response["Location"] == movie.get_absolute_url()
    assert ratings.rating_of(user, movie) == Rating.Value.DISLIKE


def test_invalid_rating_is_rejected(auth_client, user, movie):
    response = auth_client.post(rating_url(movie), {"rating": "5"}, headers=HTMX)

    assert response.status_code == 400
    assert ratings.rating_of(user, movie) is None


def test_rating_an_unknown_title_is_404(auth_client, db):
    response = auth_client.post(
        reverse("catalog:title_rating", args=["movie", 999999]), {"rating": "1"}
    )

    assert response.status_code == 404


def test_rating_requires_post(auth_client, movie):
    assert auth_client.get(rating_url(movie)).status_code == 405


# --- The question after watching --------------------------------------------------------------


def test_marking_a_movie_asks_for_a_rating(auth_client, user, movie):
    url = reverse("catalog:movie_watched", args=[movie.tmdb_id])

    content = auth_client.post(url, {"action": "mark"}, headers=HTMX).content.decode()

    assert 'hx-swap-oob="innerHTML:#toast"' in content
    assert "Gesehen. Wie fandest du „The Dark Knight“?" in content
    # Four thumbs, "Okay" included
    assert content.count('aria-pressed="false"') == 4
    assert 'value="0" aria-pressed="false"' in content
    assert 'aria-label="Okay" title="Okay"' in content
    # The answer also updates the thumbs on the detail page
    assert '<input type="hidden" name="detail" value="1">' in content
    assert "Später" in content


def test_no_question_once_rated(auth_client, user, movie):
    ratings.set_rating(user, movie, Rating.Value.LIKE)
    url = reverse("catalog:movie_watched", args=[movie.tmdb_id])

    content = auth_client.post(url, {"action": "mark"}, headers=HTMX).content.decode()

    assert QUESTION not in content


def test_no_question_once_rated_okay(auth_client, user, movie):
    ratings.set_rating(user, movie, Rating.Value.OKAY)
    url = reverse("catalog:movie_watched", args=[movie.tmdb_id])

    content = auth_client.post(url, {"action": "mark"}, headers=HTMX).content.decode()

    assert QUESTION not in content


def test_no_question_when_switched_off(auth_client, user, movie):
    user.ask_for_rating = False
    user.save()
    url = reverse("catalog:movie_watched", args=[movie.tmdb_id])

    content = auth_client.post(url, {"action": "mark"}, headers=HTMX).content.decode()

    assert QUESTION not in content


def test_answer_saves_the_rating_and_confirms(auth_client, user, movie):
    response = auth_client.post(
        rating_url(movie), {"rating": "1", "prompt": "1", "detail": "1"}, headers=HTMX
    )

    assert ratings.rating_of(user, movie) == Rating.Value.LIKE
    content = response.content.decode()
    assert 'hx-swap-oob="innerHTML:#toast"' in content
    assert "Bewertung gespeichert: Gefällt mir" in content
    assert "Rückgängig" not in content
    # The thumbs on the detail page, by their id
    assert 'id="rating" class="rating"' in content
    assert 'hx-swap-oob="true"' in content


def test_answer_okay_confirms_too(auth_client, user, movie):
    # 0 is falsy in Python: the confirmation used to be missing for "Okay"
    content = auth_client.post(
        rating_url(movie), {"rating": "0", "prompt": "1"}, headers=HTMX
    ).content.decode()

    assert ratings.rating_of(user, movie) == Rating.Value.OKAY
    assert "Bewertung gespeichert: Okay" in content


def test_answer_on_other_pages_leaves_the_thumbs_out(auth_client, user, movie):
    content = auth_client.post(
        rating_url(movie), {"rating": "1", "prompt": "1"}, headers=HTMX
    ).content.decode()

    assert 'id="rating"' not in content
    assert "Bewertung gespeichert" in content


def test_marking_a_movie_on_a_list_asks_for_a_rating(auth_client, user, movie):
    watchlist = user.lists.create(name="Watchlist")
    lists.add_to_list(watchlist, movie)
    item = watchlist.items.get()
    url = reverse("catalog:list_item_watched", args=[watchlist.pk, item.pk])

    content = auth_client.post(url, {"watched": "1"}, headers=HTMX).content.decode()

    assert "Wie fandest du „The Dark Knight“?" in content
    assert 'name="detail"' not in content


def test_a_movie_already_watched_is_not_asked_about_again(auth_client, user, movie):
    watchlist = user.lists.create(name="Watchlist")
    lists.add_to_list(watchlist, movie)
    item = watchlist.items.get()
    lists.mark_watched(user, movie)
    url = reverse("catalog:list_item_watched", args=[watchlist.pk, item.pk])

    content = auth_client.post(url, {"watched": "1"}, headers=HTMX).content.decode()

    assert QUESTION not in content


def test_shows_are_asked_about_after_the_last_aired_episode(auth_client, user, show):
    watch_all_but_last(user, show)
    url = reverse("catalog:episode_watched", args=[show.tmdb_id, 3, 7])
    auth_client.post(url, {"action": "unmark"}, headers=HTMX)

    # Not yet: S3 E7 is still missing
    url = reverse("catalog:episode_watched", args=[show.tmdb_id, 3, 8])
    content = auth_client.post(url, {"action": "mark"}, headers=HTMX).content.decode()
    assert QUESTION not in content

    url = reverse("catalog:episode_watched", args=[show.tmdb_id, 3, 7])
    content = auth_client.post(url, {"action": "mark"}, headers=HTMX).content.decode()
    assert "S3 E7 gesehen. Wie fandest du „Dark“?" in content
    assert '<input type="hidden" name="detail" value="1">' in content


def test_marking_the_last_season_asks_too(auth_client, user, show):
    for number in (1, 2):
        shows.mark_season(user, show.seasons.get(number=number))
    url = reverse("catalog:season_watched", args=[show.tmdb_id, 3])

    content = auth_client.post(url, {"action": "mark"}, headers=HTMX).content.decode()

    assert "Wie fandest du „Dark“?" in content


def test_marking_earlier_episodes_asks_with_their_undo(auth_client, user, show):
    # Season 3 watched, the first two seasons not: "Mark earlier episodes too?" comes first
    url = reverse("catalog:season_watched", args=[show.tmdb_id, 3])
    content = auth_client.post(url, {"action": "mark"}, headers=HTMX).content.decode()
    assert QUESTION not in content

    url = reverse("catalog:watched_earlier", args=[show.tmdb_id])
    response = auth_client.post(url, {"season": "3", "episode": "", "scope": "all"}, headers=HTMX)

    content = response.content.decode()
    assert "Wie fandest du „Dark“?" in content
    assert 'name="undo"' in content
    assert "Rückgängig" in content


def test_dashboard_asks_after_the_last_episode(auth_client, user, show):
    watch_all_but_last(user, show)

    response = auth_client.post(reverse("core:watch_next", args=[show.tmdb_id]), headers=HTMX)

    content = response.content.decode()
    assert "S3 E8 gesehen. Wie fandest du „Dark“?" in content
    # "Undo" of the marked episode stays available
    assert f'name="undo" value="{last_episode(show).pk}"' in content
    assert 'hx-target="#watching"' in content


def test_dashboard_without_question_keeps_the_usual_message(auth_client, user, show):
    shows.mark_episode(user, show.seasons.get(number=1).episodes.first())

    content = auth_client.post(
        reverse("core:watch_next", args=[show.tmdb_id]), headers=HTMX
    ).content.decode()

    assert QUESTION not in content
    assert "S1 E2 gesehen" in content


def test_list_check_asks_after_the_last_episode(auth_client, user, show):
    watchlist = user.lists.create(name="Serien")
    lists.add_to_list(watchlist, show)
    item = watchlist.items.get()
    watch_all_but_last(user, show)
    url = reverse("catalog:list_item_watched", args=[watchlist.pk, item.pk])

    content = auth_client.post(url, {"next": "1"}, headers=HTMX).content.decode()

    assert "S3 E8 gesehen. Wie fandest du „Dark“?" in content
    assert f'name="undo" value="{last_episode(show).pk}"' in content
    assert 'hx-target="#list-content"' in content


def test_a_rated_show_is_not_asked_about_after_a_new_season(auth_client, user, show):
    ratings.set_rating(user, show, Rating.Value.LOVE)
    watch_all_but_last(user, show)

    content = auth_client.post(
        reverse("core:watch_next", args=[show.tmdb_id]), headers=HTMX
    ).content.decode()

    assert QUESTION not in content
    assert "S3 E8 gesehen" in content


def test_question_comes_along_when_the_entry_leaves_the_filtered_list(
    auth_client, user, movie, show
):
    watchlist = user.lists.create(name="Watchlist")
    lists.add_to_list(watchlist, movie)
    lists.add_to_list(watchlist, show)  # stays in the "unwatched" view
    item = watchlist.items.get(title=movie)
    url = reverse("catalog:list_item_watched", args=[watchlist.pk, item.pk])

    response = auth_client.post(f"{url}?status=unwatched", {"watched": "1"}, headers=HTMX)

    # htmx removes the entry; the question takes its place in #toast out of band
    assert response["HX-Retarget"] == "closest li"
    content = response.content.decode()
    assert content.lstrip().startswith('<div hx-swap-oob="innerHTML:#toast">')
    assert "Wie fandest du „The Dark Knight“?" in content
