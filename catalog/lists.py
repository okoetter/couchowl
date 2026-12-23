"""Lists and "watched" state of a user. Views stay thin; the rules live here."""

from django.db import IntegrityError, transaction
from django.db.models import F, Max
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _

from . import services, shows, sorting
from .models import ListItem, MediaType, Title, UserList, WatchedMovie


class FollowedShows:
    """The system list "Followed shows": computed from the followed shows, not stored.

    Behaves like a UserList where the list page needs it (`pk`, `name`, `items`, URL),
    so the same views and templates show it. It can't be renamed, deleted or edited.
    """

    pk = "followed"  # used in URLs: /lists/followed/
    is_system = True

    def __init__(self, user):
        self.user = user

    def __str__(self):
        return self.name

    @property
    def name(self) -> str:
        return _("Followed shows")

    @property
    def sort(self) -> str:
        """Sort order (catalog.models.ListSort), saved on the user: there is no list row."""
        return self.user.followed_list_sort

    @property
    def items(self):
        """UserSeries rows; like ListItem they have `pk` and `title`."""
        return shows.followed_shows(self.user)

    def get_absolute_url(self):
        return reverse("catalog:list_detail", args=[self.pk])


def set_sort(user_list: UserList | FollowedShows, sort: str) -> None:
    """Save the sort order of a list ("Followed shows": on the user)."""
    if user_list.is_system:
        user_list.user.followed_list_sort = sort
        user_list.user.save(update_fields=["followed_list_sort"])
    else:
        user_list.sort = sort
        user_list.save(update_fields=["sort"])


def lists_for_title(user, title: Title | None) -> list[UserList]:
    """All lists of `user`; each gets `.contains` = whether `title` is on it."""
    lists = list(user.lists.all())
    member_of = set()
    if title is not None:
        member_of = set(
            ListItem.objects.filter(user_list__user=user, title=title).values_list(
                "user_list_id", flat=True
            )
        )
    for user_list in lists:
        user_list.contains = user_list.pk in member_of
    return lists


def find_or_create_list(user, name: str) -> UserList:
    """The user's list called `name` (ignoring case), created if it doesn't exist."""
    name = " ".join(name.split())
    existing = user.lists.filter(name__iexact=name).first()
    if existing:
        return existing
    try:
        with transaction.atomic():
            return user.lists.create(name=name)
    except IntegrityError:  # created at the same moment by another request
        return user.lists.get(name__iexact=name)


def add_to_list(user_list: UserList, title: Title) -> None:
    """Add `title`; adding it a second time changes nothing. In a list with a manual
    order it goes to the end (a batch import keeps the order of its lines)."""
    item, created = ListItem.objects.get_or_create(user_list=user_list, title=title)
    if created:
        _append(user_list, item)


def remove_from_list(user_list: UserList, title: Title) -> None:
    ListItem.objects.filter(user_list=user_list, title=title).delete()


def restore_item(user_list: UserList, title: Title, added_at, position=None) -> None:
    """Undo for removing: the entry comes back with its old date and position, so at its
    old place (removing leaves a gap in the positions). Already back in the list (added
    again meanwhile): nothing changes."""
    item, created = ListItem.objects.get_or_create(user_list=user_list, title=title)
    if created:
        # `auto_now_add` ignores a given value when creating; set it afterwards
        ListItem.objects.filter(pk=item.pk).update(added_at=added_at)
        if position is not None and _has_manual_order(user_list):
            ListItem.objects.filter(pk=item.pk).update(position=position)
        else:
            _append(user_list, item)


# --- Manual order ----------------------------------------------------------------------------


def start_manual_order(user_list: UserList, shown_sort: str, language: str) -> None:
    """First switch to "Manual": the order shown so far (`shown_sort`) becomes the manual
    order. Later switches keep the manual order that was arranged."""
    if _has_manual_order(user_list):
        return
    items = list(user_list.items.select_related("title"))
    translations = services.best_translations([item.title for item in items], language)
    for item in items:
        item.translation = translations.get(item.title_id)
    _renumber(sorting.sort_items(items, shown_sort))


END = -1  # move_item(after=END): to the end of the list


def move_item(user_list: UserList, item: ListItem, *, after: int | None) -> None:
    """Manual order: put `item` right after the entry with pk `after`; None = at the top,
    END = at the end. With a filter, `after` is the visible entry above the drop place;
    hidden entries keep their order."""
    items = [
        other
        for other in user_list.items.order_by(F("position").asc(nulls_last=True), "added_at", "pk")
        if other.pk != item.pk
    ]
    if after is None:
        index = 0
    elif after == END:
        index = len(items)
    else:
        pks = [other.pk for other in items]
        index = pks.index(after) + 1 if after in pks else len(items)
    items.insert(index, item)
    _renumber(items)


def _has_manual_order(user_list: UserList) -> bool:
    return user_list.items.filter(position__isnull=False).exists()


def _append(user_list: UserList, item: ListItem) -> None:
    """New entry of a list with a manual order: at the end. Other lists: no position."""
    last = user_list.items.aggregate(last=Max("position"))["last"]
    if last is not None:
        item.position = last + 1
        item.save(update_fields=["position"])


def _renumber(items: list[ListItem]) -> None:
    """Positions 0, 1, 2, … in the order of `items`; saves only the changed ones."""
    changed = []
    for position, item in enumerate(items):
        if item.position != position:
            item.position = position
            changed.append(item)
    ListItem.objects.bulk_update(changed, ["position"])


# --- Watched movies ------------------------------------------------------------------------


def mark_watched(user, movie: Title, watched_at=None, *, unknown_date=False) -> WatchedMovie:
    """Mark a movie as watched. Default date: today; `unknown_date` stores no date.

    Watching again simply replaces the date (only the last date is kept).
    """
    if not unknown_date and watched_at is None:
        watched_at = timezone.localdate()
    watched, _created = WatchedMovie.objects.update_or_create(
        user=user, title=movie, defaults={"watched_at": None if unknown_date else watched_at}
    )
    return watched


def unmark_watched(user, movie: Title) -> None:
    WatchedMovie.objects.filter(user=user, title=movie).delete()


def watched_movie_ids(user, tmdb_ids) -> set[int]:
    """TMDB IDs of the given movies that `user` has watched (e.g. for search results)."""
    return set(
        WatchedMovie.objects.filter(
            user=user, title__media_type="movie", title__tmdb_id__in=list(tmdb_ids)
        ).values_list("title__tmdb_id", flat=True)
    )


def watched_keys(user, items) -> set[str]:
    """Keys ("movie-155") of the given search results or recommendations that `user` has
    watched: movies marked as watched, shows with every aired episode watched.
    """
    movie_ids = [item.tmdb_id for item in items if item.media_type == MediaType.MOVIE]
    show_ids = [item.tmdb_id for item in items if item.media_type == MediaType.TV]
    watched = {f"movie-{i}" for i in watched_movie_ids(user, movie_ids)}
    return watched | {f"tv-{i}" for i in shows.watched_show_ids(user, show_ids)}
