"""`manage.py backup`: consistent copy of the SQLite database to BACKUP_DIR.

Runs nightly in the container (docker/crontab). The host backs up BACKUP_DIR.
Restoring: see docs/administration.md. Rules: see core.backups.
"""

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from core import backups


class Command(BaseCommand):
    help = (
        "Write a consistent copy of the SQLite database to BACKUP_DIR "
        "and keep the newest BACKUP_KEEP copies."
    )

    def handle(self, *args, **options):
        if not backups.uses_sqlite():
            # No failure admins are told about: other databases have their own tools
            raise CommandError(backups.OTHER_DATABASE)

        status = backups.status_path()
        try:
            database = backups.database_path(settings.DATABASES["default"])
            backup, removed = backups.create_backup(
                database, settings.BACKUP_DIR, settings.BACKUP_KEEP
            )
        except Exception as error:
            # Any error, e.g. no write permission for BACKUP_DIR: admins must hear of it
            message = backups.describe(error)
            self.remember_failure(status, message)
            raise CommandError(f"Backup failed: {message}") from error
        backups.clear_failure(status)

        size_mb = backup.stat().st_size / 1_000_000
        self.stdout.write(
            self.style.SUCCESS(f"Backup: {backup} ({size_mb:.1f} MB), {len(removed)} old removed.")
        )

    def remember_failure(self, status, message):
        """Status file for the notice; e-mail only for the first failure in a row."""
        try:
            first = backups.record_failure(status, message)
        except OSError as error:
            self.stderr.write(f"Could not write {status}: {error}")
            first = True
        if first:
            backups.notify_admins(message)
