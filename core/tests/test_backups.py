import json
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from django.core import mail
from django.core.management import CommandError, call_command
from django.db.migrations.recorder import MigrationRecorder
from django.urls import reverse
from django.utils import timezone, translation
from django.utils.formats import date_format

from accounts.models import User
from core import backups


@pytest.fixture(autouse=True)
def _own_data_dir(settings, tmp_path):
    """Every test has its own status file and backup directory."""
    settings.DATA_DIR = tmp_path / "data"
    settings.DATA_DIR.mkdir()
    settings.BACKUP_DIR = tmp_path / "backups"


@pytest.fixture
def database(tmp_path) -> Path:
    path = tmp_path / "db.sqlite3"
    with sqlite3.connect(path) as connection:
        connection.execute("CREATE TABLE lists (name TEXT)")
        connection.execute("INSERT INTO lists VALUES ('Watchlist')")
    connection.close()
    return path


@pytest.fixture
def backup_dir(tmp_path) -> Path:
    return tmp_path / "backups"


def at(monkeypatch, *args):
    """Let the backup believe it is the given (local) time."""
    moment = timezone.make_aware(datetime(*args))
    monkeypatch.setattr(timezone, "localtime", lambda: moment)


def test_backup_is_a_complete_copy(database, backup_dir, monkeypatch):
    at(monkeypatch, 2026, 11, 13, 3, 0, 0)

    backup, removed = backups.create_backup(database, backup_dir, keep=3)

    assert backup == backup_dir / "couchowl-20261113-030000.sqlite3"
    assert removed == []
    with sqlite3.connect(backup) as connection:
        assert connection.execute("SELECT name FROM lists").fetchall() == [("Watchlist",)]
    connection.close()
    # no temporary files left behind
    assert [p.name for p in backup_dir.iterdir()] == [backup.name]


def test_only_the_newest_backups_are_kept(database, backup_dir, monkeypatch):
    created = []
    for day in (10, 11, 12, 13):
        at(monkeypatch, 2026, 11, day, 3, 0, 0)
        backup, removed = backups.create_backup(database, backup_dir, keep=3)
        created.append(backup)

    assert removed == [created[0]]
    assert sorted(backup_dir.iterdir()) == created[1:]


def test_other_files_in_the_backup_dir_are_left_alone(database, backup_dir, monkeypatch):
    backup_dir.mkdir()
    own_copy = backup_dir / "couchowl-before-update.sqlite3"
    own_copy.write_bytes(b"mine")
    at(monkeypatch, 2026, 11, 13, 3, 0, 0)

    backups.create_backup(database, backup_dir, keep=1)
    at(monkeypatch, 2026, 11, 14, 3, 0, 0)
    backups.create_backup(database, backup_dir, keep=1)

    assert own_copy.read_bytes() == b"mine"
    assert len(list(backup_dir.iterdir())) == 2


def test_keep_must_be_positive(database, backup_dir):
    with pytest.raises(backups.BackupError, match="BACKUP_KEEP"):
        backups.create_backup(database, backup_dir, keep=0)


def test_missing_database_is_not_created(tmp_path, backup_dir):
    with pytest.raises(backups.BackupError, match="not found"):
        backups.database_path({"ENGINE": "django.db.backends.sqlite3", "NAME": tmp_path / "x"})

    assert not (tmp_path / "x").exists()


def test_postgresql_points_to_pg_dump():
    with pytest.raises(backups.BackupError, match="pg_dump"):
        backups.database_path({"ENGINE": "django.db.backends.postgresql", "NAME": "couchowl"})


def test_command(database, backup_dir, monkeypatch, settings, capsys):
    settings.BACKUP_DIR = backup_dir
    settings.BACKUP_KEEP = 3
    monkeypatch.setattr(backups, "database_path", lambda config: database)

    call_command("backup")

    assert len(list(backup_dir.glob("couchowl-*.sqlite3"))) == 1
    assert "Backup:" in capsys.readouterr().out


def test_command_reports_errors(monkeypatch):
    def fail(config):
        raise backups.BackupError("For PostgreSQL use pg_dump")

    monkeypatch.setattr(backups, "database_path", fail)

    with pytest.raises(CommandError, match="pg_dump"):
        call_command("backup")


# --- Failures, notice and e-mail ----------------------------------------------------


def failing(monkeypatch, error):
    def fail(config):
        raise error

    monkeypatch.setattr(backups, "database_path", fail)


def run_backup():
    with pytest.raises(CommandError) as info:
        call_command("backup")
    return str(info.value)


def status():
    return json.loads(backups.status_path().read_text())


@pytest.fixture
def admins(db):
    """Two admins who get e-mails, and users who don't."""
    return [
        User.objects.create_user("admin", "admin@example.com", is_staff=True, ui_language="de"),
        User.objects.create_user("root", "root@example.com", is_staff=True, ui_language="en"),
        User.objects.create_user("noaddress", "", is_staff=True),
        User.objects.create_user("gone", "gone@example.com", is_staff=True, is_active=False),
        User.objects.create_user("anna", "anna@example.com"),
    ]


def test_any_error_is_remembered_and_reported(monkeypatch, admins):
    """E.g. no write permission for BACKUP_DIR: no BackupError, but a failure all the same."""
    failing(monkeypatch, PermissionError(13, "Permission denied", "/data/backups"))

    message = run_backup()

    assert message == "Backup failed: [Errno 13] Permission denied: '/data/backups'"
    assert status()["error"] == "[Errno 13] Permission denied: '/data/backups'"


def test_admins_get_one_email_per_failure_in_a_row(monkeypatch, admins, settings):
    settings.SITE_URL = "https://couchowl.example.com"
    failing(monkeypatch, backups.BackupError("disk full"))
    run_backup()
    first = status()["since"]

    failing(monkeypatch, backups.BackupError("still full"))
    run_backup()

    assert sorted(m.to[0] for m in mail.outbox) == ["admin@example.com", "root@example.com"]
    german = next(m for m in mail.outbox if m.to == ["admin@example.com"])
    assert german.subject == "Couch Owl: Das Backup ist fehlgeschlagen"
    assert "(https://couchowl.example.com)" in german.body
    assert "disk full" in german.body
    english = next(m for m in mail.outbox if m.to == ["root@example.com"])
    assert english.subject == "Couch Owl: the backup failed"
    # The notice keeps the first failure and shows the latest error
    assert status() == {"since": first, "error": "still full"}


def test_a_successful_backup_ends_the_failure(monkeypatch, database, admins):
    failing(monkeypatch, backups.BackupError("disk full"))
    run_backup()
    monkeypatch.setattr(backups, "database_path", lambda config: database)

    call_command("backup")

    assert not backups.status_path().exists()
    failing(monkeypatch, backups.BackupError("disk full again"))
    run_backup()
    assert len(mail.outbox) == 4  # two admins, twice


def test_no_email_without_email_setup(monkeypatch, admins, settings):
    settings.EMAIL_ENABLED = False
    failing(monkeypatch, backups.BackupError("disk full"))

    run_backup()

    assert mail.outbox == []
    assert status()["error"] == "disk full"


def test_failing_email_does_not_hide_the_backup_error(monkeypatch, admins, caplog):
    def broken(*args, **kwargs):
        raise ConnectionRefusedError("no mail server")

    monkeypatch.setattr(backups, "send_mail", broken)
    failing(monkeypatch, backups.BackupError("disk full"))

    assert run_backup() == "Backup failed: disk full"
    assert "Could not e-mail the admins" in caplog.text


def test_postgresql_is_no_failure(monkeypatch, admins):
    monkeypatch.setattr(backups, "uses_sqlite", lambda: False)

    assert "pg_dump" in run_backup()
    assert not backups.status_path().exists()
    assert mail.outbox == []


def make_backup(settings, age):
    """An (empty) backup file made `age` ago."""
    stamp = timezone.localtime(timezone.now() - age, timezone.get_default_timezone())
    settings.BACKUP_DIR.mkdir(exist_ok=True)
    (settings.BACKUP_DIR / stamp.strftime("couchowl-%Y%m%d-%H%M%S.sqlite3")).touch()
    return stamp.replace(microsecond=0)


def installed(age):
    MigrationRecorder.Migration.objects.update(applied=timezone.now() - age)


@pytest.mark.django_db
def test_no_problem_with_a_recent_backup(settings):
    installed(timedelta(days=100))
    make_backup(settings, timedelta(days=5))
    make_backup(settings, timedelta(hours=47))

    assert backups.backup_problem() is None


@pytest.mark.django_db
def test_problem_if_the_newest_backup_is_too_old(settings):
    newest = make_backup(settings, timedelta(hours=49))

    assert backups.backup_problem() == backups.Problem(since=newest)


@pytest.mark.django_db
def test_a_new_installation_has_no_backup_yet(settings):
    installed(timedelta(hours=47))

    assert backups.backup_problem() is None

    installed(timedelta(hours=49))
    assert backups.backup_problem() == backups.Problem(since=None)


@pytest.mark.django_db
def test_problem_after_a_failure_even_with_a_recent_backup(settings):
    make_backup(settings, timedelta(hours=1))
    backups.record_failure(backups.status_path(), "disk full")

    problem = backups.backup_problem()

    assert problem.error == "disk full"
    assert timezone.now() - problem.since < timedelta(minutes=1)


@pytest.mark.django_db
def test_a_damaged_status_file_is_still_a_failure():
    backups.status_path().write_text("{")

    assert backups.backup_problem() == backups.Problem(since=None, error="?")


@pytest.mark.django_db
def test_no_problem_with_postgresql(monkeypatch):
    monkeypatch.setattr(backups, "uses_sqlite", lambda: False)
    backups.record_failure(backups.status_path(), "disk full")

    assert backups.backup_problem() is None


def test_admins_see_the_notice_in_the_app_and_the_admin(admin_client):
    backups.record_failure(backups.status_path(), "disk full")

    for url in (reverse("core:dashboard"), reverse("admin:index")):
        content = admin_client.get(url).content.decode()

        assert "Backups schlagen seit" in content
        assert "<code>disk full</code>" in content
        assert "docs/administration.md#when-backups-fail" in content


def test_admins_see_when_backups_are_missing(admin_client, settings):
    newest = make_backup(settings, timedelta(days=3))

    content = admin_client.get(reverse("core:dashboard")).content.decode()

    with translation.override("de"):
        assert f"Kein Backup seit {date_format(newest, 'DATETIME_FORMAT')}." in content


def test_other_users_never_see_the_notice(auth_client):
    backups.record_failure(backups.status_path(), "disk full")

    content = auth_client.get(reverse("core:dashboard")).content.decode()

    assert "disk full" not in content
