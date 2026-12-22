""" "Discover" on the search page in a real browser: toggles, typing and emptying the
field, rating a row with "Undo", and the focus of the search field."""

import pytest
from playwright.sync_api import expect

from conftest import load_tmdb_fixture
from e2e.conftest import LOCALE, login, wait_for_htmx

pytestmark = pytest.mark.e2e


@pytest.fixture
def watched(member, fake_tmdb):
    """ "The Dark Knight" loved (its recommendations fill "For you"), two movies to rate."""
    from datetime import date

    from catalog import lists, ratings, services
    from catalog.models import Rating

    titles = []
    for tmdb_id, name in ((155, "The Dark Knight"), (156, "Arrival"), (157, "Heat")):
        data = load_tmdb_fixture("movie_155")
        data.update(id=tmdb_id, original_title=name)
        for translation in data["translations"]["translations"]:
            translation["data"]["title"] = ""  # use the original title as name
        titles.append(services.save_title("movie", data, "de-DE").title)
    for title, day in zip(titles, (1, 2, 3), strict=True):
        lists.mark_watched(member, title, date(2026, 1, day))
    ratings.set_rating(member, titles[0], Rating.Value.LOVE)
    for item in load_tmdb_fixture("movie_155")["recommendations"]["results"]:
        for size in ("w92", "w185"):
            fake_tmdb.add_image(size, item["poster_path"].lstrip("/"))
    return titles


def test_rate_a_row_and_undo(live_server, member, page, watched):
    login(page, live_server.url, "anna")
    page.goto(f"{live_server.url}/search/")
    expect(page.get_by_role("button", name="Für dich")).to_have_attribute("aria-current", "true")
    expect(page.locator(".discover-list > li")).to_have_count(5)

    page.get_by_role("button", name="Bewerten (2)").click()
    expect(page.locator(".discover-list > li")).to_have_count(2)
    page.get_by_role("group", name="„Heat“ bewerten").get_by_role(
        "button", name="Nicht mein Fall"
    ).click()

    expect(page.locator("#discover-movie-157")).to_have_count(0)
    expect(page.get_by_role("button", name="Bewerten (1)")).to_be_visible()
    page.locator(".toast").get_by_role("button", name="Rückgängig").click()
    expect(page.locator("#discover-movie-157")).to_be_visible()
    expect(page.get_by_role("button", name="Bewerten (2)")).to_be_visible()


def test_emptying_the_field_brings_back_the_same_view(live_server, member, page, fake_tmdb):
    fake_tmdb.add("/3/search/multi", json=load_tmdb_fixture("search_multi"))
    login(page, live_server.url, "anna")
    page.goto(f"{live_server.url}/search/")
    page.get_by_role("button", name="Serien").click()
    wait_for_htmx(page)

    search = page.get_by_placeholder("Film oder Serie")
    search.press_sequentially("dark")
    expect(page.get_by_text("The Dark Knight").first).to_be_visible()
    expect(page.get_by_role("heading", name="Entdecken")).to_have_count(0)
    search.fill("")

    expect(page.get_by_role("heading", name="Entdecken")).to_be_visible()
    expect(page.get_by_role("button", name="Serien")).to_have_attribute("aria-current", "true")


def test_search_field_is_focused_only_with_a_mouse(live_server, member, page, browser):
    login(page, live_server.url, "anna")
    page.goto(f"{live_server.url}/search/")
    expect(page.get_by_placeholder("Film oder Serie")).to_be_focused()

    context = browser.new_context(
        locale=LOCALE, viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True
    )
    phone = context.new_page()
    login(phone, live_server.url, "anna")
    phone.goto(f"{live_server.url}/search/")
    expect(phone.get_by_placeholder("Film oder Serie")).not_to_be_focused()
    context.close()
