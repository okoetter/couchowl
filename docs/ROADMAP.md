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
- [ ] **Recommendations** ("you liked A and D, so maybe X"), needs own ratings
  - no external service: TMDB's `/recommendations` per title (collaborative filtering
    from TMDB's users), aggregated over the titles I liked; titles appearing for several
    of them rank higher
  - filter out what I have watched, have on a list or rated down
  - show the reason ("Because you liked A and D")
  - recommendations per title are stored by the sync like the providers; the page itself
    never asks TMDB. Open: how to show titles that are not stored yet (stubs or the basic
    data the endpoint returns)
  - decided (December 2026, mockups discussed):
    - no 6th navigation tab: search and recommendations share the "Search" tab. Search
      field on top, below it the heading "Discover" with the toggles "For you | Rate (n)"
      and "All | Movies | Shows"; typing replaces the discover part with the search
      results, an empty field brings it back. No autofocus on phones (the keyboard would
      hide the recommendations), still on desktop. Rejected: a combined tab with
      "Upcoming" (different questions: when do my shows continue vs. what might I like;
      no fitting name), a 6th tab (labels cut off on 360 px phones), a search field on
      the dashboard (the tab bar is closer to the thumb, iOS doesn't open the keyboard
      after a page change, and "Continue watching" stays at the top)
    - "Rate (n)": watched titles without a rating, with the thumbs in each row; reached
      via the toggle at the top (not at the end of a long list)
    - a 4th rating "Okay" (value 0, weight 0) for titles the user deliberately leaves
      neutral: they leave "Rate", the question after watching isn't asked again, and the
      detail page shows the choice. Order 👎 · Okay · 👍 · 👍👍. Icon: the thumbs-up turned
      by 90°, thumb pointing right, arm from below (draw the fist a bit slimmer for this
      position). Rejected: a hidden "skip" state (invisible on the detail page). Rewrite
      "Own ratings" in design.md (stars were rejected for their unclear middle; "Okay" is
      a word with its own icon, not a number to interpret)
    - data: `append_to_response=recommendations` on the details request, so every load
      of a title brings its recommendations without an extra request (checked: 20
      titles, same media type only, localized names, `adult` flag)
    - titles not stored yet are shown like search results, from the basic data of the
      response (name, poster, year, rating); a click opens the detail page, which loads
      the title. Rejected: stub `Title` rows (half-filled data everywhere, hundreds per
      user, would need cleaning up)
    - where: the "Search" tab (see above); a dashboard section at the bottom with 6
      posters, a daily pick from the best ~18 (stable during the day), and "All
      recommendations", no actions there; "Similar titles" on detail pages: 6 posters from
      TMDB's list for that title, watched ones with ✓, "not for me" hidden, works without
      any rating (shows: below the seasons)
    - up to 40 in the tab. Score = rating weight / (1 + rank/5), summed over the sources,
      then a 15 % penalty per further pick from the same main source, ties by TMDB rating.
      With 5 real ratings there was no overlap at all, and a plain sum with "love = 2" put
      nine Batman movies first. Weights ("love" 2 or 3) are tuned later with real data
    - computed on every page view from the database (rating takes effect at once).
      Filtered out: watched movies, followed or started shows, rated titles (also
      "Okay": the user knows them), TMDB's `adult` titles (pornographic films, not age
      ratings; like the search, `include_adult=false`) and `softcore` titles (erotic
      films, which TMDB also hides by default); both are left out when storing
    - titles on one of my lists stay, marked "On your list “Watchlist”", not moved down:
      not every list is a decision ("Maybe some day"), and a watchlist title that fits my
      taste is a useful reminder
    - actions on each recommendation in the tab: a click opens the detail page; "+" is
      the list menu of the search; the four thumbs rate the title (loads it from TMDB
      first if it isn't stored), the row disappears with a toast and "Undo". 👎 means
      "not interested", "Okay" "known, no opinion", 👍/👍👍 make the title a new source.
      Exception to "no thumbs in lists": rating is the main point of this page. No
      separate "hide" button (👎 does it) and no "watched" button (for shows that would
      mean marking every episode)
    - refresh: with every load of a title; the daily sync also loads positively rated
      titles (movies too) whose recommendations are missing or older than 30 days
    - empty state: without ratings the tab opens on "Rate (n)", the dashboard shows a short
      hint with a link. Watched titles don't count as a signal: the reason "Because you
      liked X" must be true, and watched doesn't mean liked
    - data model: JSON field `Title.recommendations` like `watch_providers` (per entry ID,
      type, year, votes; name and poster per language) plus a timestamp. No own table:
      it is always read as "the recommendations of my positively rated titles" and
      aggregated in Python. Nothing is stored per user, so "Reset my data" needs no
      change (ratings go, so do the recommendations; TMDB data stays)
