"""Check a release tag before anything is published, and print the release notes.

    uv run python scripts/release_check.py v1.2.3 > release-notes.md
    uv run python scripts/release_check.py v1.2.3 --ci-passed <commit> > release-notes.md

Fails (exit code 1) unless
- the tag looks like v1.2.3 or v1.2.3-rc.1 (Semantic Versioning with a "v" prefix),
- the version in pyproject.toml is exactly the tag without "v",
- CHANGELOG.md has a section "## [1.2.3] - YYYY-MM-DD" with some content,
- with --ci-passed: the CI workflow (ci.yml) ran for that commit on a push to main and
  every job succeeded; a cancelled macOS job is allowed (its runners sometimes queue for
  hours). Reads GITHUB_REPOSITORY and GITHUB_TOKEN from the environment.

The release notes are that CHANGELOG section plus the image name.
Used by .github/workflows/release.yml.
"""

import argparse
import json
import os
import re
import sys
import tomllib
import urllib.request
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
IMAGE = "ghcr.io/okoetter/couchowl"
TAG = re.compile(r"^v(?P<version>\d+\.\d+\.\d+(?:-(?P<pre>[0-9A-Za-z.-]+))?)$")
GITHUB_API = "https://api.github.com"


class ReleaseError(Exception):
    pass


def changelog_section(changelog: str, version: str) -> str:
    """The body of the section for `version` (without its heading), stripped."""
    heading = re.compile(rf"^## \[{re.escape(version)}\] - \d{{4}}-\d{{2}}-\d{{2}}$", re.M)
    match = heading.search(changelog)
    if not match:
        raise ReleaseError(f'CHANGELOG.md has no section "## [{version}] - YYYY-MM-DD".')
    rest = changelog[match.end() :]
    # The section ends at the next version heading or the link references at the bottom
    end = re.search(r"^(## |\[[^\]]+\]: )", rest, re.M)
    body = rest[: end.start() if end else len(rest)].strip()
    if not body:
        raise ReleaseError(f"The CHANGELOG.md section for {version} is empty.")
    return body


def release_notes(tag: str, project_version: str, changelog: str) -> str:
    match = TAG.match(tag)
    if not match:
        raise ReleaseError(f"Tag {tag!r} doesn't look like v1.2.3 or v1.2.3-rc.1.")
    version = match["version"]
    if project_version != version:
        raise ReleaseError(
            f"Tag {tag} doesn't match the version in pyproject.toml ({project_version})."
        )
    body = changelog_section(changelog, version)
    return f"{body}\n\n**Docker image:** `{IMAGE}:{version}` (linux/amd64, linux/arm64)\n"


def github_get(path: str) -> dict:
    """GET a GitHub REST API path for the repository in GITHUB_REPOSITORY."""
    # The URL is always https://api.github.com/..., never a file: or other scheme
    request = urllib.request.Request(  # noqa: S310
        f"{GITHUB_API}/repos/{os.environ['GITHUB_REPOSITORY']}/{path}",
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310
        return json.load(response)


def check_ci_passed(commit: str, get: Callable[[str], dict] = github_get) -> None:
    """Raise ReleaseError unless the latest CI run on main for `commit` succeeded."""
    short = commit[:7]
    runs = get(f"actions/workflows/ci.yml/runs?head_sha={commit}&event=push&branch=main")
    if not runs["workflow_runs"]:
        raise ReleaseError(
            f"CI hasn't run on main for {short}. Push main first, wait until CI is green, "
            "then push the tag."
        )
    run = runs["workflow_runs"][0]  # newest first
    if run["status"] != "completed":
        raise ReleaseError(
            f"CI for {short} is still running ({run['html_url']}). Once it is green, "
            "re-run this workflow."
        )
    # The jobs of the latest attempt, so re-running a failed job on main counts
    jobs = get(f"actions/runs/{run['id']}/jobs?per_page=100")["jobs"]
    failed = [
        f"{job['name']} ({job['conclusion']})"
        for job in jobs
        if job["conclusion"] != "success"
        and not (job["conclusion"] == "cancelled" and "macos" in job["name"].lower())
    ]
    if failed or not jobs:
        raise ReleaseError(
            f"CI for {short} didn't pass ({run['html_url']}): {', '.join(failed) or 'no jobs'}."
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("tag")
    parser.add_argument("--ci-passed", metavar="COMMIT", help="also check CI on main")
    args = parser.parse_args()
    with (ROOT / "pyproject.toml").open("rb") as f:
        project_version = tomllib.load(f)["project"]["version"]
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    try:
        notes = release_notes(args.tag, project_version, changelog)
        if args.ci_passed:
            check_ci_passed(args.ci_passed)
        print(notes, end="")
    except ReleaseError as error:
        print(f"Release check failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
