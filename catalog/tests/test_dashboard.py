"""Dashboard rules: "continue watching" and announcements of new seasons."""

from datetime import date, timedelta

import pytest
from django.utils import timezone

from catalog import dashboard, services, shows
from catalog.models import Episode, Season, UserSeries
from conftest import dark_seasons, load_tmdb_fixture


def episode(show, season, number):
    return Episode.objects.select_related("season").get(
        season__show=show, season__number=season, number=number
    )


def another_show(tmdb_id=1, name="Another show"):
    """A copy of "Dark" under another id and name."""
    data = load_tmdb_fixture("tv_70523")
    data.update(id=tmdb_id, original_name=name, networks=[])
    for translation in data["translations"]["translations"]:
        translation["data"]["name"] = ""
    return services.save_title("tv", data, "de-DE", seasons=dark_seasons("de-DE")).title


def starts_in(show, number, days):
    """Let season `number` of `show` start `days` from today (its episodes later)."""
    start = timezone.localdate() + timedelta(days=days)
    Season.objects.filter(show=show, number=number).update(air_date=start)
    Episode.objects.filter(season__show=show, season__number=number).update(air_date=start)


@pytest.mark.parametrize(
    ("day", "months", "expected"),
    [
        (date(2026, 11, 8), 3, date(2027, 2, 8)),
        (date(2026, 11, 30), 3, date(2027, 2, 28)),
        (date(2027, 11, 30), 3, date(2028, 2, 29)),  # leap year
        (date(2026, 1, 31), 1, date(2026, 2, 28)),
        (date(2026, 5, 15), 12, date(2027, 5, 15)),
        (date(2026, 5, 15), 0, date(2026, 5, 15)),
    ],
)
def test_add_months(day, months, expected):
    assert dashboard.add_months(day, months) == expected


# --- Continue watching -------------------------------------------------------------------------


def test_watching_show_appears_with_next_episode(user, show):
    shows.mark_episode(user, episode(show, 1, 1))

    [entry] = dashboard.continue_watching(user, "de-DE")

    assert entry.show == show
    assert entry.name == "Dark"
    assert entry.next_episode == episode(show, 1, 2)
    assert entry.next_name == "Lügen"
    assert (entry.progress.watched, entry.progress.aired) == (1, 26)


def test_followed_but_not_started_show_is_not_shown(user, show):
    shows.set_following(user, show, True)

    assert dashboard.continue_watching(user, "de-DE") == []


def test_unfollowed_show_is_not_shown(user, show):
    shows.mark_episode(user, episode(show, 1, 1))
    shows.set_following(user, show, False)

    assert dashboard.continue_watching(user, "de-DE") == []


def test_caught_up_show_is_not_shown(user, show):
    for number in (1, 2, 3):
        shows.mark_season(user, show.seasons.get(number=number))

    assert dashboard.continue_watching(user, "de-DE") == []
    # Still "watching": it comes back when a new episode has aired
    assert UserSeries.objects.get(user=user, title=show).status == UserSeries.Status.WATCHING


def running_season(show, number=3, aired=4):
    """Season `number` is running: `aired` episodes are out, then one more per week."""
    today = timezone.localdate()
    for ep in Episode.objects.filter(season__show=show, season__number=number):
        ep.air_date = today + timedelta(days=7 * (ep.number - aired) - 3)
        ep.save()


def watch_aired(user, show):
    shows.mark_episodes(
        user,
        list(
            Episode.objects.filter(
                season__show=show, season__number__gt=0, air_date__lte=timezone.localdate()
            )
        ),
    )


def test_caught_up_show_waits_for_the_next_episode_of_a_running_season(user, show):
    running_season(show)  # S3 E5 airs in 4 days
    watch_aired(user, show)

    [entry] = dashboard.continue_watching(user, "de-DE")

    assert entry.waiting_for == episode(show, 3, 5)
    assert entry.next_episode == episode(show, 3, 5)
    assert entry.next_name == "Leben und Tod"
    assert entry.days_until == 4
    assert entry.progress.complete


def test_show_waiting_for_a_new_season_is_not_shown(user, show):
    """A season that hasn't started is an announcement, not "continue watching"."""
    for number in (1, 2):
        shows.mark_season(user, show.seasons.get(number=number))
    starts_in(show, 3, 5)

    assert dashboard.continue_watching(user, "de-DE") == []


def test_running_season_without_next_date_is_not_shown(user, show):
    running_season(show)
    Episode.objects.filter(season__show=show, season__number=3, number__gt=4).update(air_date=None)
    watch_aired(user, show)

    assert dashboard.continue_watching(user, "de-DE") == []


def test_waiting_shows_come_after_the_others_soonest_first(user, show):
    later = another_show(1, "Later")
    soon = another_show(2, "Soon")
    ready = another_show(3, "Ready")
    running_season(show, aired=4)  # S3 E5 in 4 days
    running_season(later, aired=3)  # S3 E4 in 4 days, but "Later" sorts after "Dark"
    running_season(soon, aired=5)  # S3 E6 in 4 days as well …
    Episode.objects.filter(season__show=soon, season__number=3, number=6).update(
        air_date=timezone.localdate() + timedelta(days=1)
    )
    for waiting in (show, later, soon):
        watch_aired(user, waiting)
    shows.mark_episode(user, episode(ready, 1, 1), date(2020, 1, 1))  # watched long ago

    entries = dashboard.continue_watching(user, "de-DE")

    assert [e.show.original_title for e in entries] == ["Ready", "Soon", "Dark", "Later"]
    assert [e.waiting_for is None for e in entries] == [True, False, False, False]


def test_show_without_watched_episodes_is_not_shown(user, show):
    first = episode(show, 1, 1)
    shows.mark_episode(user, first)
    shows.unmark_episodes(user, [first])

    assert dashboard.continue_watching(user, "de-DE") == []


def test_only_specials_watched_is_not_shown(user, show):
    shows.mark_episode(user, episode(show, 0, 1))

    assert dashboard.continue_watching(user, "de-DE") == []


@pytest.mark.parametrize("status", [UserSeries.Status.PAUSED, UserSeries.Status.FINISHED])
def test_paused_and_finished_shows_are_not_shown(user, show, status):
    shows.mark_episode(user, episode(show, 1, 1))
    UserSeries.objects.filter(user=user, title=show).update(status=status)

    assert dashboard.continue_watching(user, "de-DE") == []


def names(user):
    return [e.show.original_title for e in dashboard.continue_watching(user, "de-DE")]


def test_last_marked_show_comes_first(user, show):
    """Whatever the watched date: marking puts the show first."""
    other = another_show()
    shows.mark_episode(user, episode(show, 1, 1), date(2024, 5, 1))
    shows.mark_episode(user, episode(other, 1, 1), date(2024, 1, 1))

    assert names(user) == ["Another show", "Dark"]

    shows.mark_episodes(user, [episode(show, 1, 2)], unknown_date=True)

    assert names(user) == ["Dark", "Another show"]


def test_never_placed_shows_most_recently_watched_first(user, show):
    """Shows from before the manual order (and imports) come last, by watched date."""
    other = another_show()
    shows.mark_episode(user, episode(show, 1, 1), date(2024, 5, 1))
    shows.mark_episode(user, episode(other, 1, 1), date(2024, 1, 1))
    UserSeries.objects.update(position=None, positioned_on=None)

    assert names(user) == ["Dark", "Another show"]

    third = another_show(2, "Third")
    shows.mark_episode(user, episode(third, 1, 1), date(2023, 1, 1))

    assert names(user) == ["Third", "Dark", "Another show"]


def test_import_doesnt_change_the_order(user, show):
    other = another_show()
    shows.mark_episode(user, episode(show, 1, 1))
    shows.mark_episode(user, episode(other, 1, 1))

    shows.mark_episodes(user, [episode(show, 1, 2)], unknown_date=True, start_watching=False)

    assert names(user) == ["Another show", "Dark"]


def test_new_episode_brings_a_show_back_to_the_top(user, show):
    """A next episode that aired after the show got its place (caught up, then a new
    episode came out) puts the show first, newest first; after marking or arranging it
    has its place again."""
    other = another_show()
    third = another_show(2, "Third")
    for title in (show, other, third):
        shows.mark_episode(user, episode(title, 1, 1))
    assert names(user) == ["Third", "Another show", "Dark"]

    # Placed before S1 E2 of "Dark" and "Another show" aired (2017-12-01)
    UserSeries.objects.filter(title__in=[show, other]).update(positioned_on=date(2017, 1, 1))
    Episode.objects.filter(season__show=show, season__number=1, number=2).update(
        air_date=date(2017, 12, 2)
    )

    assert names(user) == ["Dark", "Another show", "Third"]

    shows.mark_episode(user, episode(third, 1, 2))

    assert names(user) == ["Third", "Dark", "Another show"]

    dashboard.move(user, show.pk, after=dashboard.END)

    assert names(user) == ["Third", "Another show", "Dark"]


def test_move(user, show):
    other = another_show()
    third = another_show(2, "Third")
    for title in (show, other, third):
        shows.mark_episode(user, episode(title, 1, 1))
    assert names(user) == ["Third", "Another show", "Dark"]

    dashboard.move(user, show.pk, after=None)
    assert names(user) == ["Dark", "Third", "Another show"]

    dashboard.move(user, show.pk, after=third.pk)
    assert names(user) == ["Third", "Dark", "Another show"]

    dashboard.move(user, third.pk, after=dashboard.END)
    assert names(user) == ["Dark", "Another show", "Third"]

    dashboard.move(user, third.pk, after=999)  # unknown: no change
    dashboard.move(user, third.pk, after=third.pk)
    assert names(user) == ["Dark", "Another show", "Third"]


def test_waiting_shows_cant_be_moved(user, show):
    other = another_show()
    shows.mark_episode(user, episode(other, 1, 1))
    running_season(show)
    watch_aired(user, show)

    dashboard.move(user, show.pk, after=None)
    dashboard.move(user, other.pk, after=show.pk)

    assert names(user) == ["Another show", "Dark"]
    assert dashboard.place(user, show.pk) is None


def test_place_and_restore(user, show):
    other = another_show()
    third = another_show(2, "Third")
    for title in (show, other, third):
        shows.mark_episode(user, episode(title, 1, 1))
    place = dashboard.place(user, other.pk)
    assert place == str(third.pk)
    assert dashboard.place(user, third.pk) == ""

    shows.mark_episode(user, episode(other, 1, 2))
    assert names(user) == ["Another show", "Third", "Dark"]
    dashboard.restore(user, other.pk, place)
    assert names(user) == ["Third", "Another show", "Dark"]

    dashboard.restore(user, show.pk, "")
    assert names(user) == ["Dark", "Third", "Another show"]
    dashboard.restore(user, show.pk, "nonsense")
    assert names(user) == ["Dark", "Third", "Another show"]


def test_unknown_dates_count_as_oldest_then_last_marked_first(user, show):
    other = another_show()
    shows.mark_episode(user, episode(show, 1, 1), unknown_date=True)
    shows.mark_episode(user, episode(other, 1, 1), unknown_date=True)

    assert [e.show for e in dashboard.continue_watching(user, "de-DE")] == [other, show]


def test_other_users_shows_are_not_shown(user, other_user, show):
    shows.mark_episode(other_user, episode(show, 1, 1))

    assert dashboard.continue_watching(user, "de-DE") == []


def test_continue_watching_uses_few_queries(user, show, django_assert_max_num_queries):
    for tmdb_id in (1, 2, 3):
        shows.mark_episode(user, episode(another_show(tmdb_id), 1, 1))
    shows.mark_episode(user, episode(show, 1, 1))

    with django_assert_max_num_queries(10):
        entries = dashboard.continue_watching(user, "de-DE")
        [(e.name, e.next_episode.code) for e in entries]

    assert len(entries) == 4


# --- Announcements -------------------------------------------------------------------------------


def test_upcoming_season_of_followed_show_is_announced(user, show):
    shows.set_following(user, show, True)
    starts_in(show, 3, 10)

    [announcement] = dashboard.announcements(user, "de-DE")

    assert announcement.show == show
    assert announcement.name == "Dark"
    assert announcement.season.number == 3
    assert announcement.season_name == "Staffel 3"
    assert announcement.days_until == 10
    assert announcement.show.networks == ["Netflix"]


def test_season_starting_today_is_announced(user, show):
    shows.set_following(user, show, True)
    starts_in(show, 3, 0)

    [announcement] = dashboard.announcements(user, "de-DE")

    assert announcement.days_until == 0


def test_seasons_of_shows_that_are_not_followed_are_not_announced(user, other_user, show):
    shows.set_following(other_user, show, True)
    shows.mark_episode(user, episode(show, 1, 1))
    shows.set_following(user, show, False)  # watching, but not following
    starts_in(show, 3, 10)

    assert dashboard.announcements(user, "de-DE") == []


def test_past_seasons_and_specials_are_not_announced(user, show):
    shows.set_following(user, show, True)
    starts_in(show, 0, 10)

    assert dashboard.announcements(user, "de-DE") == []


def test_announcement_window_comes_from_settings(user, show, settings):
    shows.set_following(user, show, True)
    starts_in(show, 3, 40)

    settings.ANNOUNCEMENT_MONTHS = 1
    assert dashboard.announcements(user, "de-DE") == []

    settings.ANNOUNCEMENT_MONTHS = 2
    assert [a.season.number for a in dashboard.announcements(user, "de-DE")] == [3]


def test_last_day_of_the_window_is_included(user, show, settings):
    settings.ANNOUNCEMENT_MONTHS = 3
    shows.set_following(user, show, True)
    today = timezone.localdate()
    starts_in(show, 3, (dashboard.add_months(today, 3) - today).days)
    starts_in(show, 2, (dashboard.add_months(today, 3) - today).days + 1)

    assert [a.season.number for a in dashboard.announcements(user, "de-DE")] == [3]


def test_announcements_are_sorted_by_date(user, show):
    other = another_show()
    for followed in (show, other):
        shows.set_following(user, followed, True)
    starts_in(show, 3, 30)
    starts_in(other, 2, 5)

    result = dashboard.announcements(user, "de-DE")

    assert [(a.show, a.season.number) for a in result] == [(other, 2), (show, 3)]
    assert result[0].name == "Another show"


def test_season_without_stored_name_gets_a_default_name(user, show):
    shows.set_following(user, show, True)
    starts_in(show, 3, 10)
    show.seasons.get(number=3).translations.all().delete()

    # Translated default name (tests run in German)
    assert dashboard.announcements(user, "de-DE")[0].season_name == "Staffel 3"


def test_season_starts_with_its_first_episode(user, show):
    # TMDB's season date can be a day earlier than the first episode
    shows.set_following(user, show, True)
    starts_in(show, 3, 10)
    Season.objects.filter(show=show, number=3).update(
        air_date=timezone.localdate() + timedelta(days=9)
    )

    [announcement] = dashboard.announcements(user, "de-DE")

    assert announcement.starts == timezone.localdate() + timedelta(days=10)
    assert announcement.days_until == 10


def test_season_date_counts_when_no_episode_has_a_date(user, show):
    shows.set_following(user, show, True)
    starts_in(show, 3, 10)
    Episode.objects.filter(season__show=show, season__number=3).update(air_date=None)

    [announcement] = dashboard.announcements(user, "de-DE")

    assert announcement.days_until == 10


def test_season_with_aired_first_episode_is_not_announced(user, show):
    # Already running: the first episode aired yesterday, the season date is in the future
    shows.set_following(user, show, True)
    starts_in(show, 3, 10)
    Episode.objects.filter(season__show=show, season__number=3, number=1).update(
        air_date=timezone.localdate() - timedelta(days=1)
    )

    assert dashboard.announcements(user, "de-DE") == []
