# Roadmap

The reasons behind finished work are in [design.md](design.md).

## Milestones to 1.0

- [x] **0 – Project skeleton:** Django, i18n, base layout with navigation, PWA, Docker, tests, pre-commit
- [x] **1 – Accounts:** invitations, login/logout, profile, password reset, admin docs, brute-force protection
- [x] **2 – TMDB:** API client with caching and language fallback, live search, poster proxy
- [x] **3 – Lists and movies:** private lists (movies and shows mixed), grid/compact view, movie "watched" with date
- [x] **4 – Shows and episodes:** season/episode tracking with dates, "Follow" button, system list "Followed shows" (toggle in profile); shows in lists: progress, "next episode watched" button with undo, watched filter
- [x] **5 – Dashboard:** currently watching with next episode, announcements (next 3 months, configurable via `ANNOUNCEMENT_MONTHS`)
- [x] **6 – Sync and "Upcoming":** daily/manual TMDB sync, streaming providers, upcoming page
- [x] Show page: "Mark earlier episodes too?" after marking an episode or season with gaps
  before it
- [x] TMDB ratings on detail pages, in lists and in search
- [x] **7a – Operations:** security settings behind a reverse proxy (with, without or several
  proxies; IPv4 and IPv6), real client IP for brute-force protection and rate limits, nightly
  consistent database copy (`manage.py backup`, rotation) for the host's backup to pick up
- [x] **Name:** "watchit" was a placeholder; the project is now called **Couch Owl**
  (technical name `couchowl`). The owl app icon follows in 7b
- [x] **7b – Open source:** owl app icon, "About" page (version, license, source code link, TMDB logo and
  notice, JustWatch credit; the footer shrinks to a link), `IMPRINT_URL`/`PRIVACY_URL`,
  AGPL-3.0 license, README, `docs/deployment.md`
- [x] **7c, part 1 – Reset my data** in the profile (danger zone, confirmed with the
  password): deletes all of the user's lists, watched marks and followed shows; account,
  settings and TMDB data stay
- [x] **7c, part 2 – Batch import:** page `/import/`: paste one title per line (optionally
  with year), check the matches (choose among candidates, search again, skip, watched per
  line), import in chunks with a progress bar; result with the lines that weren't
  imported to copy
- [x] **7d – CI and release:** switch the deployment guide to the published image, GitHub Actions (tests on Ubuntu/macOS/Windows, E2E, Docker smoke
  test), multi-arch images on GHCR with version tags, `1.0.0-rc.1`; `1.0.0` after a successful
  real-world deployment
  - [x] `1.0.0-rc.1` published
  - [x] Docs: installing as an app needs HTTPS (reverse proxy); over plain http browsers
    only offer a shortcut
  - [x] Import and search: compare titles without punctuation ("Der Hobbit - Eine
    unerwartete Reise" = "Der Hobbit: Eine unerwartete Reise")
  - [x] Detail page on narrow phones: long titles wrap instead of widening the page
  - [x] Navigation: current page on a tinted background, others gray; bottom bar centered
  - [x] `1.0.0-rc.2` with the changes above
  - [x] Image tag `next` for every release including release candidates
  - [x] Logins last until 90 days without a visit
  - [x] Lists: one round check per row (shows too), progress and next episode in the text
    or on the poster, bell for followed shows; removing in edit mode with "Undo"
  - [x] Detail pages: a line between the streaming provider groups
  - [x] Back button: pages from the browser's cache update themselves after changes
  - [x] `1.0.0-rc.3` with the changes above
  - [x] `1.0.0`: `1.0.0-rc.3` unchanged, after a successful real-world deployment

## Backlog (after 1.0)

- [ ] Batch import: "Undo import"
- [ ] **Overview of all followed shows** for unfollowing by hand, e.g. with the TMDB status
  (running / ended / cancelled); details and how it differs from the system list
  "Followed shows" still to be decided
- [ ] **Watch history page:** everything I have watched, independent of lists and follows
  (watched movies and episodes stay stored when a title leaves a list or a show is
  unfollowed, but today they are only visible per title)
  - newest first, grouped by month; episodes of the same show and day collapsed
    ("Dark · S2 E1–E4"); entries with an unknown date in their own group at the end
  - filter movies / shows; links to the detail pages
- [ ] Data export (JSON) and self-service account deletion (can reuse the reset from 7c)
- [ ] Search: toggle "relevance / newest first"
- [x] Lists: sort (date added, title, release, TMDB rating), saved per list
- [x] Lists: manual order by drag and drop (sort order "Manual", arranged in edit mode)
- [x] Dashboard: arrange "Continue watching" by hand (marking puts a show first)
- [x] New seasons: "Season 3 complete" / "4/10 available" for a season not started yet
  (dashboard, lists, show page with the finale date)
- [x] Failed backups: notice for admins in the app and the admin, one e-mail per failure
  streak, job output in the container log
- [ ] Failed TMDB sync (`sync_tmdb`) as a notice for admins too (it usually recovers by
  itself after a TMDB outage, so only after several failed nights)
- [ ] Backup state in `/healthz/` for external monitoring (e.g. Uptime Kuma), without
  marking the container unhealthy
- [ ] "Already on list X" in search; note per list entry
- [ ] Lists: multi-select with bulk actions (select all/none, mark as watched, remove)
  (more important once lists grow through the batch import)
- [ ] Reorder lists by drag and drop (sorted alphabetically for now)
- [ ] Accessibility review (labels, keyboard, contrast, screen readers with HTMX updates)
- [ ] Content Security Policy (needs the CSP build of Alpine.js; the standard build needs
  `unsafe-eval`)
- [ ] **Movie announcements on the dashboard:** unwatched movies on any of my lists whose
  release falls within the announcement window (no separate "Follow" for movies: being on
  a list already means "I want to see this")
  - release dates per region from TMDB `release_dates` (user's `region`), stored in the DB;
    the dashboard still never asks TMDB (done: `Title.release_dates`, shown on detail pages
    without offers)
  - show the theatrical and, if known, the digital release ("Cinema 12 Feb · digital 28 Mar");
    fall back to the theatrical date (TMDB often adds digital dates late or never)
  - a movie already in cinemas stays announced until its digital release has passed
  - background sync keeps release dates of unreleased movies on lists up to date (dates
    shift often)
  - section subtitle covers both, e.g. "New seasons and movie releases in the next 3 months";
    show release dates on the movie detail page too
- [ ] Notifications (e-mail/push) for new seasons
- [ ] PWA "Share Target": share a title from another app (browser, TMDB app) to Couch Owl
  and add it to a list
- [ ] Offline page via a service worker instead of the browser's error page when the
  server is unreachable
- [ ] Per-user announcement window in the profile (1/3/6/12 months; empty = `ANNOUNCEMENT_MONTHS`)
- [ ] Public JSON API (e.g. django-ninja)
- [ ] More UI languages
- [ ] Automatic updates also for `uv.lock` and the Docker base images (Dependabot or
  Renovate), and a vulnerability scan of the published image (e.g. Trivy) in CI
- [ ] Clean up the poster cache (posters no longer used by any stored title)
- [ ] Optionally include TMDB's `adult` and `softcore` titles (both hidden by default,
  see design.md "Recommendations"). If ever: per user in the profile rather than an
  environment variable (one instance serves a family, children included); the same for
  search, recommendations, similar titles and import (search cache key per setting);
  store the flags and filter when showing (recommendations are stored without them and
  reloaded only every 30 days); check that `append_to_response` passes
  `include_adult`/`include_softcore` on to the recommendations
- [x] **Own ratings** for movies and shows (reverses "own ratings dropped" in design.md;
  mainly needed as input for recommendations): "not for me", "okay", "I like it", "I love
  it" on the detail page, optional question after watching
- [x] **Recommendations** ("because you liked A and D"): "Discover" on the search page
  (recommendations and titles to rate), a daily pick on the dashboard, "Similar titles"
  and the reason on detail pages; from TMDB's recommendations per title, computed locally
- [ ] Recommendations: tune the weights with real ratings, e.g. "I love it" 2 or 3 (see
  design.md "Recommendations"; the first tests had only 5 ratings)
