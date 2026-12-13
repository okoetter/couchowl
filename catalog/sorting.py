"""Sort orders of the list page (saved per list, see ListSort).

Lists are small and loaded completely (translations, progress), so sorting happens in
Python after filtering, with the names the user actually sees.
"""

import re
import unicodedata

from django.utils.translation import gettext as _

from .models import MIN_VOTES, ListSort


def sort_choices(user_list) -> list[tuple[str, str]]:
    """(value, label) of every sort order; "Followed shows" says "followed", not "added"."""
    labels = dict(ListSort.choices)
    if user_list.is_system:
        # Computed list: no entries of its own whose order could be stored
        del labels[ListSort.MANUAL]
        labels[ListSort.ADDED_DESC] = _("Recently followed")
        labels[ListSort.ADDED_ASC] = _("First followed")
    return list(labels.items())


def sort_items(items: list, sort: str) -> list:
    """`items`: ListItem or UserSeries rows with `.title` and `.translation` (or None).

    Ties and titles without a value (no release date, too few votes) are ordered by
    name; titles without a value always come last, in both directions.
    """
    by_name = sorted(items, key=lambda item: (name_key(display_name(item)), item.pk))
    if sort == ListSort.TITLE:
        return by_name
    if sort in (ListSort.ADDED_DESC, ListSort.ADDED_ASC):
        # Same as the old fixed order ("-added_at", "-pk"), or its reverse
        return sorted(items, key=_added_key, reverse=sort == ListSort.ADDED_DESC)
    if sort in (ListSort.RELEASE_DESC, ListSort.RELEASE_ASC):
        known = [item for item in by_name if item.title.release_date]
        # Python's sort is stable (also with reverse=True): same date stays in name order
        known.sort(key=lambda item: item.title.release_date, reverse=sort == ListSort.RELEASE_DESC)
        return known + [item for item in by_name if not item.title.release_date]
    if sort == ListSort.MANUAL:
        # Entries without a position (shouldn't happen once "Manual" was chosen) at the end
        return sorted(items, key=_position_key)
    if sort == ListSort.RATING:
        rated = [item for item in by_name if _has_rating(item.title)]
        rated.sort(key=lambda item: item.title.vote_average, reverse=True)
        return rated + [item for item in by_name if not _has_rating(item.title)]
    return items


def display_name(item) -> str:
    """The name shown in the list: translation, else the original title."""
    translation = item.translation
    return (translation.name if translation else "") or item.title.original_title


def name_key(name: str) -> list[tuple]:
    """Sort key for names: case and accents ignored ("Ärger" next to "Arger"), numbers
    by value ("Saw 9" before "Saw 10"), numbers before letters."""
    text = unicodedata.normalize("NFKD", name.casefold())
    text = "".join(char for char in text if not unicodedata.combining(char))
    return [
        (0, int(part), "") if part.isascii() and part.isdigit() else (1, 0, part)
        for part in re.split(r"([0-9]+)", text)
        if part
    ]


def _added_key(item) -> tuple:
    # ListItem: added to the list; UserSeries ("Followed shows"): followed (may be empty)
    added = getattr(item, "added_at", None) or getattr(item, "followed_at", None)
    return (added is not None, added or 0, item.pk)


def _position_key(item) -> tuple:
    return (item.position is None, item.position or 0, *_added_key(item)[1:])


def _has_rating(title) -> bool:
    return title.vote_average is not None and title.vote_count >= MIN_VOTES
