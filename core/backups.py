"""Consistent copies of the SQLite database for the host's backup (`manage.py backup`).

Couch Owl only makes the copy; keeping backups safe (other disk, cloud, versions) is the
job of the host. Copying a SQLite file while Couch Owl writes to it
can give a broken copy; SQLite's backup API always gives a consistent one.

A failed backup is remembered in a status file, so admins see a notice in the app and get
one e-mail (see backup_problem and notify_admins).
"""

import contextlib
import json
import logging
import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.mail import send_mail
from django.db.migrations.recorder import MigrationRecorder
from django.template.loader import render_to_string
from django.utils import timezone, translation

logger = logging.getLogger(__name__)

# couchowl-20261113-030000.sqlite3; other files in the directory are never touched
BACKUP_NAME = re.compile(r"^couchowl-\d{8}-\d{6}\.sqlite3$")


OTHER_DATABASE = (
    "Backups are only built in for SQLite. For PostgreSQL use pg_dump, "
    "e.g. docker compose exec db pg_dump -U couchowl couchowl > couchowl.sql"
)


class BackupError(Exception):
    pass


def database_path(database: dict) -> Path:
    """The SQLite file of a DATABASES entry; other databases have their own tools."""
    if not database["ENGINE"].endswith("sqlite3"):
        raise BackupError(OTHER_DATABASE)
    path = Path(database["NAME"])
    if not path.is_file():
        raise BackupError(f"Database file not found: {path}")
    return path


def create_backup(database: Path, backup_dir: Path, keep: int) -> tuple[Path, list[Path]]:
    """Copy `database` to `backup_dir` and keep only the newest `keep` backups.

    Returns the new backup and the removed old ones.
    """
    if keep < 1:
        raise BackupError("BACKUP_KEEP must be at least 1.")
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = timezone.localtime().strftime("%Y%m%d-%H%M%S")
    target = backup_dir / f"couchowl-{stamp}.sqlite3"
    # Write to a hidden temporary file first: the rotation (and the host's backup)
    # never sees a half-written copy
    temp = backup_dir / f".{target.name}.tmp"
    try:
        # Read-only, so a wrong path never creates an empty database
        with (
            contextlib.closing(sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True)) as src,
            contextlib.closing(sqlite3.connect(temp)) as dst,
        ):
            src.backup(dst)
            result = dst.execute("PRAGMA quick_check").fetchone()[0]
        if result != "ok":
            raise BackupError(f"The copy failed the integrity check: {result}")
        temp.replace(target)
    finally:
        temp.unlink(missing_ok=True)
    return target, rotate(backup_dir, keep)


def rotate(backup_dir: Path, keep: int) -> list[Path]:
    """Delete all but the newest `keep` backups (by the time stamp in the name)."""
    backups = sorted(p for p in backup_dir.iterdir() if BACKUP_NAME.match(p.name))
    old = backups[:-keep]
    for path in old:
        path.unlink()
    return old


# --- Failures and notices ----------------------------------------------------------

# Without a successful backup for this long, admins see a notice. One missed night
# (e.g. the server was switched off) is no reason for an alarm.
MAX_AGE = timedelta(hours=48)

# The notice links to the docs in the source repository (SOURCE_URL)
HELP_PATH = "/blob/main/docs/administration.md#when-backups-fail"


def uses_sqlite() -> bool:
    return settings.DATABASES["default"]["ENGINE"].endswith("sqlite3")


def status_path() -> Path:
    """The status file of failed backups. In DATA_DIR, not in the database (which may be
    the problem) and not in BACKUP_DIR (often a host folder whose permissions are)."""
    return settings.DATA_DIR / "backup-status.json"


def describe(error: Exception) -> str:
    """One line for logs, the notice and the e-mail."""
    return str(error) or type(error).__name__


def record_failure(path: Path, error: str) -> bool:
    """Remember a failed backup. Returns True for the first failure after a success.

    `since` stays at the first failure, `error` is the latest one.
    """
    previous = read_failure(path)
    now = timezone.now()
    status = {
        "since": (previous.since if previous else now).isoformat(),
        "error": error,
    }
    path.write_text(json.dumps(status), encoding="utf-8")
    return previous is None


def clear_failure(path: Path) -> None:
    path.unlink(missing_ok=True)


@dataclass(frozen=True)
class Problem:
    """What admins are told. `error` is set if the last backup failed; without it, the
    last successful backup (`since`, None: there is none) is too old."""

    since: datetime | None
    error: str = ""


def read_failure(path: Path) -> Problem | None:
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    try:
        status = json.loads(text)
        return Problem(since=datetime.fromisoformat(status["since"]), error=status["error"])
    except ValueError, KeyError, TypeError:
        # Damaged file: still a failure
        return Problem(since=None, error="?")


def newest_backup(backup_dir: Path) -> datetime | None:
    """Time of the newest backup in `backup_dir` (from its name), None if there is none."""
    try:
        names = sorted(p.name for p in backup_dir.iterdir() if BACKUP_NAME.match(p.name))
    except OSError:
        return None
    if not names:
        return None
    stamp = datetime.strptime(names[-1], "couchowl-%Y%m%d-%H%M%S.sqlite3")
    # The names use the default time zone (create_backup runs outside of requests)
    return timezone.make_aware(stamp, timezone.get_default_timezone())


def installed_at() -> datetime | None:
    """When the database was created: the first migration that was applied."""
    return (
        MigrationRecorder.Migration.objects.order_by("applied")
        .values_list("applied", flat=True)
        .first()
    )


def backup_problem() -> Problem | None:
    """Why admins should look at the backups, or None if all is well.

    Only for SQLite: other databases have their own backup tools.
    """
    if not uses_sqlite():
        return None
    failure = read_failure(status_path())
    if failure:
        return failure
    oldest_allowed = timezone.now() - MAX_AGE
    newest = newest_backup(settings.BACKUP_DIR)
    if newest is None:
        # A new installation has had no night yet
        installed = installed_at()
        return Problem(since=None) if installed and installed < oldest_allowed else None
    return Problem(since=newest) if newest < oldest_allowed else None


def notify_admins(error: str) -> None:
    """E-mail every active admin with an address that backups fail (if e-mail is set up).

    Never raises: the backup failure itself must still be reported.
    """
    if not settings.EMAIL_ENABLED:
        return
    try:
        admins = get_user_model().objects.filter(is_active=True, is_staff=True).exclude(email="")
        context = {"error": error, "site_url": settings.SITE_URL}
        for admin in admins:
            with translation.override(admin.effective_ui_language):
                subject = render_to_string("core/email/backup_failed_subject.txt", context)
                body = render_to_string("core/email/backup_failed_body.txt", context)
            send_mail(subject.strip(), body, None, [admin.email])
    except Exception:
        logger.exception("Could not e-mail the admins about the failed backup")
