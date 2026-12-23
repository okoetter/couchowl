# Changelog

All notable changes to this project are documented in this file.
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [1.4.0-rc.1] - 2026-12-23

### Added
- Rate movies and shows on their detail page: "Not for me", "Okay", "I like it" or
  "I love it" (click again to remove). After you mark a movie or the last aired episode
  of a show as watched, Couch Owl asks how you liked it; you can switch that off in your
  profile. "Reset my data" deletes ratings too
- Recommendations from the titles you like. The search page shows "Discover" while the
  search field is empty: "For you" lists up to 40 movies and shows with the reason
  ("Because you liked …"), to rate or add to a list right there; "Rate" lists what you
  have watched but not rated yet. Titles you have watched or rated and shows you follow
  aren't recommended. The recommendations come from TMDB's data and are computed by Couch
  Owl itself; your ratings aren't sent anywhere
- Dashboard: six recommendations at the bottom, others every day
- Detail pages: "Similar titles", and for titles you don't know yet which of the titles
  you like speak for them ("You might like this because you liked …")
- Detail pages show the country of origin after the year ("USA"). Titles stored before
  this version get it the next time their data is reloaded
- `/favicon.ico` for programs that can't show the SVG icon, and the owl as tab icon in the
  admin

### Changed
- The daily TMDB sync also reloads movies and shows someone likes when their
  recommendations are missing or older than 30 days. Titles stored before this version
  get their recommendations with the next sync (shows someone follows or watches, and
  liked titles) or when someone opens their page
- Search page: on phones the search field no longer gets the focus by itself, since the
  keyboard would cover "Discover"

## [1.3.0] - 2026-12-23

For the full list of changes see the release candidate below
(https://github.com/okoetter/couchowl/releases/tag/v1.3.0-rc.1).

## [1.3.0-rc.1] - 2026-12-17

### Added
- New seasons of shows you watch say whether you can watch them in one go: "Season 3
  complete" or "4/10 available" on the dashboard, in lists and on the show page (there
  with the date of the finale). It disappears once you start the season. Complete means
  TMDB marks the last episode as the finale, a later season exists or the show has
  ended; the daily sync adds the finale markers to shows already stored

## [1.2.0] - 2026-12-17

For the full list of changes see the release candidates below
(https://github.com/okoetter/couchowl/releases/tag/v1.2.0-rc.1).

### Security
- Brute-force protection and rate limits count IPv6 clients per /64 network. Every IPv6
  connection can use any address of its /64, so an attacker could switch to a new address
  after each locked-out attempt and guess passwords without end
- Changing the password allows 5 wrong current passwords per hour, so someone with a
  stolen session can't find out the password by trying
- Couch Owl no longer starts with the example `SECRET_KEY=change-me` (or Django's
  development key) when `DEBUG` is off: set a long random value

## [1.2.0-rc.3] - 2026-12-16

### Added
- Failed backups no longer go unnoticed: admins see a notice in Couch Owl and in the
  admin until a backup succeeds again (also when the newest backup is older than two
  days), and get one e-mail if e-mail is set up

### Fixed
- The container log now shows the output of the nightly jobs (backup, TMDB sync), e.g.
  why a backup failed; before, it only said "exit status 1"

## [1.2.0-rc.2] - 2026-12-15

### Changed
- Dashboard: a show with a new episode no longer moves to the top of "Continue
  watching", since it also moved shows that aren't being watched any more. Only marking
  an episode puts a show first

### Security
- Django 6.1.4 (fixes, among others, an SQL injection in `range` and `in` lookups with
  percent signs)

## [1.2.0-rc.1] - 2026-12-14

### Added
- Lists can be sorted: recently or first added, title A–Z, release (newest or oldest
  first) or TMDB rating. The choice is saved per list
- Lists can be arranged by hand: with the sort order "Manual", edit mode moves titles by
  dragging (on touch screens: touch and hold) or with "To the top" / "To the bottom".
  The first switch to "Manual" starts from the order shown before; new titles go to the
  end
- Dashboard: "Continue watching" can be arranged by hand ("Arrange"). Marking an episode
  puts a show first, and a show with a new episode comes back to the top

### Fixed
- Detail pages: after the enlarged poster was closed, the loading bar kept running at the
  top of the window (#2)

## [1.1.0] - 2026-12-04

For the full list of changes see the release candidates below
(https://github.com/okoetter/couchowl/releases/tag/v1.1.0-rc.1).

### Added
- Following a link shows that the next page is loading: the tapped or clicked entry stays
  highlighted, and after a moment a thin bar runs along the top of the window. The
  installed app has no browser loading indicator, and on phones nothing showed that a tap
  arrived

## [1.1.0-rc.2] - 2026-11-27

### Fixed
- Dashboard on phones: a long name of the next episode widened "Continue watching" and
  the whole page. The episode line now wraps to two lines at most (on one line, phones
  only had room for a few words of the name)

## [1.1.0-rc.1] - 2026-11-22

### Added
- Detail pages link to the title's page on TMDB ("View movie on TMDB" or "View show on
  TMDB", in the language for movie/show information)
- Detail pages: clicking the poster shows it large (click anywhere or Esc to close)
- Detail pages without streaming offers in the user's region say why: a show that hasn't
  started names its start date and network ("Starts on … on Prime Video"), a running show
  its original broadcaster, a movie its theatrical and digital release in the region
- Show pages: a partly watched season shows a light green check
- Lists: the bell follows and unfollows a show right in the list (filled = following);
  in the grid an unfollowed show's bell appears on hover, on phones it is always shown.
  In "Followed shows" an unfollowed show stays until the page is reloaded
- Detail pages show the age rating for the user's region after the year ("FSK 16" in
  Germany, "PG-13" or "TV-MA" in the US), with the country as tooltip; titles get it on
  their next reload from TMDB

### Changed
- The batch import is linked from the search page ("Many titles at once? Import a list"
  below the empty field) instead of the headers of the lists overview and of a list, since
  an import doesn't always go into a list
- Lists: the system list "Followed shows" is set apart on a tinted box with a bell and
  the line "Automatic: all shows you follow"; its page explains that it fills itself, where
  to unfollow and links to the profile setting that hides it
- Detail pages: JustWatch is credited in the line "Data from TMDB and JustWatch as of …";
  the separate "Source: JustWatch" line and its link to all offers on TMDB are gone
- Detail pages: the "Refresh now" button is now a small ↻ after the date ("Refresh data
  now"); it turns while loading
- Links are no longer underlined on hover: rows (lists, search, compact list,
  announcements, episodes, "Continue watching" cards) get a light tint in the accent
  color, posters a colored frame, text links turn bold
- Dashboard: a click anywhere on a "Continue watching" card opens the show (not only on
  the poster or name); detail pages: a click anywhere in an episode row opens its
  description (not only on the name)
- Updated gunicorn to 27 (stricter HTTP parsing: requests with a `Transfer-Encoding` other
  than `chunked` are rejected with 400; browsers don't send those)

## [1.0.0] - 2026-11-20

First stable release. For the full list of features see the release candidates below
(https://github.com/okoetter/couchowl/releases/tag/v1.0.0-rc.1).

## [1.0.0-rc.3] - 2026-11-18

### Added
- Image tag `next`: every release including release candidates; set
  `COUCHOWL_VERSION=next` to test each release candidate without changing the version

### Changed
- Compact list: shows get the same round check button as movies; the text below the title
  names the next episode and, once started, shows the progress bar like the dashboard
  ("12/25"), leaving more room for the text. Followed shows have a bell after the name;
  the Follow button on the show page shows the same bell
- Poster grid: shows get the same round check as movies instead of the "12/25" pill;
  "▶ S2 E3" below the title names the next episode, a thin bar at the bottom of the poster
  shows the progress, and followed shows have a bell in the top left corner
- Lists: titles are removed in edit mode ("Edit" / "Done", both views), where trash
  buttons replace the watched buttons. The "×" next to every entry of the compact list is
  gone, so each entry has a single button; the poster grid can now remove titles too.
  Removing shows "“Heat” removed" with "Undo", which puts the title back at its place
- Detail pages: a thin line separates subscription, free, rent and buy offers, and each
  label sits next to the first row of logos, so many wrapped logos stay clearly grouped
- Logins last until 90 days without a visit (`SESSION_DAYS`) instead of 14 days after
  logging in, so people using Couch Owl regularly, e.g. as an app on their phone, stay
  logged in

### Fixed
- Compact list on narrow phones or with large text: the line below the title ("Show ·
  2017 · ★ 8.4 · Next: S2 E3") ran under the progress button of shows; it wraps now.
  The links above the list ("Import", "Rename", "Delete") wrap instead of widening the page
- The back button showed the previous page as it was: after following a show, the list
  still lacked the bell. Pages coming back from the browser's cache now update themselves
  when something changed in the meantime

## [1.0.0-rc.2] - 2026-11-17

### Changed
- Search and batch import ignore punctuation when comparing titles: "Der Hobbit - Eine
  unerwartete Reise" is recognized as "Der Hobbit: Eine unerwartete Reise", "Spiderman"
  as "Spider-Man", so far fewer imported lines need a choice
- Navigation: the current page stands out with a tinted background (on phones behind
  its icon); the other entries are gray
- Deployment guide and README: installing Couch Owl as an app on phones needs HTTPS;
  over plain http browsers only offer a home screen shortcut

### Fixed
- Phones: the bottom navigation bar is centered; it was shifted to the left, so
  "Dashboard" could run into a rounded screen corner. With large text it no longer
  sticks out on the right
- Detail pages on narrow phones: long titles with long words ("The Terminal List - Die
  Abschussliste") and the rating with its number of votes wrap instead of making the page
  wider than the screen

## [1.0.0-rc.1] - 2026-11-16

### Added
- Prebuilt Docker images for amd64 and arm64 at `ghcr.io/okoetter/couchowl`;
  `COUCHOWL_VERSION` in `.env` picks the version (`latest`, `1`, `1.2`, `1.2.3`)
- Continuous integration: tests on Linux, macOS and Windows, browser tests and a Docker
  smoke test for every change; releases are built and published automatically
- Invite-only accounts: admins create one-time invitation links in the Django admin
  (optionally sent by e-mail)
- Login and logout; every page requires login
- Profile page: e-mail, region, color scheme; interface language and language for
  movie/show information under "Advanced"
- Region is detected from the browser on first login; both languages follow the region
  unless chosen explicitly. English is the default interface language
- Change password; "forgot password" by e-mail (only when e-mail is configured, rate-limited)
- Admin action to create password reset links (works without e-mail)
- Brute-force protection with django-axes
- `docs/administration.md`
- Live search for movies and TV shows (TMDB), with results in the user's language;
  exact title matches come first (newest first)
- TMDB client with caching in the database, language fallback (e.g. de-AT → de-DE →
  English) and rate limiting
- Poster proxy: posters are downloaded once and served by Couch Owl, so browsers never
  contact TMDB
- TMDB attribution in the footer
- Private lists: create, rename and delete as many as you like; each holds movies and
  shows mixed. A "Watchlist" is created on the first add if you have no list yet
- "Add to list" menu on detail pages and as a "+" button in search results, including
  creating a new list right from the menu
- List view as poster grid or compact list (remembered per user)
- Watched button for movies right on the list page; filters "all / unwatched / watched"
  and "all / movies / TV shows"
- Detail pages for movies and shows (poster, description, status)
- Mark movies as watched with a date (default today; changeable or "unknown");
  search results and lists show watched movies
- Seasons and episodes on show pages, loaded from TMDB with language fallback for
  episode texts (e.g. de-AT → de → English); other seasons load when opened
- Mark single episodes or whole seasons as watched, with a date (changeable or
  "unknown"); progress and next episode on the show page; specials don't count
- "Follow" button for shows and the system list "Followed shows" (can be hidden in
  the profile)
- Shows in lists: progress button ("12/26") that marks the next episode, with "Undo";
  completely watched shows count as watched in filters and search
- Dates are formatted for the user's region (e.g. 01/12/2017 in the UK, 12/01/2017 in
  the US)
- Dashboard: "Continue watching" lists the followed shows you are watching with their
  next episode and progress; a check button marks that episode as watched (with "Undo").
  Marking the first episode of a show follows it; unfollow to remove it from the dashboard
- Dashboard: announcements of new seasons of followed shows within the next
  `ANNOUNCEMENT_MONTHS` months (default 3), with date and network (e.g. Netflix)
- Show page: the "Next" link scrolls to the episode below the sticky navigation and
  briefly highlights it
- Daily TMDB sync (`manage.py sync_tmdb`, run by the container's cron at 03:30 UTC) for all
  shows someone follows or watches: new seasons and episodes, air dates, streaming providers
- Streaming providers ("Available in Germany": subscription, free, rent, buy) on movie and
  show pages, for the user's region (data from JustWatch via TMDB); announcements also name
  the streaming services
- "Upcoming" page: all known season starts of followed shows plus the next episode of
  running seasons, grouped by month; "Refresh all" reloads the followed shows
- "Refresh now" button on detail pages
- Dashboard: caught-up shows stay in "Continue watching" while their season is running,
  showing when the next episode airs ("in 3 days") instead of the check button
- Show page: marking an episode or season with unwatched episodes before it asks whether
  to mark those too (only the same season, or all), with the date "unknown" and "Undo"
- TMDB ratings ("★ 8.4") on detail pages (with the number of votes), in lists and in
  search; overviews only show ratings with at least 10 votes
- `SITE_URL` setting: one address for allowed host, trusted origin, secure cookies, HSTS
  and the links in e-mails
- Reverse proxy support: `TRUSTED_PROXY_COUNT` makes brute-force protection and rate limits
  use the real client address (IPv4 and IPv6) from `X-Forwarded-For`; forged entries are
  ignored
- Nightly consistent database copy (`manage.py backup`, 03:00 UTC) to `BACKUP_DIR`, keeping
  `BACKUP_KEEP` copies (default 3) for the host's backup
- `docs/deployment.md`: running behind a reverse proxy, IPv6, HSTS; restoring a backup in
  `docs/administration.md`
- App icon: an owl on a couch
- About page (also without login): version, license, source code link, TMDB logo and
  notice, JustWatch credit
- `IMPRINT_URL` and `PRIVACY_URL`: optional links to the operator's legal notice and
  privacy policy, in the footer and on the About page
- `SOURCE_URL`: source code link on the About page (for modified versions, see license)
- "Reset my data" in the profile: deletes all of your lists, watched movies and episodes
  and followed shows after asking for your password
- Batch import (`/import/`): paste a list of movies and TV shows, one per line (optionally
  with the year), check the matches, then add them to a list, mark them as watched (date
  unknown; shows completely) and/or follow the shows, each switchable per title
- Mark a whole show as not watched, after confirming: "Mark all as not watched" on the show
  page, or the check mark of a completely watched show in a list
- License: GNU Affero General Public License v3.0 or later (`LICENSE`)
- `docs/deployment.md`: complete installation guide (TMDB token, settings, updates, logs,
  notes for a privacy policy)

### Changed
- The footer only shows the version and links (About, legal notice, privacy); the TMDB and
  JustWatch credits moved to the About page
- `ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS` are optional extras now (`SITE_URL` covers them)
- gunicorn no longer trusts `X-Forwarded-Proto` from any sender; only Django does, and only
  with `TRUSTED_PROXY_COUNT` set
- `docker-compose.yml` uses the published image instead of building from the source code;
  installing needs only `docker-compose.yml` and `.env` (no `git clone`). To build from
  source, add `-f docker-compose.build.yml`

### Removed
- `DEFAULT_TMDB_LANGUAGE` setting (derived from the region now)

## [0.1.0] - 2026-11-06

### Added
- Project skeleton: Django 6.1 on Python 3.15, managed with uv
- Custom user model with interface language, TMDB language, region and color scheme
- Internationalization with German as the first language; per-user interface language
- Base layout with Pico CSS, htmx and Alpine.js (served locally, no CDN)
- Responsive navigation: top bar on desktop, bottom tab bar on phones
- Installable PWA (web app manifest, icons)
- Health check endpoint `/healthz/`
- Docker image (Debian slim, multi-stage, non-root) with gunicorn and supercronic in one container
- Test suite (pytest-django) and pre-commit hooks (ruff, migration check, tests)
