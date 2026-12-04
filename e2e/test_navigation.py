"""Navigation on phones: the bottom tab bar (centered, current page clearly marked) and
the loading state while the next page loads."""

import pytest
from playwright.sync_api import expect

from e2e.conftest import LOCALE, login

pytestmark = pytest.mark.e2e


@pytest.fixture
def phone(browser):
    context = browser.new_context(
        locale=LOCALE, viewport={"width": 412, "height": 900}, is_mobile=True, has_touch=True
    )
    yield context.new_page()
    context.close()


def test_tab_bar_is_centered(live_server, member, phone):
    login(phone, live_server.url, "anna")
    links = phone.locator(".app-nav ul a")

    first = links.first.bounding_box()
    last = links.last.bounding_box()
    width = phone.viewport_size["width"]
    # Same distance to both screen edges (Pico once shifted the bar to the left)
    assert first["x"] == pytest.approx(width - (last["x"] + last["width"]), abs=1)
    assert first["x"] >= 8  # clear of rounded screen corners


def test_current_page_has_a_tinted_icon(live_server, member, phone):
    login(phone, live_server.url, "anna")
    phone.goto(f"{live_server.url}/search/")

    def icon_background(name):
        icon = phone.locator(".app-nav ul a", has_text=name).locator("svg")
        return icon.evaluate("svg => getComputedStyle(svg).backgroundColor")

    assert icon_background("Dashboard") == "rgba(0, 0, 0, 0)"
    assert icon_background("Suche") != "rgba(0, 0, 0, 0)"


def test_following_a_link_shows_the_loading_state(live_server, member, phone):
    """An installed app has no browser loading bar: the tapped link stays tinted and a
    loading bar appears at the top until the next page is there."""
    member.lists.create(name="Watchlist")
    login(phone, live_server.url, "anna")
    phone.goto(f"{live_server.url}/lists/")

    # Keep the page: cancel the navigation after couchowl.js has handled the click
    # (window listeners run after the document listener)
    phone.evaluate("addEventListener('click', (event) => event.preventDefault())")
    link = phone.get_by_role("link", name="Watchlist")
    link.click()

    expect(link).to_have_attribute("data-pending", "")
    # The bar appears after a short delay (fast pages don't flash it)
    phone.wait_for_function("getComputedStyle(document.body, '::before').opacity === '1'")
    # A background color: the tint stays on touch screens (no hover there)
    tint = link.evaluate("a => getComputedStyle(a).backgroundColor")
    assert tint != "rgba(0, 0, 0, 0)"

    # Back from the bfcache: the page doesn't show the loading state anymore
    phone.evaluate("dispatchEvent(new PageTransitionEvent('pageshow', {persisted: true}))")
    expect(link).not_to_have_attribute("data-pending", "")
    assert phone.evaluate("getComputedStyle(document.body, '::before').content") == "none"


def test_jumps_and_new_tabs_show_no_loading_state(live_server, member, phone):
    login(phone, live_server.url, "anna")
    phone.goto(f"{live_server.url}/about/")
    phone.evaluate(
        """() => {
            const add = (href, target) => {
                const a = document.createElement("a");
                a.href = href;
                a.textContent = href + (target || "");
                if (target) a.target = target;
                document.querySelector("main").append(a);
            };
            add("#top");
            add("/lists/", "_blank");
        }"""
    )
    phone.get_by_role("link", name="#top", exact=True).click()
    # target="_blank" opens a new tab: this page stays as it is
    with phone.context.expect_page() as new_tab:
        phone.get_by_role("link", name="/lists/_blank").click()
    new_tab.value.close()
    assert phone.evaluate("document.body.dataset.navigating") is None
    assert phone.locator("a[data-pending]").count() == 0
