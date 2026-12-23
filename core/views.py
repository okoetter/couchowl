from pathlib import Path

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_not_required
from django.db import connection
from django.http import FileResponse, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.templatetags.static import static
from django.urls import reverse
from django.utils.cache import patch_vary_headers
from django.utils.translation import gettext as _
from django.utils.translation import ngettext
from django.views.decorators.cache import cache_control
from django.views.decorators.http import require_GET, require_POST, require_safe

from accounts.throttle import hit
from catalog import dashboard as dashboard_rules
from catalog import ratings, recommendations, reset, shows, sync, tmdb
from catalog.models import Episode, MediaType, Title


def _is_htmx_fragment_request(request) -> bool:
    """htmx asks for a page fragment; a history restore (back button) needs the full page."""
    return (
        request.headers.get("HX-Request") == "true"
        and request.headers.get("HX-History-Restore-Request") != "true"
    )


def _dashboard_context(request) -> dict:
    language = request.user.effective_tmdb_language
    watching = dashboard_rules.continue_watching(request.user, language)
    return {
        "watching": watching,
        # "Arrange" needs two shows with a next episode (waiting ones can't be moved)
        "can_arrange": sum(entry.waiting_for is None for entry in watching) > 1,
        "announcements": dashboard_rules.announcements(request.user, language),
        "announcement_months": settings.ANNOUNCEMENT_MONTHS,
        "follows_shows": shows.followed_shows(request.user).exists(),
        # Nothing entered yet (no lists, nothing watched or followed): point to the import.
        # Not for everyone without a show in progress, e.g. people who only track movies.
        "has_no_data": reset.user_data(request.user).is_empty,
    }


@require_GET
def dashboard(request):
    """Start page: shows to continue watching, announced seasons and a few recommendations
    (database only)."""
    # Not in _dashboard_context: the htmx answers only need "Continue watching"
    context = _dashboard_context(request) | {
        "recommendations": recommendations.daily(
            request.user, request.user.effective_tmdb_language
        ),
        "has_liked_titles": recommendations.has_sources(request.user),
    }
    return render(request, "core/dashboard.html", context)


@require_POST
def watch_next(request, tmdb_id):
    """Check button on the dashboard: mark the show's next episode as watched (today).

    `undo=<episode id>` takes it back. htmx gets as little as possible (posters must not
    flicker): only the entry's text and button (or the date of the next episode when the
    show is caught up but its season is still running), or the entry disappears when the
    show is caught up; plus the message "S2 E5 watched · Undo".
    """
    show = get_object_or_404(Title, media_type=MediaType.TV, tmdb_id=tmdb_id)
    if undo := request.POST.get("undo"):
        episode = get_object_or_404(Episode, pk=undo, season__show=show)
        shows.unmark_episodes(request.user, [episode])
        if (place := request.POST.get("place")) is not None:
            dashboard_rules.restore(request.user, show.pk, place)
        if not _is_htmx_fragment_request(request):
            return redirect("core:dashboard")
        # The whole section ("morph" keeps the posters): the entry may have disappeared
        response = render(request, "core/dashboard.html#watching", _dashboard_context(request))
        response.content += _toast(request, show, None).encode()
        return response

    # Marking puts the show first (catalog.dashboard), but the card stays where it is until
    # the page is loaded again: the next tap must not hit another card
    place = dashboard_rules.place(request.user, show.pk)
    episode = shows.watch_next(request.user, show)
    if not _is_htmx_fragment_request(request):
        if episode is not None:
            messages.success(request, _("%(episode)s watched.") % {"episode": episode.code})
        return redirect("core:dashboard")

    context = _dashboard_context(request)
    entry = next((e for e in context["watching"] if e.show.pk == show.pk), None)
    if not context["watching"]:
        response = render(request, "core/dashboard.html#watching", context)
        response["HX-Retarget"] = "#watching"
        response["HX-Reswap"] = "innerHTML"
    elif entry is None:
        response = HttpResponse("")
        response["HX-Retarget"] = "closest li"
        response["HX-Reswap"] = "outerHTML"
    else:
        response = render(request, "core/dashboard.html#watching-entry", {"entry": entry})
    # The last aired episode: "How did you like …?" (with "Undo") instead of the message
    rating_prompt = None
    if episode is not None:
        rating_prompt = ratings.prompt(
            request.user,
            show,
            message=_("%(code)s watched.") % {"code": episode.code},
            undo={
                "url": reverse("core:watch_next", args=[show.tmdb_id]),
                "fields": dashboard_rules.undo_fields(episode, place),
                "target": "#watching",
            },
        )
    if rating_prompt is not None:
        response.content += ratings.prompt_html(request, rating_prompt)
    elif episode is not None:
        response.content += _toast(request, show, episode, place).encode()
    patch_vary_headers(response, ["HX-Request"])
    return response


@require_POST
def watching_move(request, tmdb_id):
    """Arranging "Continue watching": `to=top|bottom` (buttons) or `after=<show id>`
    (dragging: the show now above it; empty: at the top). Answer: the whole section,
    morphed (a no-op when the browser already shows the new order)."""
    show = get_object_or_404(Title, media_type=MediaType.TV, tmdb_id=tmdb_id)
    to, after = request.POST.get("to"), request.POST.get("after", "")
    if to == "top" or (to is None and after == ""):
        dashboard_rules.move(request.user, show.pk, after=None)
    elif to == "bottom":
        dashboard_rules.move(request.user, show.pk, after=dashboard_rules.END)
    elif after.isdigit():
        dashboard_rules.move(request.user, show.pk, after=int(after))
    if not _is_htmx_fragment_request(request):
        return redirect("core:dashboard")
    response = render(request, "core/dashboard.html#watching", _dashboard_context(request))
    patch_vary_headers(response, ["HX-Request"])
    return response


def _toast(request, show: Title, episode: Episode | None, place: str | None = None) -> str:
    """The "S2 E5 watched · Undo" message (htmx puts it in place by its id)."""
    context = {
        "message": _("%(code)s watched") % {"code": episode.code} if episode else "",
        "undo_url": reverse("core:watch_next", args=[show.tmdb_id]),
        "undo_fields": dashboard_rules.undo_fields(episode, place),
        "undo_target": "#watching",
    }
    return render_to_string("catalog/_toast.html", context, request=request)


@require_GET
def upcoming(request):
    """Page "Upcoming": all known dates of followed shows, grouped by month (database only)."""
    language = request.user.effective_tmdb_language
    context = {
        "entries": dashboard_rules.upcoming(request.user, language),
        "follows_shows": shows.followed_shows(request.user).exists(),
        # Nothing entered yet (no lists, nothing watched or followed): point to the import.
        # Not for everyone without a show in progress, e.g. people who only track movies.
        "has_no_data": reset.user_data(request.user).is_empty,
    }
    return render(request, "core/upcoming.html", context)


# "Refresh all" may take a while (one TMDB request per show and language); once per window
REFRESH_ALL_LIMIT = 1
REFRESH_ALL_WINDOW_SECONDS = 300


@require_POST
def upcoming_refresh(request):
    """Button "Refresh all": reload the followed shows from TMDB (see catalog.sync)."""
    if not hit(f"refresh-all:{request.user.pk}", REFRESH_ALL_LIMIT, REFRESH_ALL_WINDOW_SECONDS):
        messages.warning(request, _("Everything was just refreshed. Please wait a few minutes."))
        return redirect("core:upcoming")
    try:
        result = sync.refresh_followed(request.user)
    except tmdb.TMDBNotConfigured:
        messages.error(request, _("The administrator has not set up TMDB yet."))
        return redirect("core:upcoming")
    if result.failed and not result.updated:
        messages.error(request, _("TMDB can't be reached right now. Please try again later."))
    elif result.failed:
        total = len(result.updated) + len(result.failed)
        messages.warning(
            request,
            ngettext(
                "%(updated)s of %(total)s show refreshed. The others could not be loaded.",
                "%(updated)s of %(total)s shows refreshed. The others could not be loaded.",
                total,
            )
            % {"updated": len(result.updated), "total": total},
        )
    else:
        messages.success(
            request,
            ngettext("%(count)s show refreshed.", "%(count)s shows refreshed.", len(result.updated))
            % {"count": len(result.updated)},
        )
    return redirect("core:upcoming")


@login_not_required
@require_GET
def health(request):
    """Used by the Docker healthcheck. Verifies the database is reachable."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        db_ok = True
    except Exception:
        db_ok = False
    return JsonResponse(
        {"status": "ok" if db_ok else "error", "version": settings.VERSION},
        status=200 if db_ok else 503,
    )


@login_not_required
@require_GET
def about(request):
    """Version, license, source code and data sources (TMDB, JustWatch). Public, so that
    the source code (AGPL) and the legal links are available to every visitor."""
    context = {
        "source_url": settings.SOURCE_URL,
        # Shown without "https://", e.g. "github.com/okoetter/couchowl"
        "source_label": settings.SOURCE_URL.split("://", 1)[-1].rstrip("/"),
    }
    return render(request, "core/about.html", context)


@login_not_required
@require_GET
@cache_control(max_age=86400)
def manifest(request):
    """PWA web app manifest. Served by Django so name and start URL are translatable."""
    data = {
        "name": settings.APP_NAME,
        "short_name": settings.APP_NAME,
        "description": _("Your watchlist for movies and TV shows"),
        "lang": request.LANGUAGE_CODE,
        "start_url": reverse("core:dashboard"),
        "scope": "/",
        "display": "standalone",
        "background_color": "#1a2b4a",
        "theme_color": "#1a2b4a",
        "icons": [
            {"src": static("core/icon-192.png"), "sizes": "192x192", "type": "image/png"},
            {"src": static("core/icon-512.png"), "sizes": "512x512", "type": "image/png"},
            {
                "src": static("core/icon-maskable-512.png"),
                "sizes": "512x512",
                "type": "image/png",
                "purpose": "maskable",
            },
            {"src": static("core/icon.svg"), "sizes": "any", "type": "image/svg+xml"},
        ],
    }
    return JsonResponse(data, content_type="application/manifest+json")


@login_not_required
@require_safe
@cache_control(max_age=86400)
def favicon(request):
    """Browsers and other programs ask for /favicon.ico without reading the HTML first, so
    it needs this fixed address (static files have a hash in their name)."""
    path = Path(__file__).resolve().parent / "static" / "core" / "favicon.ico"
    return FileResponse(path.open("rb"), content_type="image/x-icon")
