"""Sort orders of the list page: the rules (catalog.sorting) and choosing one."""

import re
from datetime import date, timedelta
from types import SimpleNamespace

import pytest
from django.urls import reverse
from django.utils import timezone

from catalog import lists as list_rules
from catalog import shows, sorting
from catalog.models import MIN_VOTES, ListSort, Title

HTMX = {"HX-Request": "true"}


def entry(pk, name, *, release=None, rating=None, votes=MIN_VOTES, translated=None, added=None):
    """A list entry as the list page has it (only what sorting reads)."""
    title = SimpleNamespace(
        original_title=name, release_date=release, vote_average=rating, vote_count=votes
    )
    translation = SimpleNamespace(name=translated) if translated is not None else None
    return SimpleNamespace(pk=pk, title=title, translation=translation, added_at=added)


def names(items):
    return [sorting.display_name(item) for item in items]


# --- Rules -----------------------------------------------------------------------------------


def test_title_ignores_case_and_accents_and_compares_numbers_by_value():
    items = [
        entry(1, "Saw 10"),
        entry(2, "Ärger im Paradies"),
        entry(3, "saw 9"),
        entry(4, "2001: Odyssee im Weltraum"),
        entry(5, "Arrival"),
        entry(6, "Bambi"),
    ]

    assert names(sorting.sort_items(items, ListSort.TITLE)) == [
        "2001: Odyssee im Weltraum",
        "Ärger im Paradies",
        "Arrival",
        "Bambi",
        "saw 9",
        "Saw 10",
    ]


def test_title_uses_the_shown_name():
    """The translation if there is one (an empty one doesn't count), else the original."""
    items = [
        entry(1, "Spirited Away", translated="Chihiros Reise ins Zauberland"),
        entry(2, "Arrival", translated=""),
        entry(3, "Ziemlich beste Freunde"),
    ]

    assert names(sorting.sort_items(items, ListSort.TITLE)) == [
        "Arrival",
        "Chihiros Reise ins Zauberland",
        "Ziemlich beste Freunde",
    ]


def test_added_in_both_directions():
    now = timezone.now()
    items = [
        entry(1, "B", added=now - timedelta(days=2)),
        entry(2, "A", added=now),
        entry(3, "C", added=now - timedelta(days=1)),
    ]

    assert names(sorting.sort_items(items, ListSort.ADDED_DESC)) == ["A", "C", "B"]
    assert names(sorting.sort_items(items, ListSort.ADDED_ASC)) == ["B", "C", "A"]


def test_release_in_both_directions_without_date_last():
    items = [
        entry(1, "Old", release=date(1999, 3, 1)),
        entry(2, "Unknown"),
        entry(3, "New", release=date(2024, 5, 1)),
        entry(4, "Announced", release=date(2099, 1, 1)),
        entry(5, "Also unknown"),
        entry(6, "Same day", release=date(1999, 3, 1)),
    ]

    newest = sorting.sort_items(items, ListSort.RELEASE_DESC)
    oldest = sorting.sort_items(items, ListSort.RELEASE_ASC)

    # Same date: by name; no date: at the end, by name
    assert names(newest) == ["Announced", "New", "Old", "Same day", "Also unknown", "Unknown"]
    assert names(oldest) == ["Old", "Same day", "New", "Announced", "Also unknown", "Unknown"]


def test_rating_best_first_and_too_few_votes_count_as_unrated():
    items = [
        entry(1, "Good", rating=7.5),
        entry(2, "Few votes", rating=10.0, votes=MIN_VOTES - 1),
        entry(3, "Best", rating=8.4),
        entry(4, "Also good", rating=7.5),
        entry(5, "No rating"),
    ]

    assert names(sorting.sort_items(items, ListSort.RATING)) == [
        "Best",
        "Also good",
        "Good",
        "Few votes",
        "No rating",
    ]


def test_followed_shows_say_followed_instead_of_added(user):
    labels = dict(sorting.sort_choices(list_rules.FollowedShows(user)))
    assert labels[ListSort.ADDED_DESC] == "Zuletzt gefolgt"

    labels = dict(sorting.sort_choices(user.lists.create(name="Watchlist")))
    assert labels[ListSort.ADDED_DESC] == "Zuletzt hinzugefügt"


# --- List page -------------------------------------------------------------------------------


@pytest.fixture
def movies(db):
    """Three movies: (name, release, rating)."""
    data = [("Heat", date(1995, 12, 15), 7.9), ("Arrival", date(2016, 11, 10), 7.6)]
    data.append(("Casablanca", date(1942, 11, 26), 8.2))
    return [
        Title.objects.create(
            media_type="movie",
            tmdb_id=900 + index,
            original_title=name,
            release_date=release,
            vote_average=rating,
            vote_count=1000,
        )
        for index, (name, release, rating) in enumerate(data)
    ]


def shown_names(content):
    """Names of the entries in the order of the page (poster grid)."""
    grid = content.split('class="poster-grid"', 1)[1].split("</ul>", 1)[0]
    return re.findall(r"<strong>([^<]+)</strong>", grid)


def test_new_lists_show_the_newest_entries_first(auth_client, user, movies):
    user_list = user.lists.create(name="Watchlist")
    for movie in movies:
        list_rules.add_to_list(user_list, movie)

    content = auth_client.get(user_list.get_absolute_url()).content.decode()

    assert user_list.sort == ListSort.ADDED_DESC
    assert shown_names(content) == ["Casablanca", "Arrival", "Heat"]
    assert "Sortierung: Zuletzt hinzugefügt" in content


def test_sort_is_saved_per_list(auth_client, user, movies):
    user_list = user.lists.create(name="Watchlist")
    other = user.lists.create(name="Mit Familie")
    for movie in movies:
        list_rules.add_to_list(user_list, movie)
    url = reverse("catalog:list_sort", args=[user_list.pk])

    response = auth_client.post(url + "?type=movie", {"sort": "title"}, headers=HTMX)

    content = response.content.decode()
    assert "<html" not in content
    assert shown_names(content) == ["Arrival", "Casablanca", "Heat"]
    pressed = re.search(r'value="(\w+)"\s+aria-pressed="true"', content)
    assert pressed.group(1) == "title"
    user_list.refresh_from_db()
    other.refresh_from_db()
    assert user_list.sort == ListSort.TITLE
    assert other.sort == ListSort.ADDED_DESC
    # Reloading keeps it; the filter in the URL stays
    assert "?type=movie" in content
    content = auth_client.get(user_list.get_absolute_url()).content.decode()
    assert shown_names(content) == ["Arrival", "Casablanca", "Heat"]

    # Without JavaScript: redirect back to the list, with its filter
    response = auth_client.post(url + "?type=movie", {"sort": "release_asc"})
    assert response["Location"] == user_list.get_absolute_url() + "?type=movie"
    user_list.refresh_from_db()
    assert user_list.sort == ListSort.RELEASE_ASC


def test_unknown_sort_is_ignored(auth_client, user):
    user_list = user.lists.create(name="Watchlist", sort=ListSort.RATING)

    auth_client.post(reverse("catalog:list_sort", args=[user_list.pk]), {"sort": "random"})

    user_list.refresh_from_db()
    assert user_list.sort == ListSort.RATING


def test_other_users_lists_cant_be_sorted(auth_client, other_user):
    user_list = other_user.lists.create(name="Secret")
    url = reverse("catalog:list_sort", args=[user_list.pk])

    response = auth_client.post(url, {"sort": "title"})

    assert response.status_code == 404
    user_list.refresh_from_db()
    assert user_list.sort == ListSort.ADDED_DESC


def test_followed_shows_sort_is_saved_on_the_user(auth_client, user, show, fake_tmdb):
    shows.set_following(user, show, True)
    url = reverse("catalog:list_sort", args=["followed"])

    response = auth_client.post(url, {"sort": "rating"}, headers=HTMX)

    user.refresh_from_db()
    assert user.followed_list_sort == ListSort.RATING
    content = response.content.decode()
    assert "Sortierung: Bewertung" in content
    assert "Zuletzt gefolgt" in content
    assert "Zuletzt hinzugefügt" not in content


# --- Manual order ----------------------------------------------------------------------------


def move_url(user_list, item):
    return reverse("catalog:list_item_move", args=[user_list.pk, item.pk])


def order(user_list):
    """Names in the manual order."""
    items = user_list.items.select_related("title").order_by("position")
    return [item.title.original_title for item in items]


@pytest.fixture
def manual_list(auth_client, user, movies):
    """Heat, Arrival, Casablanca (added in this order), switched to "Manual" while sorted
    by title: Arrival, Casablanca, Heat."""
    user_list = user.lists.create(name="Ranking", sort=ListSort.TITLE)
    for movie in movies:
        list_rules.add_to_list(user_list, movie)
    auth_client.post(reverse("catalog:list_sort", args=[user_list.pk]), {"sort": "manual"})
    user_list.refresh_from_db()
    return user_list


def item_of(user_list, name):
    return user_list.items.get(title__original_title=name)


def test_manual_sorts_by_position():
    items = [entry(1, "C"), entry(2, "A"), entry(3, "B")]
    for item, position in zip(items, [2, None, 0], strict=True):
        item.position = position

    assert names(sorting.sort_items(items, ListSort.MANUAL)) == ["B", "C", "A"]


def test_first_switch_to_manual_keeps_the_shown_order(manual_list):
    assert manual_list.sort == ListSort.MANUAL
    assert order(manual_list) == ["Arrival", "Casablanca", "Heat"]


def test_manual_order_stays_when_switching_away_and_back(auth_client, manual_list):
    url = reverse("catalog:list_sort", args=[manual_list.pk])
    auth_client.post(move_url(manual_list, item_of(manual_list, "Heat")), {"to": "top"})

    auth_client.post(url, {"sort": "release_asc"})
    content = auth_client.get(manual_list.get_absolute_url()).content.decode()
    assert shown_names(content) == ["Casablanca", "Heat", "Arrival"]
    auth_client.post(url, {"sort": "manual"})

    content = auth_client.get(manual_list.get_absolute_url()).content.decode()
    assert shown_names(content) == ["Heat", "Arrival", "Casablanca"]


def test_new_entries_go_to_the_end_of_a_manual_list(manual_list, show):
    list_rules.add_to_list(manual_list, show)

    assert order(manual_list)[-1] == "Dark"


def test_lists_without_manual_order_get_no_positions(user, movies):
    user_list = user.lists.create(name="Watchlist")
    for movie in movies:
        list_rules.add_to_list(user_list, movie)

    assert not user_list.items.filter(position__isnull=False).exists()


def test_move_after_dragging(auth_client, manual_list):
    heat = item_of(manual_list, "Heat")
    arrival = item_of(manual_list, "Arrival")

    response = auth_client.post(move_url(manual_list, heat), {"after": arrival.pk}, headers=HTMX)

    assert order(manual_list) == ["Arrival", "Heat", "Casablanca"]
    assert shown_names(response.content.decode()) == ["Arrival", "Heat", "Casablanca"]

    # Dropped at the very top: no entry above it
    auth_client.post(move_url(manual_list, item_of(manual_list, "Casablanca")), {"after": ""})
    assert order(manual_list) == ["Casablanca", "Arrival", "Heat"]


def test_move_to_the_top_and_bottom(auth_client, manual_list):
    url = move_url(manual_list, item_of(manual_list, "Casablanca"))

    response = auth_client.post(url + "?type=movie", {"to": "top"})

    assert order(manual_list) == ["Casablanca", "Arrival", "Heat"]
    # Without JavaScript: back to the list, with its filter
    assert response["Location"] == manual_list.get_absolute_url() + "?type=movie"
    auth_client.post(url, {"to": "bottom"})
    assert order(manual_list) == ["Arrival", "Heat", "Casablanca"]


def test_move_with_a_filter_keeps_hidden_entries_in_place(auth_client, user, manual_list):
    """Filter "Unwatched" hides Casablanca: Arrival, (Casablanca), Heat. Dragging Heat
    above Arrival sends "after: nothing" (top); dragging Arrival below Heat sends
    "after: Heat"."""
    list_rules.mark_watched(user, item_of(manual_list, "Casablanca").title)

    auth_client.post(move_url(manual_list, item_of(manual_list, "Arrival")), {"after": ""})
    assert order(manual_list) == ["Arrival", "Casablanca", "Heat"]
    heat = item_of(manual_list, "Heat")
    auth_client.post(move_url(manual_list, item_of(manual_list, "Arrival")), {"after": heat.pk})
    assert order(manual_list) == ["Casablanca", "Heat", "Arrival"]


def test_move_only_in_manual_order(auth_client, user, movies):
    user_list = user.lists.create(name="Watchlist")
    for movie in movies:
        list_rules.add_to_list(user_list, movie)

    auth_client.post(move_url(user_list, user_list.items.last()), {"to": "top"})

    assert not user_list.items.filter(position__isnull=False).exists()


def test_other_users_entries_cant_be_moved(auth_client, other_user, movies):
    user_list = other_user.lists.create(name="Secret", sort=ListSort.MANUAL)
    list_rules.add_to_list(user_list, movies[0])

    response = auth_client.post(move_url(user_list, user_list.items.get()), {"to": "top"})

    assert response.status_code == 404


def test_followed_shows_have_no_manual_order(auth_client, user):
    auth_client.post(reverse("catalog:list_sort", args=["followed"]), {"sort": "manual"})

    user.refresh_from_db()
    assert user.followed_list_sort == ListSort.ADDED_DESC
    assert "manual" not in dict(sorting.sort_choices(list_rules.FollowedShows(user)))


def test_undo_remove_restores_the_position(auth_client, manual_list):
    arrival = item_of(manual_list, "Arrival")
    response = auth_client.post(
        reverse("catalog:list_item_remove", args=[manual_list.pk, arrival.pk]), headers=HTMX
    )
    fields = dict(re.findall(r'name="(\w+)" value="([^"]*)"', response.content.decode()))
    assert fields["position"] == "0"

    auth_client.post(reverse("catalog:list_item_restore", args=[manual_list.pk]), fields)

    assert order(manual_list) == ["Arrival", "Casablanca", "Heat"]


def test_edit_mode_offers_moving_only_in_manual_order(auth_client, user, manual_list):
    content = auth_client.get(manual_list.get_absolute_url()).content.decode()
    assert content.count("x-sort:handle") == 3
    assert "„Heat“ nach ganz oben schieben" in content
    assert 'x-sort="couchowlListMoved($el, $key)"' in content

    manual_list.sort = ListSort.TITLE
    manual_list.save()
    content = auth_client.get(manual_list.get_absolute_url()).content.decode()
    assert "x-sort" not in content
    assert "Sortierung „Manuell“" in content
