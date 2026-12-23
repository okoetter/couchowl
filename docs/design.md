# Design decisions

Why Couch Owl works the way it does. This document describes the current state, ordered by
topic; each section gives the rules and the reasons behind them, and alternatives that were
considered and rejected. When a decision changes, the section is updated in the same
change. For what's planned next see [ROADMAP.md](ROADMAP.md); for setup and operation see
[deployment.md](deployment.md) and [administration.md](administration.md).

## Goals

- A self-hosted watchlist for movies and TV shows for a household or a small group of
  friends: invite-only, reachable from the internet, installable on phones.
- Small: one Docker container, SQLite, comfortable on a NAS with 2 GB of RAM.
- Private: browsers never contact third parties. All data from TMDB goes through the
  server.
- Plain, server-rendered pages that also work without JavaScript where reasonable.

## Product

### Accounts

- **Invite-only.** Admins create one-time invitation links in the Django admin. After
  saving, the link is shown right away for copying; with e-mail configured and an address
  entered, it is also sent automatically (and can be resent via an admin action).
  Validity: `INVITATION_EXPIRY_DAYS` (default 7). Invitation e-mails use the inviting
  admin's language.
- **Every page requires login** (Django's `LoginRequiredMiddleware`). Public are only
  login, registration by invitation, password reset, the About page, the health check,
  the PWA manifest and `/favicon.ico`.
- **E-mail is optional.** The address in the profile is optional but unique if set
  (otherwise a reset mail could go to several accounts). Without `EMAIL_URL`, "Forgot
  password" is replaced by "ask your administrator"; admins create reset links via an
  admin action and pass them on any way they like. Reset links are valid for
  `PASSWORD_RESET_TIMEOUT_HOURS` (default 24). The reset form never reveals whether an
  address exists.
- **E-mail configuration lives in environment variables**, not in the admin: secrets stay
  out of the database, it works before the first login, and it's the Docker convention.
  `EMAIL_URL` is converted to Django 6.1's `MAILERS` setting (`config/mail.py`).
- **Logins last until `SESSION_DAYS` (default 90) without a visit.** Django moves a
  session's expiry only when its data changes, so its default (14 days, not renewed) logged
  daily users out every two weeks, annoying in the phone app. `SessionRenewalMiddleware`
  (`accounts/middleware.py`) changes the session at most once a day, which saves it with a
  new expiry and cookie. `SESSION_SAVE_EVERY_REQUEST` would do the same with a database
  write per request. 90 days because a watchlist is low-risk; logging out ends a session,
  changing the password ends all other sessions of that user (Django), deactivating a user
  ends all of theirs. Rejected: a "Stay logged in" checkbox (in the app one always wants
  that; on shared devices, log out) and a per-user setting (effort for an edge case).
- **Brute-force protection** with django-axes: the combination of user name **and** client
  address is locked after 5 failures for 60 minutes. Locking by address alone would lock
  everyone out behind a reverse proxy without a correct client address. IPv6 clients
  count per /64 network: each connection may use any of its 2^64 addresses, so single
  addresses would let an attacker switch after every lockout. Rejected: an extra lock per
  user name alone (anyone could lock out any user by trying wrong passwords).
- **Rate limits** (Django's cache, a file cache in `DATA_DIR/cache` so all gunicorn
  processes share it): "Forgot password" 5 per hour and address, live search 60 per
  minute and user, the ↻ on detail pages 10 per minute and user, "Refresh all" once per
  5 minutes and user, password attempts for "Reset my data" 5 per hour and user, wrong
  current passwords when changing the password 5 per hour and user (correct ones don't
  count, so a rejected new password costs nothing). Both password limits keep someone
  with a stolen session from finding out the password.
- **"Reset my data"** (`/accounts/profile/reset/`, `catalog/reset.py`): deletes all of the
  user's lists, watched movies and episodes, follows, show statuses, ratings and a batch
  import, to
  start over, e.g. after a failed import. Account, password, profile settings and TMDB
  data (shared by all users) stay. Show statuses go too, so the first mark afterwards
  follows a show again.
  The link sits at the bottom of the profile in a separate danger zone (rarely needed, a
  misclick would be fatal). The page first shows what will be lost ("4 lists, 312 watched
  movies, …"), says clearly that this can't be undone (the nightly database copy holds all
  users, so one user can't be restored from it) and asks for the password, so a misclick
  or an unattended logged-in device isn't enough. The password attempts are rate-limited
  because a stolen session could otherwise be used to guess the password.

### Lists

- Any number of private lists per user, each holding movies **and** shows mixed. Names are
  unique per user regardless of case; lists are sorted alphabetically (drag-and-drop
  ordering is in the backlog).
- **The first list creates itself:** without any list, the "Add to list" menu offers
  "Watchlist", created on the first click. It's an ordinary list afterwards. The Lists page
  never creates it, otherwise a deleted watchlist would come right back.
- Adding works from detail pages and with a "+" on every search result. The menu shows
  all lists as checkboxes plus a "New list" field; an existing name (any case) reuses that
  list. In search, the menu is loaded on every opening, so it's always current.
- **View:** poster grid or compact list, one choice per user for all lists
  (`User.list_layout`). **Filters** "All / Unwatched / Watched" and "All / Movies / Shows"
  live in the URL (bookmarkable, back button works) and aren't saved; every list starts
  at "All". Actions keep the filter, so a title marked under "Unwatched" disappears.
- **Sort order** of the entries, chosen in a dropdown in the toolbar ("⇅ Title A–Z"):
  recently added (default, the order before sorting existed), first added, title A–Z,
  release newest first / oldest first, TMDB rating. Saved **per list** (`UserList.sort`),
  because it belongs to the list's purpose (a watchlist by date added, a movie series by
  release); "Followed shows" has no row of its own, so its choice is saved on the user
  (`User.followed_list_sort`) and says "followed" instead of "added". The menu entries
  are submit buttons (works without JavaScript); htmx morphs the content, so posters
  don't flicker. Lists are loaded completely anyway, so `catalog/sorting.py` sorts in
  Python after filtering, by what the user sees:
  - title: the shown name (translation, else original title); case and accents ignored
    ("Ärger" next to "Arger"), numbers by value ("Saw 9" before "Saw 10"); articles count
    ("Der Herr der Ringe" under D: stripping them needs article lists per language and
    makes the order harder to follow)
  - release: shows by their first air date (the year shown in the list); announced
    titles are "newest"
  - rating: below `MIN_VOTES` counts as unrated, like the lists don't show it
  - entries without a value (no date, no rating) come last in both directions; ties and
    those entries are ordered by name
  Directions are fixed per entry instead of a separate up/down switch (only the dates
  need both). Rejected: the sort order in the URL like the filters (every visit would
  start at the default, but a list's order is part of the list); "recently watched"
  (in lists mostly unwatched titles without a date; for shows the same order as
  "Continue watching" on the dashboard; a history belongs to the planned watch history
  page).
- **Watched button in lists:** one round button per entry, on the poster (grid) or at
  the end of the row (compact). For movies it toggles watched with today's date (an existing date is kept).
  For shows it is the same round check and marks the next episode, followed by a toast
  "S2 E5 watched · Undo". The text names that episode and, once started, a bar shows the
  progress: compact "Next: S1 E3" and the dashboard's progress bar ("12/25"); grid
  "▶ S1 E3" below the title (never broken; screen readers say "Next:") and a thin bar
  along the bottom of the poster. Earlier shows had a wider pill ("12/25", on hover
  "S1 E3"): on narrow phones it left little room for the text (compact) and covered the
  poster (grid), and two different buttons (check and pill) were confusing.
  A completely watched show shows a check mark like a watched movie; clicking it marks
  the whole show as not watched after asking (a misclick would delete all dates).
  Earlier this check couldn't be clicked, so undoing a show marked by mistake (e.g. by an
  import) took one click and one question per season on the show page.
  Unwatched buttons in the grid (movies and shows) only appear on hover, focus or touch
  devices, to keep the grid calm; the bar and "▶ S1 E3" show a show's progress anyway.
- **Bell in lists: follow and unfollow** (shows only), with the icon of the Follow button
  on the show page. Filled = following, empty = not following (shape, not only color).
  Grid: round button in the top left corner of the poster, like the check on the right;
  with a mouse an unfollowed show's bell only appears on hover (like the empty check),
  touch devices always show it. Compact: a round button left of the check. Hidden in
  edit mode. The answer is just the bell; the first watched episode follows a show, so
  the check's answer updates the bell too (`hx-swap-oob`). Also in "Followed shows":
  an unfollowed show stays on the page until it is loaded again (empty bell), so a
  misclick takes one more click instead of a trip to the show page; no question, as
  unfollowing keeps all watched data.
  Earlier the bell only marked followed shows (after the name, compact) and following
  and unfollowing needed the show page; unfollowing (dropped or ended shows) is the
  common manual step, because watching the first episode already follows.
  Rejected: only unfollowing in lists (no empty bells on phones, but asymmetric).
- **Removing titles: edit mode.** "Edit" next to the layout toggle swaps every watched
  button for a red trash button (same place, both views) and shows a hint that watched
  data stays; "Done" ends it. Filters and the layout toggle keep the mode. It is only a
  class on `#list-content` (Alpine), whose content htmx replaces; no request, no URL
  parameter. Earlier each compact row had a "×" next to the check: two buttons per row
  took room from the text and it wasn't clear which one did what; the grid had no way to
  remove at all. Without JavaScript nothing can be removed from a list (like the toasts).
  Not in "Followed shows" (unfollow with the bell).
  A tap removes right away; the toast "“Heat” removed · Undo" brings the entry back with
  its old date, so at its old place (the form carries title and date as hidden fields).
  Rejected: collecting removals and saving them with "Done": leaving the page without
  "Done" would lose them, and filters reload the content from the server, so the marks
  would have to be kept and reapplied in JavaScript.
- **Manual order** (sort order "Manual", not in "Followed shows", which stores no entries;
  the dashboard uses the same controls, see "Continue watching order"):
  - **Arranged in edit mode only**, in both views: outside it the list stays calm and
    nothing moves by accident. A drag handle covers the whole entry (no links while
    arranging) with a grip on the poster (grid: top left, where the bell is otherwise;
    compact: on the thumbnail). On touch screens dragging starts after touching and
    holding, so swiping still scrolls. Without the sort order "Manual" edit mode says how
    to get there instead of offering handles.
  - **"To the top" / "To the bottom"** buttons per entry: long lists (imports) would need
    long drags, and the drag library can't be used with the keyboard. Grid: at the bottom
    of the poster; compact: before the trash button.
  - **Dragging** uses Alpine's sort plugin (`vendor/alpine-sort.min.js`, SortableJS, the
    same pointer handling for mouse and touch). After a drop `couchowlListMoved` sends
    which visible entry is now above the moved one (none: the top), and the server puts
    it right after that entry, so with a filter the hidden entries keep their order. The
    answer is the list content, morphed (a no-op when the browser already shows the
    order). Rejected: the browser's own drag and drop (hardly works on phones), a
    self-written version (touch, long press and auto-scroll are a lot of code).
  - **Stored as `ListItem.position`** (0 = top), renumbered on every move with one
    `bulk_update`, fine for lists of a few hundred entries (fractional positions would
    only pay off for huge lists). Removing leaves a gap, so "Undo" puts the entry back at
    its old position (the toast's form carries it).
  - **The first switch to "Manual" starts from the order shown** before (e.g. a movie
    series by release), so little has to be moved; later switches keep the arranged
    order. Positions are empty until then, which is what marks "never arranged".
  - **New entries go to the end**: an arranged top (a ranking, "watch next") stays as it
    is, and a batch import keeps the order of its lines (at the top they would end up
    reversed); like playlists. "To the top" is one tap. Rejected: new entries at the top
    (they would push themselves above the user's number one).
- **System list "Followed shows"** (`/lists/followed/`): computed, not stored; appears as
  soon as the user follows a show; same view as other lists without rename, delete,
  remove and type filter; most recently followed first; can be hidden in the profile
  (`User.show_followed_list`, default on).
  It is set apart so nobody looks for "Delete": on the lists page it sits on a box tinted
  in the accent color (no separator line) with the bell after the name and the line
  "Automatic: all shows you follow"; the box reaches into the page margin as far as the
  hover tint of the other lists, so names stay aligned with them. Its page has the bell after the heading and a note instead
  of the rename/delete links ("Contains every show you follow. Unfollow with the bell
  · hide in your profile"). Rejected: a pill "automatic" (too short to be clear; longer
  texts wrap on phones), a bell before the name (the name no longer lines up), a gray box
  (looks disabled), headings "Automatic" / "Own lists" (heavy for a single entry).
- Deleting a list asks for confirmation. **Watched data is independent of lists and
  follows:** removing a title from a list, deleting a list or unfollowing a show keeps what
  was watched and when.
- Rejected for now: multi-select with bulk actions (the watched button covers the common
  case; phones would need a selection mode). Reconsider when lists get large, e.g. after
  an import.

### Watched state and dates

- Movies, single episodes and whole seasons can be marked as watched. Only the **last**
  date is stored (marking again overwrites it, no viewing history); unmarking removes it.
  The date is a day (no time), never in the future, and can be "unknown" (`watched_at`
  empty, still watched). Marking stores today; clicking the date opens a form to change
  it (works without JavaScript via `<details>`). The date input is the browser's own;
  a JavaScript calendar was rejected (worse on phones, one more library).
- **Only aired episodes** (air date today or earlier) can be marked; upcoming ones show
  their date and a dashed circle.
- **Seasons:** marking a season marks all its aired episodes; already watched ones keep
  their date. A season shows the date of its last watched episode; once complete, its date
  can be changed for all its episodes. Unmarking a whole season asks first (a misclick
  would delete all dates). A partly watched season shows a light green check
  (`aria-pressed="mixed"`), so started seasons stand out without opening them; a click
  still marks the rest.
- **A whole show** can be marked as not watched: "Mark all as not watched" under the
  progress line of the show page (as soon as one episode is watched, so it also works
  after a new episode has aired) and the check mark of a completely watched show in
  lists. Both ask first. Specials go too; following, lists and the show's status stay
  (like unmarking a season), so marking episodes again later doesn't follow it again.
  The button is small: it's rarely needed and shouldn't compete with marking episodes.
- **A show counts as watched when all aired episodes are watched**, specials ("season 0")
  excluded. A new episode makes it unwatched again.
- **The next episode** is the first unwatched, aired episode, specials excluded. Lists and
  the dashboard use the same rule.
- **"Mark earlier episodes too?"** When marking an episode or season on the show page
  leaves unwatched aired episodes before it, a prompt asks: "S3 E5 watched. 12 earlier
  episodes are still unwatched." with [Only season 3 (4)] [All (12)] [No] ("Only season…"
  only if older seasons have gaps too). It marks first and asks afterwards (no modal
  before: people who skip episodes on purpose shouldn't be stopped every time). The prompt
  has no timeout; earlier episodes get the date "unknown". Lists and the dashboard never
  ask, they always mark the next episode.
- Episode descriptions are collapsed (spoilers). Dates are formatted for the user's region.

### Following, dashboard and "Upcoming"

- **"Follow" means "belongs on my dashboard"**, for both "Continue watching" and
  announcements. The button says "Follow" / "Following" (German "Folgen" / "Gefolgt", not
  "verfolgen", which sounds like chasing).
- **The first mark on a show follows it automatically**, but only the very first time
  (while `UserSeries.status` is still empty); after a deliberate unfollow, marking doesn't
  follow again. Rejected: a separate "Hide" button and "Unfollow" on dashboard cards.
- **Unfollowing never happens automatically**, only by the user. Ended or cancelled shows
  stay followed: nobody knows whether a new season comes after all.
- **The dashboard never asks TMDB**; it only shows what's in the database.
- **Continue watching:** followed shows with status "watching" that have at least one
  watched episode and a next episode (order: see "Continue watching order"). A check button marks
  the next episode (today) with "Undo"; only the card's text is replaced (the poster must
  not flicker). Caught-up shows whose current season is still airing stay as a "waiting"
  card with the next air date ("in 3 days") instead of the button, after the watchable
  ones. Without a known date, or when the next season hasn't started, the card disappears;
  a season start is an announcement. Show name and episode line ("S3 E4 · name") wrap to
  two lines at most, then "…": on one line a phone only showed about 15 characters of the
  episode name. Rejected: the name on a line of its own with the code next to the progress
  bar (the code is what you look for when you continue, and it read as part of "23/30").
- **New seasons: "complete" or "still airing":** for viewers who wait until a season is
  out completely instead of watching week by week. When the user watches a show but hasn't
  started the season of its next episode, a pill below the episode says "✓ Season 3
  complete" (green) or "◷ 4/10 available" (red); the show page adds the finale date
  ("· finale on 22/01/2027"). The pill is on the dashboard, in both list views and in the
  show page's progress line; on the show page every running season also gets the red
  pill in its info line (complete seasons get none there: almost all of them are). Once
  the user marks an episode of the season, the pill goes away (they have decided). Not
  for shows never started: every ended show in a list would say "Season 1 complete".
  A season is **complete** when all its episodes have aired and TMDB won't add more: the
  last episode is marked as the finale (TMDB's `episode_type`, stored as
  `Episode.is_finale`), a later season exists, or the show has ended or was canceled. It is
  **running** while some episodes have aired and others are still to come (later date or
  none yet). TMDB lists all announced episodes of a season with their dates, but for some
  shows it adds them bit by bit; then all known episodes have aired without a finale, and
  we show nothing rather than a wrong "complete". Checked against real data (December
  2026): TMDB marks the last episode of a season as the finale, also before it airs; the
  growing seasons of long-running shows have no finale yet. Rejected: hiding running
  seasons from "Continue watching" until they are complete (a setting per show; maybe
  later), and a neutral color for "available" (the red reads as "not yet", which is the
  point).
- **Continue watching order:** always by hand, no sort setting; three rules decide it
  (`catalog.dashboard._order`):
  - **Marking an episode puts the show first**, wherever it is marked (dashboard, list,
    detail page, a whole season). The dashboard card itself stays where it is until the
    page is loaded again, so a second tap doesn't hit another card. "Undo" puts the show
    back at its old place (the toast's form carries the show that was above it). The
    batch import doesn't move anything (it would shuffle the order by its lines).
  - **The user arranges the shows** with "Arrange" / "Done" next to the heading (only
    with two or more movable shows), like the edit mode of lists: drag handle with grip
    on the poster, "To the top" / "To the bottom" instead of the check button, a hint
    while arranging. The dashboard is the most used page, so the handles are not always
    there; and since marking keeps the order fresh, arranging is rare.
  Waiting shows (next episode not out yet) keep their place at the end, soonest first,
  and can't be moved (dimmed while arranging): their date is the useful order. When the
  next episode is out, the show is back at its old place. Stored as
  `UserSeries.position`; every change renumbers the shown order. Shows never placed
  (from before this, or imported) come last, most recently watched first; for existing
  data that is the old order.
  Rejected: a sort setting like lists (one dashboard, and "most recently watched" was
  already what marking does); keeping "most recently watched" by watched date (a date
  entered for an old episode would move the show); a new episode bringing a show back
  to the top (in 1.2.0-rc.1: a next episode that aired after the show got its place, or
  after the last watched one): the date can't tell a show the user is waiting for from
  one they stopped watching, so shows nobody watched any more came to the top; the top
  is for the shows the user is watching, which marking takes care of.
- **Announcements:** seasons (no specials) of followed shows starting between today and
  `ANNOUNCEMENT_MONTHS` months ahead (default 3; months because that's how people think
  about it), earliest first. A season starts with its first episode; TMDB's season date
  only counts when no episode has a date (they sometimes differ by a day). Each row names
  the networks and the subscription/free streaming providers of the user's region
  (variants of an already named provider are dropped: "Netflix Standard with Ads" after
  "Netflix", but "ZDFneo" after "ZDF" stays).
- **Recommendations** at the bottom: six posters, a pick of the day (see
  "Recommendations").
- **"Upcoming" page:** all known season starts of followed shows without a time limit,
  plus the next episode of seasons currently airing, grouped by month. "Refresh all"
  reloads the user's followed shows (ended and cancelled ones excluded) in the request.

### Search, ratings and streaming providers

- **Search results aren't stored**; TMDB's response is cached for an hour per query and
  language. Titles enter the database only when needed (detail page, list, import, rating
  a recommendation). Results show title, type, year, poster, original title if different,
  rating and watched state, but no description (the search API has no language fallback;
  the list stays compact).
- **Ordering:** exact title matches first (translated or original title, comparing only
  letters and digits: case, accents, spaces and punctuation don't count, so
  "Der Hobbit - Eine unerwartete Reise" matches "Der Hobbit: Eine unerwartete Reise" and
  "Spiderman" matches "Spider-Man"; titles made of punctuation only, like "?", are compared
  as they are), newest first among them; then everything else in TMDB's order.
  TMDB ranks heavily by popularity ("Dark" was fourth when searching "dark"). Sorting
  everything by year was rejected: unknown new titles would push out the known ones.
  The live search waits 300 ms after the last keystroke.
- **The page:** the search field on top, below it "Discover" (see "Recommendations")
  while the field is empty or has a single letter; typing replaces it with the results,
  emptying the field brings it back in the same view (the toggles are kept as hidden
  fields of the search form). The field gets the focus only on devices with a mouse
  (`(pointer: fine)` in `couchowl.js`, instead of `autofocus`): on phones the keyboard
  would cover "Discover". Rejected: a 6th navigation tab for recommendations (labels cut
  off on 360 px phones); a combined tab with "Upcoming" (different questions: when do my
  shows continue, and what might I like; no fitting name); a search field on the
  dashboard (the tab bar is closer to the thumb, iOS doesn't open the keyboard after a
  page change, and "Continue watching" stays at the top).
- **TMDB ratings** ("★ 8.4") in search, lists and on detail pages (with the number of
  votes). Overviews need at least 10 votes (`MIN_VOTES`; "10.0 from 2 votes" says little).
- **Own ratings** (`catalog/ratings.py`, `Rating`): first dropped as not needed, added
  for v1.4 as the input for recommendations. Four choices plus "not rated":
  "Not for me" (-1), "Okay" (0), "I like it" (1), "I love it" (2), shown in this order.
  Not rated is neutral, so a title nobody rated doesn't count as disliked. The values are
  the weights the recommendations use directly ("Okay" weighs nothing).
  - **"Okay"** is for titles the user deliberately leaves neutral ("known, no opinion"):
    unlike "not rated", the question after watching isn't asked again, recommendations
    treat the title as known, and the detail page shows the choice. It is a word with its
    own icon, not a point on a scale to interpret. Rejected: a hidden "skip" state for the
    question (invisible on the detail page, so the user couldn't see or undo it).
  - Rejected: stars (finer than anyone rates consistently, and 3 of 5 is unclear: good
    or bad?), only up/down (no way to say "this one really", nor "seen, no opinion").
  - **One rating per title**, shows included (not per season: a show is liked or not;
    per season would be more to click for little gain). Rating doesn't require having
    watched it ("not my thing" from the trailer is useful too).
  - **On the detail page**, as four icon buttons in one framed group
    next to "Add to list"/"Follow", with the same frame and corner radius as those
    buttons and as high; the gray hover area is a rectangle with matching corners.
    Rejected: a pill with round hover circles (its round ends didn't match the hover
    circles nor the square-ish buttons next to it); no frame at all (the thumbs looked
    like decoration rather than controls). A click rates, a click on the pressed button
    removes the rating (no separate "remove" button). Chosen: only the hand, filled and
    outlined in one amber color (`--app-rating-color`, `#f59e0b`, the same in light and
    dark mode), no background. Rejected: the icon on a filled circle in
    the accent color (heavy, looked like a second primary button next to "Add to list");
    a yellow fill with an outline in a second shade or in the text color (looked blurry
    at 24 px, the double thumb got restless); a lighter yellow (`#fbbf24`, fades on
    white).
    Not in lists or on the dashboard: rating is rare compared to
    marking episodes, and the cards are full already. The exception is "Discover" on the
    search page, where rating is the point (small thumbs in each row, see
    "Recommendations").
  - **Icons are own SVG drawings** (`catalog/_rating.html#icon`): a thumb without visible
    fingers (a smooth fist with a slanted edge and a cuff), "not for me" is the same thumb
    mirrored. The cuffs ("arms") of these sit at the same height, like a hand turned
    at the wrist; the thumb points up or down out of the fist. "Okay" is the thumbs-up
    turned by 90°: the thumb points right (neither up nor down), the arm comes from
    below, the fist drawn a bit slimmer (turned, it looked bulky); the whole hand is
    centered in the box. "I love it" is two smaller hands side by side at that height,
    the front one cutting a gap into the back one (a copy in the background color,
    `.rating-knockout`; set on the group, since Pico redefines `--pico-background-color`
    in buttons). Rejected: the second hand offset diagonally (arms at different heights,
    looked restless next to the single thumbs).
    Rejected: emoji (look different everywhere), icon sets (Tabler/Lucide thumbs with
    fingers looked busy at 24 px and too generic), hearts or stars for "love" (a second
    symbol needs explaining; two thumbs say "more of the same").
  - **The question after watching** ("Watched. How did you like “X”?" with the four
    thumbs and "Not now", in the #toast region like "Mark earlier episodes too?", no
    timeout): after marking a movie as watched (detail page, list check), and after the
    last aired episode of a show (episode, season, "earlier episodes" answer, list check,
    dashboard). Shows are asked when they are complete for now (`shows.progress(...).complete`),
    so a running show is asked after the last aired episode and not again after the next
    season if it has been rated. Not asked when the title is rated already, for specials,
    for date changes, for the batch import (would ask about hundreds of titles), and
    without JavaScript. Where the message had "Undo" (lists, dashboard, "earlier
    episodes"), the question keeps it, so the toast stays one. The answer replaces the
    question with "Rating saved: …" (on the detail page the pill updates too).
    Can be switched off in the profile (`User.ask_for_rating`, default on).
- **Streaming providers** per region on detail pages ("Available in Germany":
  subscription, free incl. with ads, rent, buy). TMDB's terms require crediting
  JustWatch as the source: the About page does, and detail pages say "Data from TMDB and
  JustWatch as of …" in the small data line at the bottom. A separate "Source:
  JustWatch" line with a link to TMDB's offers page was dropped (two TMDB links next to
  each other, the offers page added little); detail pages link to the title's TMDB page
  instead ("View movie/show on TMDB" below the subtitle, next to the poster on phones;
  in the user's TMDB language). They come with the detail request
  (`append_to_response=watch/providers`), which returns all ~130 regions; only the
  regions of our users plus `DEFAULT_REGION` are stored, as a JSON field
  `Title.watch_providers` (always read with the title, never queried across titles, so
  no separate table). If the user's region is missing (e.g. after changing it), the
  detail page reloads the title.
  The groups (only those with providers) are split by a thin line, with the label at the
  first row of logos: with many providers (e.g. "Dunkirk") the wrapped logos otherwise
  looked like the next group. Rejected: the label as a heading above the logos (just as
  clear, but noticeably taller, since the label column hardly costs logos per row).
- **Without offers in the region** the detail page says why, depending on the state
  (`catalog.providers.availability`), instead of a bare "No streaming offers known": JustWatch
  usually lists a title only once it can be watched, so "no offers" was misleading for a
  show that starts next week on Prime Video.
  - Shows not started yet: "Starts on 25.11.2026 on Prime Video. Offers in Germany usually
    follow at the start." (the networks from TMDB); without a date "No start date known yet."
  - Shows that started and have no offers in the region add "Original broadcaster: HBO."
    (the networks are worldwide, e.g. an HBO show may run on another service here, so they
    are not shown as an offer). New seasons of running shows change nothing.
  - Movies: theatrical and digital release in the region ("In cinemas in Germany on …,
    digital from …"; TMDB release types 3, else 2, and 4), stored per region like the
    providers in `Title.release_dates` (`append_to_response=release_dates`, movies only).
    Without dates for the region but a future release elsewhere: "Comes out on … (date for
    Germany not known yet)". Titles get the dates on their next reload.
  Rejected: always showing the networks in the subtitle line (redundant once offers exist).
- **Age ratings** on detail pages, for the user's region only, in the subtitle after the
  year: a small framed label ("FSK 16", "PG-13", "TV-MA") with the country as tooltip (and
  for screen readers). Every country has its own system (FSK in Germany, MPA and TV
  Parental Guidelines in the US, BBFC in the UK, …) and the values can't be converted, so
  the user's region decides, like for streaming providers. Germany gets the "FSK" prefix
  (TMDB sends bare ages, "16", but everyone knows "FSK 16"); other regions show TMDB's value
  as is. Without a rating for the region nothing is shown. Rejected: falling back to the
  US rating (looks like a rating for the user's country, but means something else legally);
  the FSK logos (trademarks; text only). Movies have ratings per release (TMDB's
  `release_dates`, already loaded): the theatrical release counts, then limited
  theatrical, digital, physical, TV, premiere, since a cut DVD version may be rated lower.
  Shows have one rating per country (`append_to_response=content_ratings`). Stored per
  region in `Title.certifications` like the providers (only regions with a rating);
  titles get them on their next reload. Not shown in lists and search (for now).
- **Country of origin** on detail pages, in the subtitle after the year ("Show · 2023 · USA").
  From TMDB's `origin_country` (`Title.origin_countries`), at most two countries. Rejected:
  `production_countries`, which also lists countries that only co-financed a title or where
  it was filmed ("Germany, USA" for "Inglourious Basterds"). Names come from Babel in the
  interface language, except the short "USA" and "UK" and four former states that only TMDB
  has codes for (e.g. Czechoslovakia). Titles get it on their next reload. Not shown in
  lists and search: the line gets too long on phones.
- TMDB statuses are translated ("Ended" → "Beendet").

### Recommendations

"Because you liked A and D, so maybe X" (`catalog/recommendations.py`), on the search
page as "Discover" and as a small section on the dashboard; "Similar titles" on detail
pages use the same data. Computed on every page view from the database, never from TMDB,
so a rating takes effect at once. The data are TMDB's recommendations stored per title (see
"TMDB integration"); nothing is stored per user.

- **Sources:** the titles the user rated 👍 (weight 1) or 👍👍 (weight 2); the rating
  values are the weights (tuning them with real ratings is in the backlog). Watched
  titles without a rating are no signal: the reason "Because you liked X" must be true,
  and watched doesn't mean liked.
- **Score** of a recommended title: weight / (1 + rank / 5) per source, rank = its
  position in that source's list (the 6th gets half), summed over the sources. Then the
  titles are picked one by one, best first; a pick whose main source (the one that gave
  it the most points) was picked from before keeps 85 % of its score per earlier pick.
  Ties go to the better TMDB rating. At most 40. Why: with 5 real ratings there was no
  overlap at all between the sources, and a plain sum with "love = 2" put nine Batman
  movies first.
- **Left out:** watched movies, followed or started shows, every rated title ("Okay" and
  👎 too: the user knows them). `adult`/`softcore` titles are not even stored.
  **Titles on a list stay**, marked "On your list “Watchlist”", in their place: not every
  list is a decision ("Maybe some day"), and a watchlist title that fits is a useful
  reminder.
- **Reason:** "Because you liked “A” and “D”", the two strongest sources, then "and 2
  more"; names in the user's language from the stored translations.
- **Name and poster** of a recommendation come from the stored basic data, in the best
  stored language (`services.language_rank`, the same order as everywhere). Titles that
  aren't stored yet are shown like search results; a click opens the detail page, which
  loads them. Rejected: stub `Title` rows (see "TMDB integration").
- **"Discover"** below the search field: the toggles "For you | Rate (n)" and "All |
  Movies | TV shows" are links (bookmarkable, without JavaScript too), like the filters
  of a list. Without a liked title it opens on "Rate (n)" (nothing to recommend yet);
  "For you" then explains where recommendations come from.
  - **"Rate (n)":** watched movies and started shows without a rating, the most recently
    watched first (undated ones, e.g. imported, last), at most 50 at a time (an import
    can mark hundreds as watched; rating them brings the next ones). Reached by the
    toggle at the top, not at the end of a long list.
  - **Rows** like search results (poster, name, type, year, TMDB rating, the reason, the
    lists), with four small thumbs; "For you" also has the "+" of the search (list
    menu); "Rate" doesn't (watched titles rarely go on a list). Phones: the thumbs on a
    second line below the text (next to it the name would get too little room); wider
    screens: one line.
  - **Rating** removes the row with a toast "Rated “X”: I like it" and "Undo" (removes the
    rating and reloads "Discover", so the row is back in its place); the count of "Rate
    (n)" is updated. 👎 means "not interested", "Okay" "known, no opinion", 👍/👍👍 make
    the title a new source. A title that isn't stored is loaded from TMDB first (if TMDB
    is down, the row stays and the toast says so). No separate "hide" button (👎 does
    it) and no "watched" button (for shows that would mean marking every episode).
- **Dashboard:** the last section shows six posters (name, type, year, TMDB rating, the
  reason) and "All recommendations"; no actions there, a click opens the detail page.
  - **Reason in short:** "Because of “A”", only the strongest source, two lines at most.
    Without it the posters look arbitrary; the full sentence would take four or five lines
    below a poster on a phone. Rejected: the full sentence as a tooltip (phones have none).
  - **A pick of the day** from the best 18, best first: the same all day, others tomorrow,
    so the section doesn't always show the same top six. Each title draws a number (a hash
    of user, date and title) and the six smallest win. Rejected: a random sample seeded
    with user and date; one new rating changes the 18 and with them the whole sample,
    while the draw only replaces the titles concerned.
  - Without a liked title: a short hint with a link to "Rate". Liked titles but nothing to
    recommend (their recommendations aren't loaded yet, or everything is known already):
    no section. There is nothing to do about it on the dashboard, and "Discover" explains
    it.
- **"You might like this because you liked “A”, “B” and “C”."** above the description on
  detail pages, wherever the user comes from, if a liked title recommends this one (also
  beyond the 40 of "For you"). Not for titles the user knows (the rule of "Left out").
  Up to five names, the strongest first, then "and 2 more": the names help to decide and
  there is more room than in a row of "Discover" (two names); the limit only catches
  outliers like movie series with many liked parts. After rating or marking the title the
  sentence stays until the page is loaded again: removing it would move everything below,
  and every such action would have to update it.
- **"Similar titles"** on detail pages (shows: below the seasons): the first six of
  TMDB's recommendations for that title, in TMDB's order, without any rating needed. Not
  the filter of "For you": the question is "what is like this one?", so known titles stay,
  watched ones (shows: completely) with "✓ Watched"; only 👎 is left out. No section if
  TMDB has none. The "✓ Watched" is text below the poster like in the search: a round
  check on the poster would look like the button in lists.

### Batch import

- **Why:** without it, moving to Couch Owl means entering a whole watch history by hand.
  The source is a plain list of titles (notes, a spreadsheet), one per line, optionally
  with the year (`Dark (2017)`, `Dark 2017`); bullets (`-`, `*`, `•`, `1.`, `1)`) and
  empty lines are ignored, at most 500 lines.
  Rejected: importing exports of other apps (JustWatch, Trakt, TV Time, Letterboxd);
  their titles can be pasted like any other list.
- **Years:** `(2017)` in parentheses is always a year. A trailing number without
  parentheses is ambiguous ("Wonder Woman 1984", "Blade Runner 2049", "1917"): it is not
  a year when it's the whole line or lies in the future, and when "title without the
  number + year" finds no exact match, the whole line is searched again. The year must
  match exactly; one year off (festival vs. cinema release) makes the line ambiguous
  with the right candidate on top. Rejected: ±1 tolerance (silently matches remakes).
- **Tolerant titles:** pasted lists rarely use TMDB's exact punctuation, so the
  comparison ignores it (see search ordering); without that, many correct lines needed a
  choice. Titles differing only in punctuation ("Up", "Up!") make the line ambiguous.
  Rejected: typo tolerance (edit distance; "Dark" vs. "Bark"), "&" = "and"/"und"
  (depends on the language), ignoring articles ("The Batman" vs. "Batman") and roman
  numerals ("Rocky II" = "Rocky 2"): each would match different titles silently, while
  an ambiguous line costs one click.
- **Paste → preview → import**, all on page `/import/` (linked from the search page at
  the end of "Discover" ("Many titles at once? Import a list"), the empty states of lists (an
  empty list preselects itself), and the empty "Continue watching" as long as the user
  has no data at all; not hidden in the profile). The search page fits because an import
  is a search for many titles at once and doesn't always go into a list (watched or
  followed only). Rejected: links in the headers of the lists overview and of a list
  (suggest a list is required).
  The dashboard hint disappears once there is anything: "Continue watching" is also empty
  for people who only track movies or are between shows, and a permanent import hint on
  the start page would be noise. Every line shows its state,
  problem lines first: ambiguous (the top 5 candidates with poster, year and type to
  choose from), not found (search again or skip), matched (preselected, changeable),
  already there or duplicate (skipped).
  - **Matched:** exactly one result matches the title exactly (translated or original
    title, same comparison as search ordering), and the year if one is given.
  - **Ambiguous:** several exact matches, no exact match among the results, or the year
    doesn't match. **Not found:** no results at all.
  - **Duplicate:** resolves to the same title as an earlier line. Two lines switched to
    the same title in the preview are merged during the import (counted as duplicate):
    the earlier line is imported, marked as watched or followed if any of them is.
  - **Already there:** importing the line would change nothing (on the target list or no
    list chosen, already watched or not marked as watched, already followed or "follow"
    off). "Only already on the list" would be wrong: importing a watch history into the
    watchlist must still mark titles that are on it as watched. Recomputed whenever the
    line changes.
  - **Every change in the preview is saved right away** (choosing a candidate, the
    watched and follow switches, searching again) by a small htmx request that
    re-renders only that line. Rejected: one big form at the end (500 lines × 3 fields
    exceed Django's `DATA_UPLOAD_MAX_NUMBER_FIELDS` of 1000, and the choices would be
    lost when the page is left, which the design promises to survive). Every line can be
    searched again or skipped; matched lines keep their candidates behind "Change". The
    updated line is merged with Idiomorph (posters stay); other lines keep their state
    label until the page is reloaded (e.g. a line that becomes a duplicate of the
    changed one), the import itself always uses the current state.
  - Ambiguous lines without a choice are skipped on import and end up in the result's
    list to copy; a notice counts them before ("3 lines still need a choice").
  Rejected: asking about each ambiguous title one by one (ambiguity is common: "Dark" is
  a movie and a show; slow with long lists).
- **Options** (on the paste form): target list (existing, new or none; preselected when
  opened from a list), watched yes/no and "Follow imported shows" as defaults, each with
  a per-line switch in the preview (mixed lists in one pass). **Imported watched marks always
  get the date "unknown"** (today would distort "Continue watching" and any history; a
  common date for a whole history would be just as wrong); dates are set afterwards on
  the detail pages. A form where neither a list, "watched" nor "follow" is chosen is
  rejected, since the import would change nothing. A new list is created when the import
  starts, not on the paste form, so a cancelled import leaves no empty list behind; the
  target is stored by name, so a list deleted in the meantime comes back.
- **Following is decided per show.** "Follow imported shows" on the paste form is off by
  default and only presets the "Follow" switch, which the preview shows next to
  "Watched" once a line's choice is a show. A watch history mixes running shows (worth
  following) and ended ones; the earlier plan, one checkbox for all shows and a second
  run for those that shouldn't be followed, was clumsy for exactly that normal case.
  A switched-on line follows the show even if it is ended, cancelled or was unfollowed
  before. Help text: "Can be changed per show before importing. Also shows you
  unfollowed. Followed shows appear on the dashboard." Following is undone with one
  click, unlike lost dates, so "nothing existing is changed" doesn't need to cover it.
  For watched shows the switch decides instead of the automatic follow on the first mark
  (the import marks episodes without `_start_watching` following the show, but sets the
  status to "watching", so a later mark doesn't follow it either).
  Rejected: leaving shows with an existing `UserSeries` alone (an exception the UI would
  have to explain); a smart default (follow running, not ended shows), because the search
  doesn't return a show's status and asking TMDB per show would slow the search phase
  down; a "you unfollowed this" note per line (too much in the preview).
- **Shows are either watched completely or not started.** "Watched" marks all aired
  episodes outside of specials (season 0, consistent with when a show counts as watched)
  with an unknown date, keeping existing dates. Partly watched shows are marked
  afterwards on the show page: marking the last watched episode offers "Mark earlier
  episodes too?". Rejected: a line syntax like `Breaking Bad: S3E5` (few shows are in
  progress at once; the existing prompt is enough).
- **Nothing existing is changed:** list entries stay, watched dates of movies and
  episodes are kept, the same title twice is imported once. Each line is imported in its
  own transaction (never half a line).
- **Processed in chunks** of about 10 lines via htmx with a progress bar, for both the
  analysis (one search per line) and the import (loading each title with its seasons):
  an element with `hx-trigger="load"` posts the next step, each response returns the
  element again with the new progress, the last one redirects. The import and its lines
  are stored in the database (models `Import` and `ImportLine` in their own app
  `imports`), so the page can be left and resumed. Lines are claimed with a conditional
  update, so two open tabs don't process the same line; a claim older than two minutes
  counts as abandoned (e.g. after a worker restart). A chunk ends after 10 lines or
  10 seconds. When TMDB fails, the loop stops with "Try again" and the line stays
  pending. One import per user. The loop only runs while the page is open (said on the
  page); without JavaScript a "Continue" button runs one chunk per click. An import can
  be cancelled at any time; titles imported so far stay.
  300 lines need around 600 TMDB requests, more than fits into gunicorn's 30 s timeout.
  Rejected: one synchronous request, a background thread, a task queue with a worker
  process (one more moving part in the container).
- **Result:** imported / skipped / not found, with the lines that weren't imported in a
  read-only text field to copy. The skipped lines are listed collapsed with their reason
  (already there, same as line N, skipped by you) and a link to the title: "already
  there" is checked again when importing and can differ from the preview, and otherwise
  a missing title raises "why?". They aren't in the text field, which is for lines that
  still need something done. "New import" deletes the finished import and its lines.
  "Reset my data" deletes imports too.
- **Starting over** after a failed import: "Reset my data" in the profile (see Accounts).
  Rejected for 1.0: "Undo import" (would have to track what an import created, with edge
  cases once things change afterwards; backlog).

### Languages and region

- English source strings, **English is the default**, German the first translation
  (gettext; compiled `.mo` files are committed so nobody needs gettext just to run or
  build).
- **The region is the main setting** (country for streaming providers, release dates and
  date formats). New users get it from the browser on their first request after login
  (`de-AT` → AT, plain `de` → DE), else `DEFAULT_REGION`, else US. Country names and
  official languages come from Babel (Unicode CLDR).
- **Languages follow the region** unless overridden under "Advanced" in the profile:
  interface = the country's main language if translated, else English; TMDB language =
  main language + country (AT → `de-AT`). Visitors who aren't logged in get their browser
  language if translated, else `DEFAULT_LANGUAGE`.
- **Date and number formats** follow the region: the active language includes the country
  (`en-gb`, `de-at`); texts come from the language's translation, formats from Django's
  format for the country, falling back to the language's.

### Look and feel

- Pages: dashboard, lists, upcoming, search, detail pages, profile, About, Django admin.
  Navigation as a top bar on desktop and a bottom tab bar on phones. The current page is
  colored on a tinted pill (on phones behind the icon, like Android's navigation bar), the
  other entries are gray. Rejected: bold text alone (barely visible at the tab bar's
  small font size).
- **Hover without underlines.** Entries that link as a whole (lists overview, search
  results, compact list, announcements, episodes) get a light tint in the accent color
  (8 %) that reaches 0.75rem beyond the text and up to the separator lines (no gap), and
  their name turns to the accent color; the dashboard's "Continue watching" cards get the
  same tint. The tint is lighter than the current navigation entry or filter (15 %), so a
  hovered entry doesn't look selected. Posters get a 2px frame in the accent color and
  don't move (rejected for the cards: the frame, less clear next to the tinted
  announcements).
  A hover effect only shows where a click does something, so the whole area is
  clickable: a card's title link covers the card with its `::after` ("stretched link",
  still one link for screen readers; the check button lies above it), and a click anywhere
  in an episode row opens or closes its description (`couchowl.js`; not on the check
  button, the watched date or the open description, whose text stays selectable).
  Rejected for episodes: the same CSS trick (it would also cover the open description).
  Text links turn bold; a text shadow fakes it, because real bold is wider and pushes the
  rest of the line. Only devices with a mouse see hover effects (`@media (hover: hover)`).
  Rejected: Pico's underline (restless in rows and grids), a neutral gray tint (didn't
  match the accent-colored navigation), a poster that lifts on hover, a tinted pill or
  highlighter behind text links.
- **Loading feedback when following a link.** Links to other pages are plain page loads,
  and a detail page may first ask TMDB (a second or two). The installed PWA (standalone
  mode) has no browser interface, so no loading indicator, and on touch screens nothing
  showed that a tap arrived. `couchowl.js` marks the followed link (`data-pending`): it
  keeps its hover look (tint, accent-colored name, poster frame), on touch screens too.
  A 3px bar in the accent color runs along the top of the window, but only after 200 ms
  (CSS `animation-delay`), so fast pages don't flash it; with reduced motion it stands
  still. Desktop gets the same: one code path, and the installed desktop app lacks the
  browser's indicator too. Skipped: clicks the page handles itself (htmx via
  `preventDefault()`; poster zoom links by their `data-zoom` attribute, because their
  document listener runs after the loading one and `preventDefault()` comes too late),
  modifier clicks, new tabs, downloads, other sites and jumps to an anchor on the same page. Coming back from the bfcache resets the state (`pageshow`).
  Rejected: letting the entry blink (looks like an error, restless) and `:active` alone
  (only lasts while the finger is down, not while the page loads).
- Pico CSS (classless, no build step), color scheme follows the system and can be set in
  the profile. Installable as a PWA (manifest, icons, standalone mode; browsers install
  it only over HTTPS).
- **Tab icon:** browsers use `icon.svg`. `/favicon.ico` (16, 32 and 48 px, built from the SVG)
  is for programs that can't show SVG icons or ask for that address without reading the
  HTML. Django serves it itself, since static files have a hash in their name.
- **Update only what changes:** htmx responses replace the smallest element (a button,
  one card's text) or remove one entry; re-rendering a whole list rebuilds every poster
  and makes them flicker. Where a region is refreshed but most entries stay (live search,
  list filters, "Undo"), Idiomorph merges old and new HTML instead of replacing it.
- **The back button shows the current state.** Browsers restore the previous page from
  their caches without asking the server: the bfcache keeps the whole page in memory, the
  HTTP cache keeps its HTML. After following a show and going back, the list would still
  lack the bell, which breaks the app feeling, especially in the PWA. Every successful
  change (POST) sets the cookie `couchowl_version` to a new timestamp
  (`core/middleware.py`); pages carry the version they were made with
  (`<main data-version>`). When a page comes back (`pageshow` from the bfcache, a
  back/forward load, an htmx history restore), `couchowl.js` compares both and, only if
  they differ, loads the page again and morphs `<main>` into place (no flicker, scroll
  position stays); a changed interface language or theme reloads the whole page. Because
  Django answers with `Vary: Cookie`, the new cookie also makes Chromium skip its outdated
  HTTP cache copy. Limit: changes made on another device are not noticed (that would need
  a version in the database and a request on every back navigation). Rejected:
  `Cache-Control: no-store` (turns off the bfcache, every back navigation becomes a full
  page load) and always reloading on `pageshow` (same, plus a second load).
- **Toasts** ("S2 E5 watched · Undo") at the bottom disappear after 6 seconds. Without
  JavaScript, actions fall back to full page loads with a message.
- Episode codes are always "S1 E3", not "S01E03".
- Empty states explain how to fill the section.
- The footer shows only the version and links (About, legal notice, privacy). The TMDB
  logo and notice and the JustWatch credit are on the About page, because TMDB's terms ask
  for them in an "About" or "Credits" section.

## TMDB integration

- **Read access token** (`TMDB_API_TOKEN`) sent as a `Bearer` header, never as `?api_key=`
  in URLs, so it doesn't end up in logs.
- **HTTP client:** httpx; tests replace the network with a mock transport.
- **Throttling:** at most 20 requests per second and process; on "429 Too Many Requests"
  the client waits (at most 10 s) and retries up to twice.
- **One request per title:** details come with translations, seasons
  (`append_to_response=season/1,…`, at most 20 per request), streaming providers,
  ratings, age ratings and recommendations.
- **Recommendations** (`Title.recommendations`, `catalog.services.recommendations`):
  the first page of TMDB's `/recommendations` (20 titles of the same type, names in the
  requested language) arrives with every details request, so each load of a title
  refreshes them without an extra request; `recommendations_at` says when (empty =
  never, for titles stored before v1.4; opening such a title loads it once more, for
  "Similar titles"). Stored as JSON on the title, like the streaming
  providers, in TMDB's order (the position weighs the score): per entry TMDB ID, type,
  year, rating and votes, name and poster per language. A load in one language keeps the
  names and posters of other languages for titles still recommended, so users with
  different languages share one list. `adult` titles (pornographic films, not age
  ratings) and `softcore` ones (erotic films; the flag is undocumented) are not stored
  at all. TMDB hides both by default (`include_adult`, `include_softcore`, checked in
  December 2026: discover with the keyword "softcore" lists ~1,900 more titles with
  `include_softcore=true`, and only then flagged ones appear; well-known films with sex
  scenes like "Basic Instinct" are not flagged), so this is a safety net. Rejected for now: a
  setting to include them (see the backlog). No own table: the list is only ever read as "the
  recommendations of my liked titles" and aggregated in Python; nothing is stored per
  user. Titles not stored yet are shown from these basic data. Rejected: stub `Title`
  rows (half-filled data everywhere, hundreds per user).
- **Language fallback for titles and descriptions** (from the translations list): exact
  language (`de-AT`) → the language's main country (`de-DE`) → same language, other
  country → English → original title / empty description. TMDB returns no German
  description for many shows with `de-AT`, but does with `de-DE`. **Posters belong to the
  translation** (TMDB has localized posters).
- **Episodes** have no translations list, and `de-AT` returns placeholders ("Episode 1").
  Order: exact language → plain language (`de`) → `en-US`; further languages are only
  requested for seasons still missing descriptions. Name and description always come from
  the same language. Untranslated season names arrive as the English placeholder
  "Season 3"; they are stored empty and shown as the translated default name.
- **Seasons and episodes are identified by their numbers.** Those TMDB no longer lists
  are deleted, together with their watched marks.
- **Three ways data is refreshed:**
  1. **On demand:** opening a detail page or adding a title loads it if missing, older
     than 24 hours, or without the providers of the user's region or recommendations.
  2. **Daily:** `manage.py sync_tmdb` at 03:30 UTC reloads every show someone follows or
     is watching, in all their users' TMDB languages; shows loaded in the last 6 hours
     are skipped (`--force` reloads all). Then titles someone liked (👍/👍👍, movies
     too), if their recommendations are missing, older than 30 days or lack one of
     those users' languages: they are the sources of the recommendations, and a liked
     movie is otherwise only loaded when someone opens it. One failing title doesn't
     stop the run. Other movies aren't synced (only with movie announcements, see
     backlog).
  3. **Manually:** the ↻ after the date in the data line of detail pages ("Refresh data
     now"; rarely needed, so an icon instead of a button), "Refresh all" on "Upcoming",
     `sync_tmdb` on the command line.
- **Lists, dashboard, "Upcoming" and "Discover" never ask TMDB** when shown; loading many
  titles at once would be too slow. They show the stored texts, in the nearest stored
  language if needed.
- **When TMDB is unreachable**, stale data from the database is shown instead of an error.
  Without a token, search shows a notice.
- **Poster proxy** (`/posters/<size>/<file>`): only sizes `w92`, `w185`, `w342`, `w500`,
  `w780` and valid TMDB file names, only for logged-in users. Files are stored in
  `DATA_DIR/posters` once and never change (a new image has a new name), so browsers may
  cache them for a year. Provider logos use the same proxy.
- **Large poster on detail pages:** clicking the poster opens it in a native `<dialog>`
  (Pico's blurred overlay; a few lines in `couchowl.js`, no lightbox library). It shows
  the already loaded small image at once and swaps in `w780` once that has loaded, so the
  page itself loads nothing extra and only enlarged posters end up in the cache. `original`
  was rejected (often several MB). A click anywhere or Esc closes it; without JavaScript the
  link opens the image itself. Opening adds a history entry (`history.pushState`), so the
  back button (Android, browser) closes the dialog instead of leaving the page; closing by
  click or Esc goes back that entry, so no dead entries pile up. The dialog is open exactly
  while that entry is current (also after a reload or "forward"). Only closes by the user
  go back: not those following the history (the asynchronous `close` event can arrive
  after a quick back and forward) and not those of a page being left (Chrome closes the
  dialog after `beforeunload`; going back would cancel a reload). htmx ignores the entry
  (it only restores its own entries, marked `htmx: true`).
- Titles are read-only in the Django admin (the data belongs to TMDB).
- JustWatch was rejected as a data source: no official API, and its terms forbid
  unofficial use. Its provider data reaches us through TMDB, with attribution.

## Architecture

- **Django 6.1 + htmx** on Python 3.15 (the newest version Django and all dependencies
  support), managed with uv. Endpoints return HTML fragments via template partials;
  Alpine.js where the browser needs a little logic; own JavaScript stays in one small file
  (`core/static/core/couchowl.js`).
- **No CDN:** htmx, Idiomorph, Alpine.js and Pico are vendored in `core/static/vendor/`
  and served with whitenoise.
- **Apps:** `core` (layout, dashboard, upcoming, About, health, backups), `accounts`
  (users, invitations, profile, rate limits), `catalog` (TMDB, titles, lists, shows,
  posters, sync), `imports` (batch import).
- **Configuration only via environment variables** (django-environ); every variable is
  documented in `.env.example`. Secrets never go into the repository.
- **SQLite by default**; PostgreSQL optional via `DATABASE_URL`.
- **The name appears in one place:** `APP_NAME` in `config/settings.py`. Internal names are
  neutral (`APP_VERSION`, CSS variables `--app-…`), so a rename touches nothing technical.
  Translated sentences contain the name directly, because German needs it in compounds
  ("Couch-Owl-Passwort"). Spelling: "Couch Owl" in texts, `couchowl` for everything
  technical.

### Data model

- `accounts.User` (custom user model from day one): `region`, `ui_language` and
  `tmdb_language` (empty = derived from the region), `theme`, `list_layout`,
  `show_followed_list`, `ask_for_rating`.
- `Invitation`: token, optional e-mail, note, `created_by`, `expires_at`, `used_by`.
- `Title` (`tmdb_id` + `media_type`) with language-neutral data (dates, status, networks,
  countries of origin, streaming providers, movie release dates and age ratings per region, rating,
  TMDB's recommendations with names per language); `TitleTranslation` per language
  (name, description, poster). `Season` and `Episode` (numbers, air dates, runtime, season finale) with translation
  tables.
- `UserList` and `ListItem`.
- `UserSeries`: user, show, `following`, `followed_at`, `status` ("watching" is set on the
  first mark).
- `WatchedMovie` and `WatchedEpisode`: user, title/episode, `watched_at` (nullable =
  unknown date), unique per user.
- `Rating`: user, title, `value` (-1, 0, 1, 2; no row = not rated), `rated_at`, unique per
  user and title.
- `Import` (one per user: state, target list name, defaults) and `ImportLine` (pasted
  text, query, search status, up to 5 candidates as JSON, choice, watched, follow,
  result, `claimed_at`). Candidates are stored, not searched again, so the preview stays as it
  was even after TMDB's search cache expires.
- Announcements, "Continue watching" and the followed-shows list are computed by queries,
  not stored.

## Operations

- **One container** (Compose service `couchowl`): `tini` as PID 1 (forwards signals, reaps
  processes) → entrypoint runs `migrate` → `honcho` starts `web` (gunicorn, `WEB_WORKERS`)
  and `cron` (supercronic: TMDB sync, backup). If one process dies, the container exits
  and Docker restarts it (`restart: unless-stopped`). Logs of both go to `docker logs`.
  supercronic runs without `-quiet`: that option also hides the output of the jobs, so
  a failed backup only showed "exit status 1" without the reason.
- **Image:** `python:3.15-slim`, multi-stage; uv installs dependencies into a venv in the
  builder; the final stage has no uv or compiler and runs as uid 1000. Static files are
  collected at build time, so the image stays immutable and the app needs no write access
  to `/app`. Alpine Linux was rejected (musl, wheel problems), distroless too (no shell,
  Python version tied to Debian). amd64 and arm64.
- **`SITE_URL` is the one address setting:** it determines the allowed host, the trusted
  origin for forms, secure cookies and HSTS for https, and the links in e-mails. Separate
  `ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS` are a classic trap (forget the second and
  every form fails behind HTTPS); both remain as optional extras. Links use `SITE_URL`
  because not every proxy forwards the public host name. An https `SITE_URL` without a
  proxy stops the start with a clear message.
- **`TRUSTED_PROXY_COUNT`** (like Express's `trust proxy`, default 0): only then are
  `X-Forwarded-For` and `X-Forwarded-Proto` believed. The client address is the entry the
  outermost trusted proxy appended; entries further left can be forged and are ignored.
  Addresses are normalized (ports, IPv4-mapped IPv6; IPv6 cut to its /64 network). django-axes and all rate
  limits use the same function (`accounts.throttle.client_ip`); gunicorn doesn't trust the
  headers itself. Proxy setups are documented vendor-neutrally.
- **HSTS** with https: one year, no subdomains (other subdomains may be other services),
  no preload (hard to undo); `HSTS_SECONDS=0` turns it off. **No http → https redirect**
  in Couch Owl: the proxy does that, and the container's health check uses http.
- **IPv6 without a proxy:** Docker often forwards IPv6 through its own helper process, so
  Couch Owl only sees Docker's internal address. The docs recommend a reverse proxy.
- **Backups: the app only makes a consistent copy;** keeping it safe (other disk, cloud,
  versions) is the host's job. Copying a live SQLite file can produce a broken copy; only
  the app can copy safely via SQLite's backup API. `manage.py backup` runs at 03:00 UTC
  into `BACKUP_DIR` and keeps `BACKUP_KEEP` copies (default 3; the host keeps versions);
  only files named `couchowl-YYYYMMDD-HHMMSS.sqlite3` are rotated. **No `restore`
  command:** restoring means stopping the container and copying the file back; `migrate`
  brings older copies up to date. PostgreSQL users use `pg_dump`.
- **Failed backups are shown to admins,** since nobody reads logs unprompted. Any error
  of `manage.py backup` is written to `DATA_DIR/backup-status.json` (first failure,
  latest error) and removed by the next success. Not in the database (it may be the
  problem) and not in `BACKUP_DIR` (often a host folder whose permissions are). Admins
  (`is_staff`) see a notice in the app and the Django admin while that file exists or the
  newest copy is older than 48 hours; the age check also catches a job that was killed
  before it could write the status. 48 hours tolerate one missed night (server switched
  off). Without any copy, the notice waits until the installation (first applied
  migration) is 48 hours old. With e-mail set up, active admins with an address get one
  e-mail per failure streak, not one per night; the notice is the reminder. Rejected:
  marking the container unhealthy in `/healthz/` (a restart fixes no backup, and some
  setups restart unhealthy containers automatically); a separate `ADMINS` setting
  (staff users already have addresses).
- **Versions:** Semantic Versioning, `CHANGELOG.md` in "Keep a Changelog" format, version
  in the footer, on the About page and in the health check. `pyproject.toml` is the single
  source of the version. An update is a new image plus a restart; migrations run on start.
  1.0 started as release candidates (`1.0.0-rc.1` to `rc.3`) tested in a real
  installation; `1.0.0` is `rc.3` unchanged.
- **Published image:** `ghcr.io/okoetter/couchowl` (GitHub Container Registry), for
  `linux/amd64` and `linux/arm64` under one tag (multi-arch). GHCR needs no extra account
  or secret (the workflow's own token pushes) and has no pull limits for public images.
  Docker Hub as a second registry was rejected for now: another account and token for
  little gain.
- **Tags:** the Git tag `v1.2.3` produces the image tags `1.2.3`, `1.2`, `1` and `latest`,
  so users can pin as tightly as they like (`COUCHOWL_VERSION` in `.env`, default
  `latest`). Pre-releases (`v1.0.0-rc.1`) get only their own tag and a GitHub
  "Pre-release", so nobody runs a release candidate by accident. Every release, pre-release
  or not, also moves `next`: whoever tests release candidates sets `COUCHOWL_VERSION=next`
  once instead of entering each version. `next` follows the order of publication; ordering
  by version number (no `next` move for a bug fix of an older line) was left out because
  releases are linear so far. No image per push to main (`edge`): every published image
  went through a release.
- **Installation without git:** `docker-compose.yml` pulls the image; the release attaches
  it and `env.example` (GitHub removes leading dots from file names), so
  `releases/latest/download/…` always fetches matching files. Building from source is an
  extra Compose file (`docker-compose.build.yml`): one file with both `image` and `build`
  would sometimes pull and sometimes build, depending on what is cached.
- **Release workflow:** the release commit (version, CHANGELOG) is pushed to main with
  the changes it releases, and the tag follows once CI is green for it. A tag starts
  `release.yml`: `scripts/release_check.py` checks that tag, `pyproject.toml` and the
  `CHANGELOG.md` section agree (and turns that section into the release notes), and asks
  the GitHub API whether CI passed on main for the tagged commit. The tests don't run
  again: they used to run three times per release (the changes, the release commit, the
  tag) for practically the same code. A cancelled macOS job counts as passed, because
  GitHub's macOS runners sometimes wait in a queue for a long time (twice for
  1.2.0-rc.2); a failed one doesn't. Then the Docker smoke test runs on amd64 and arm64
  (`smoke-test.yml`, shared with `ci.yml`), and only then is the image pushed. arm64 is
  tested only here, as it is slow under emulation. Rejected: `[skip ci]` on the release
  commit (it would skip the tag's workflow too); `paths-ignore` for `pyproject.toml`
  (real dependency updates would go untested); waiting in the release workflow for a
  running CI (a re-run of the release does the same without holding a runner). arm64 is
  built with QEMU emulation on the normal
  runners: all dependencies are pure Python, so emulation costs minutes, not hours;
  native arm64 runners would need an extra merge step for the multi-arch tag. Each release
  uses its own Docker build cache, so nothing cached by other branches ends up in an image.
- **Workflow hygiene:** actions are pinned to commit hashes (a tag like `v4` can be moved
  to other code; a hash can't), Dependabot proposes updates with a week's delay, jobs get
  only the permissions they need (only publishing may write packages and releases), and
  actionlint and zizmor check every workflow change.

## Security

- Django defaults (CSRF, secure cookies and HSTS with https), django-axes, rate limits,
  invitation tokens with expiry, poster proxy only for logged-in users.
- **No publicly known `SECRET_KEY` in production:** with `DEBUG` off, the start stops if
  the key is the placeholder from `.env.example` or a Django development key
  (`config/security.py`). Only these values are refused, not short keys in general, so
  existing installations with a key of their own keep starting after an update.
- A Content Security Policy is in the backlog: the standard build of Alpine.js needs
  `unsafe-eval`; a strict policy needs Alpine's CSP build.

## Open source

- **License: AGPL-3.0-or-later.** Copyleft that also covers network use: whoever runs a
  modified version for others must offer its source code, which is common for self-hosted
  apps. "Or later" (the FSF's recommendation) allows moving to future versions without
  asking every contributor. Contributions are under the same license.
- **About page** (`/about/`, public): version, license, source code link, TMDB logo and
  notice, JustWatch credit, legal links. Public so that the source code and the legal
  links reach every visitor. `SOURCE_URL` can point to a modified version's code.
- **`IMPRINT_URL` and `PRIVACY_URL`** link to pages the operator publishes elsewhere;
  Couch Owl hosts no legal texts. `docs/deployment.md` lists what Couch Owl stores, as a
  basis for a privacy policy.
- **Name:** "Couch Owl" was chosen because nobody in the same field (watchlists,
  trackers, media servers) uses it; checked on GitHub, the web, app stores and in
  trademark notices. Rejected because taken or too close in the same field: Couchplan,
  Sofa…, Snug, CouchSloth, Serialist, Laterna, Couchbuddy, Couchradar (too close to Radarr
  and CouchPotato). The app icon is an owl on a couch.

## Testing

- **pytest-django**, focused on logic and on request → view → database → template
  (including access rules: nobody sees other people's lists, and htmx fragments).
- **TMDB is never called in tests:** the autouse fixture `fake_tmdb` blocks the network
  and serves saved, shortened real responses from `catalog/tests/fixtures/`.
- Tests run in German so the translations are exercised too.
- **Levels:** unit and integration tests (pre-commit hook, with ruff); end-to-end tests
  with Playwright for core flows and screenshots of important pages in light/dark and
  desktop/phone (marker `e2e`, too slow for pre-commit); live checks against the real TMDB
  API (marker `live`, run by hand); a Docker smoke test (`scripts/smoke_test.py`) that
  starts the real image and checks health, version, static files, the non-root user, the
  crontab and a backup.
- **Cross-platform development:** no bash-only scripts, everything runs via `uv run`;
  `.python-version`, `.gitattributes` and `.editorconfig`. CI runs the tests on Linux,
  macOS and Windows; the browser tests only on Linux (they test the browser, not the OS),
  with the screenshots as a downloadable artifact. The smoke test is a Python script, not
  a shell script, so it runs on every OS.
