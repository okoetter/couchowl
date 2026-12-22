"""The user's own ratings: "not for me", "okay", "I like it", "I love it" (or not rated).

Rated on the detail page (a group of four thumbs). After marking a movie, or the last
aired episode of a show, a message asks for a rating, if the user hasn't rated the title
yet and hasn't switched the question off (User.ask_for_rating). Shows are rated as a
whole, not per season. "Okay" is a deliberate choice ("known, no opinion"), unlike not
rated: the question isn't asked again. Liked titles are the sources of the
recommendations (catalog.recommendations), where titles can be rated too ("Discover").
"""

from django.template.loader import render_to_string

from . import services, shows
from .models import Rating, Title


def rating_of(user, title: Title) -> int | None:
    """The user's rating (a Rating.Value), None if not rated."""
    return Rating.objects.filter(user=user, title=title).values_list("value", flat=True).first()


def set_rating(user, title: Title, value: int | None) -> None:
    """Rate `title`; None removes the rating (back to "not rated")."""
    if value is None:
        Rating.objects.filter(user=user, title=title).delete()
    else:
        Rating.objects.update_or_create(user=user, title=title, defaults={"value": value})


def parse_value(raw: str) -> int | None:
    """A rating from a form: "-1", "0", "1" or "2"; "" = remove. ValueError for anything else."""
    if raw == "":
        return None
    value = int(raw)
    if value not in Rating.Value.values:
        raise ValueError(raw)
    return value


def should_ask(user, title: Title) -> bool:
    """Ask for a rating now, after something was marked as watched?

    Only if the user wants the question and hasn't rated the title; for shows only once
    every aired episode is watched (a new season later doesn't ask again once rated).
    """
    if not user.ask_for_rating or Rating.objects.filter(user=user, title=title).exists():
        return False
    return title.is_movie or shows.progress(user, [title])[title.pk].complete


def prompt(user, title: Title, *, message="", undo=None, on_detail=False) -> dict | None:
    """Context of the question "How did you like …?" (catalog/_rating.html#prompt), or
    None if there is nothing to ask (see should_ask).

    `message`: what was just done, e.g. "S3 E8 watched."; `undo`: {"url", "fields",
    "target"} for an "Undo" of that action (the message replaces its own "Undo"
    message); `on_detail`: shown on the detail page, the answer updates the thumbs there.
    """
    if not should_ask(user, title):
        return None
    translation = services.best_translations([title], user.effective_tmdb_language).get(title.pk)
    return {
        "title": title,
        "name": translation.name if translation else title.original_title,
        "message": message,
        "undo": undo,
        "on_detail": on_detail,
        "choices": Rating.Value.choices,
    }


def context(user, title: Title) -> dict:
    """What the thumbs on the detail page (catalog/_rating.html#group) need."""
    return {
        "title": title,
        "rating": rating_of(user, title),
        "rating_choices": Rating.Value.choices,
    }


def prompt_html(request, prompt_context: dict) -> bytes:
    """The question for an htmx answer: replaces the #toast region "out of band"."""
    html = render_to_string(
        "catalog/_rating.html#prompt-region", {"rating_prompt": prompt_context}, request=request
    )
    return html.encode()
