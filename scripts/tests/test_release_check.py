import pytest

from scripts.release_check import (
    ROOT,
    ReleaseError,
    changelog_section,
    check_ci_passed,
    release_notes,
)

CHANGELOG = """\
# Changelog

## [Unreleased]

### Added
- Something new

## [1.0.0-rc.1] - 2026-11-20

### Added
- Batch import

## [0.1.0] - 2026-11-06

### Added
- First version

[Unreleased]: https://github.com/okoetter/couchowl/compare/v1.0.0-rc.1...HEAD
"""


def test_notes_are_the_changelog_section_plus_image():
    notes = release_notes("v1.0.0-rc.1", "1.0.0-rc.1", CHANGELOG)
    assert notes.startswith("### Added\n- Batch import\n\n")
    assert "First version" not in notes
    assert "`ghcr.io/okoetter/couchowl:1.0.0-rc.1`" in notes


def test_last_section_stops_at_link_references():
    assert changelog_section(CHANGELOG, "0.1.0") == "### Added\n- First version"


@pytest.mark.parametrize("tag", ["1.0.0", "v1.0", "v1.0.0rc1", "release-1.0.0", "v1.0.0-"])
def test_rejects_malformed_tags(tag):
    with pytest.raises(ReleaseError, match="doesn't look like"):
        release_notes(tag, "1.0.0", CHANGELOG)


def test_rejects_version_mismatch():
    with pytest.raises(ReleaseError, match=r"pyproject\.toml \(0\.1\.0\)"):
        release_notes("v1.0.0-rc.1", "0.1.0", CHANGELOG)


def test_rejects_missing_section():
    with pytest.raises(ReleaseError, match=r"no section"):
        release_notes("v1.0.0", "1.0.0", CHANGELOG)


def test_rejects_empty_section():
    changelog = "## [1.0.0] - 2026-12-01\n\n## [0.1.0] - 2026-11-06\n- x\n"
    with pytest.raises(ReleaseError, match="empty"):
        release_notes("v1.0.0", "1.0.0", changelog)


def test_current_changelog_has_a_section_for_the_current_version():
    """Catches a version bump in pyproject.toml without a CHANGELOG section."""
    import tomllib

    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    version = tomllib.loads(pyproject)["project"]["version"]
    changelog_section((ROOT / "CHANGELOG.md").read_text(encoding="utf-8"), version)


# CI on main for the tagged commit

COMMIT = "8a5d91b0123456789abcdef0123456789abcdef0"
RUN_URL = "https://github.com/okoetter/couchowl/actions/runs/7"


def fake_github(*, runs=None, status="completed", jobs=()):
    """A stand-in for github_get: one CI run (unless runs=[]) with the given jobs."""
    if runs is None:
        runs = [{"id": 7, "status": status, "html_url": RUN_URL}]
    requests = []

    def get(path):
        requests.append(path)
        if path.startswith("actions/workflows/ci.yml/runs?"):
            return {"workflow_runs": runs}
        assert path.startswith("actions/runs/7/jobs?")
        return {"jobs": [{"name": name, "conclusion": result} for name, result in jobs]}

    get.requests = requests
    return get


GREEN = [
    ("Lint", "success"),
    ("Tests (ubuntu-latest)", "success"),
    ("Tests (macos-latest)", "success"),
    ("Tests (windows-latest)", "success"),
    ("Browser tests", "success"),
    ("Docker smoke test / amd64", "success"),
]


def test_ci_passed():
    get = fake_github(jobs=GREEN)
    check_ci_passed(COMMIT, get)
    assert get.requests[0] == (
        f"actions/workflows/ci.yml/runs?head_sha={COMMIT}&event=push&branch=main"
    )


def test_cancelled_macos_is_allowed():
    jobs = [*GREEN[:2], ("Tests (macos-latest)", "cancelled"), *GREEN[3:]]
    check_ci_passed(COMMIT, fake_github(jobs=jobs))


@pytest.mark.parametrize(
    "job",
    [
        ("Tests (macos-latest)", "failure"),
        ("Tests (windows-latest)", "cancelled"),
        ("Browser tests", "failure"),
        ("Docker smoke test / amd64", "skipped"),
    ],
)
def test_other_failed_jobs_stop_the_release(job):
    jobs = [j for j in GREEN if j[0] != job[0]] + [job]
    with pytest.raises(ReleaseError, match=rf"didn't pass \({RUN_URL}\): .*{job[1]}"):
        check_ci_passed(COMMIT, fake_github(jobs=jobs))


def test_no_ci_run_on_main():
    with pytest.raises(ReleaseError, match="hasn't run on main for 8a5d91b"):
        check_ci_passed(COMMIT, fake_github(runs=[]))


def test_ci_still_running():
    with pytest.raises(ReleaseError, match="still running.*re-run this workflow"):
        check_ci_passed(COMMIT, fake_github(status="in_progress"))


def test_run_without_jobs_doesnt_count():
    with pytest.raises(ReleaseError, match="no jobs"):
        check_ci_passed(COMMIT, fake_github(jobs=[]))
