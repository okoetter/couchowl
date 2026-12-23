import pytest
from django.conf import settings
from django.urls import reverse


def test_dashboard_renders_in_german_by_default(auth_client):
    response = auth_client.get(reverse("core:dashboard"))

    assert response.status_code == 200
    content = response.content.decode()
    assert '<html lang="de-de"' in content
    assert "Weiterschauen" in content
    # Navigation is translated and marks the current page
    assert "Demnächst" in content
    assert 'aria-current="page"' in content


def test_app_name_appears_in_title_navigation_and_footer(auth_client):
    content = auth_client.get(reverse("core:dashboard")).content.decode()

    assert settings.APP_NAME == "Couch Owl"
    assert "· Couch Owl</title>" in content
    assert "<strong>Couch Owl</strong>" in content
    assert f"<span>Couch Owl {settings.VERSION}</span>" in content


def test_assets_are_served_locally_without_cdn(auth_client):
    content = auth_client.get(reverse("core:dashboard")).content.decode()

    assert "/static/vendor/htmx.min.js" in content
    assert "/static/vendor/pico.min.css" in content
    for cdn in ("jsdelivr", "unpkg", "cdnjs", "googleapis"):
        assert cdn not in content


@pytest.mark.django_db
def test_health_reports_ok_and_version(client):
    response = client.get(reverse("core:health"))

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": settings.VERSION}


def test_health_rejects_post(client):
    assert client.post(reverse("core:health")).status_code == 405


@pytest.mark.django_db
def test_manifest_is_valid_pwa_manifest(client):
    response = client.get(reverse("core:manifest"))

    assert response.status_code == 200
    assert response["Content-Type"] == "application/manifest+json"
    data = response.json()
    assert data["name"] == data["short_name"] == "Couch Owl"
    assert data["display"] == "standalone"
    assert data["start_url"] == "/"
    assert data["description"] == "Deine Watchlist für Filme und Serien"
    sizes = {icon["sizes"] for icon in data["icons"]}
    assert {"192x192", "512x512"} <= sizes
    assert any(icon.get("purpose") == "maskable" for icon in data["icons"])


def test_favicon_ico_is_served_at_the_fixed_address(client):
    response = client.get("/favicon.ico")

    assert response.status_code == 200
    assert response["Content-Type"] == "image/x-icon"
    # Type 1 (icon) with three images: 16, 32 and 48 px
    assert b"".join(response.streaming_content)[:6] == b"\x00\x00\x01\x00\x03\x00"


def test_pages_and_admin_link_the_icons(auth_client, admin_client):
    for client, url_name in ((auth_client, "core:dashboard"), (admin_client, "admin:index")):
        content = client.get(reverse(url_name)).content.decode()

        assert '<link rel="icon" href="/favicon.ico"' in content
        assert "core/icon.svg" in content
