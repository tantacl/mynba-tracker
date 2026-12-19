# MyNBA League Tracker: hand-off notes

Last updated December 19, 2026, when the tracker moved off Claude artifact hosting onto GitHub.

## Where everything is
| What | Where |
|---|---|
| The app (use this) | https://tantacl.github.io/mynba-tracker/ (GitHub Pages) |
| App source, public repo | https://github.com/tantacl/mynba-tracker (no league data in it) |
| League data, private repo | https://github.com/tantacl/mynba-tracker-data, `data/<collection>.json` |
| Working copy on the PC | `OneDrive/Desktop/Claude Apps/MyNBA Companion/MyNBA-Companion-source` (a git clone of the app repo) |
| Data export from Claude | `OneDrive/Desktop/Claude Apps/MyNBA Companion/data-export-2026-12-19` (the same 841 documents as the data repo's first commit) |
| Old Claude artifact | https://claude.ai/artifact/C4gVoDdnxF7BzgYihKioQZ (frozen; see "The old Claude artifact") |

Nothing in the app depends on a Claude subscription any more, except the few Claude-only extras listed below. The league data, every AI-written blurb already saved, coach photos, logos, headshots and hot zones all live on GitHub.

## Connecting a device
Each browser asks once for a GitHub access token, and keeps it only in that browser.
1. On GitHub: Settings → Developer settings → Fine-grained tokens → Generate new token (https://github.com/settings/personal-access-tokens/new).
   Repository access: Only select repositories → `tantacl/mynba-tracker-data`. Permissions: Contents → Read and write. Pick the longest expiry offered.
   (An existing fine-grained token, like the one for bills-data, can be edited to add this repo instead.)
2. Open the app, paste the token in the GitHub Sync box, Connect. Do it on the phone and the computer.
3. When the token expires, the app says so and asks for a new one. Setup → Your Data → GitHub Sync changes or removes it.
"Use This Device Only" skips GitHub and keeps the league in that browser alone (the app's old local mode).

## How saving works (`ghstore.js`)
The app was written against the Claude artifact database (`window.claude.use('db')`). `ghstore.js` gives it the same small interface backed by GitHub:
- `db.collection(c).onSnapshot(cb)` and `db.collection(c).doc(id).set(obj)` / `.delete()`; `connect()` in src.html uses Claude's database inside Claude and `GHStore` everywhere else.
- Each collection is one file, `data/<collection>.json`: a JSON object of `"id": {document}`, one document per line, sorted by id.
- A save goes into an outbox in the browser's localStorage first (so closing the page loses nothing), then about a second later it is committed with the GitHub contents API, one commit per collection ("Update players (3 changes) from phone").
- If another device saved the same collection in the meantime, GitHub refuses the stale write; the app re-reads that collection and writes its own changed documents on top, so both devices' edits to different documents survive. Two devices editing the same document: the later save wins.
- Other devices' saves are picked up every 30 seconds while the page is open, and whenever it comes back into view.
- A small pill bottom-left shows "Saving to GitHub…", "Saved to GitHub", or an error with Retry. Offline saves stay in the outbox and go out once GitHub is reachable.
- Every save is a commit, so the data repo's history is a full undo history. Setup → Your Data → Export Backup still works (it copies the backup to the clipboard outside Claude).

## Files (app repo)
- `src.html`: the app's source. Edit this, never index.html.
- `ghstore.js`: GitHub storage (above), inlined at `/*__GHSTORE__*/`.
- `mig_inline.js`: the workbook import code, inlined at `/*__MIGRATION__*/`.
- `mynba_tools.py`: the Python helper (2kratings scraper and Basketball Reference stats), embedded at `<!--__PYTOOLS__-->`.
- `build.js`: `node build.js` produces `index.html` and syntax-checks it.
- `index.html`: the built app that GitHub Pages serves.
- `logos/*.svg` (30 NBA logos), `coachimg/c_*.jpg` (coach photos), `headshots.json`, `hotzones.json`, `icon-512.png`, `apple-touch-icon.png`: served as-is.
- `tools/ghmock.py`: a local stand-in for the GitHub endpoints ghstore.js uses, for testing without a real token.
- `.nojekyll`: tells GitHub Pages to serve the files untouched.

## Changing the app
1. Edit `src.html` (or `ghstore.js`), run `node build.js` in the source folder. Keep LF line endings.
2. Test locally: from the `MyNBA Companion` folder, `.claude/launch.json` has `tracker-local` (the app on http://localhost:8765) and `gh-mock`
   (fake GitHub on port 8799, seeded from `data-export-2026-12-19`). In the browser console run
   `localStorage.setItem('mynba-gh',JSON.stringify({repo:'tantacl/mynba-tracker-data',api:'http://localhost:8799'}))`, reload, and use `test-token` as the token.
   Clear the `mynba-*` localStorage keys afterwards.
3. `git add -A`, `git commit`, `git push`. GitHub Pages updates in about a minute.

## Claude-only extras
These used Claude inside the artifact and have no Claude to call on GitHub. Each already had a fallback, and none was changed in the move:
- **Team blurbs:** the 17 blurbs Claude already wrote are saved on each team and show as before. Edit Team Info → Generate now writes a blurb from the league data instead ("Claude isn't available here, so this one is written from your data"); Generate All says it needs Claude.
- **Reading screenshots** (the Read the Screenshots buttons in the stats importers): says it needs Claude. Enter stats by hand, paste them, or import a file.
- **Installed desktop app and its buttons** ("Install as App", Pull Stats, Sync Ratings from the app): unavailable. The helper still runs by itself: `py -3 mynba_tools.py check`, `... stats --season 2027 --out stats.json`, `... ratings --teams utah-jazz --out ratings.json`, then import the JSON in the app.
- **Save dialogs** (Export Backup, Download the Helper Script, the pick list): outside Claude these copy the file's text to the clipboard instead of saving a file. The data repo's history is the main backup now.

## The old Claude artifact
- Left exactly as it was (version 1797651547-fcca). Its database still holds the league as of December 19, 2026, but nothing syncs between it and GitHub.
- Don't edit the league there any more: changes made there won't reach the GitHub version.
- It keeps working while the Claude subscription lasts, and may disappear after.

## League data notes
- Collections: league (meta), teams, players, tx, news (League Log), seasons, brackets, records, picks, stats, notes, sheets (imported workbook tabs), port, injuries, snaps (end-of-season roster snapshots), tstats (team stats), draft, rup, coaches.
- Player stats: `players/<id>.gs[season].s` (regular season, per game; percentages out of 100) and `.gsp` (playoffs). Team stats: `tstats/<season>~<rs|po>~<pg|p100>`.
  Contracts: `players/<id>.sal = {from, a:[$M per season], o:['','tm','pl']}` plus a `contract` summary; team contract books in `teams/<CODE>.book`.
- The workbook is the source of truth over in-game screens. Trade exceptions and dead cap are kept only when a logged transaction explains them.
- Still missing: individual playoff stats for 2024-25, and the playoff per-100 team stats page.

## App conventions
- Title case comes from a script (`capEl` in src.html), not CSS: buttons, links, headings and table headers get title case with "a", "an", "the" and "vs" left lowercase. Write source strings in sentence case.
- Phones: built for a Galaxy S24+ (384 px wide). Tables stay tables and scroll sideways with the first column pinned (`.stack` and `.rsx` CSS) instead of stacking into tall cards. No work for Apple or other devices unless asked.
- Transactions involving a player rated 88+ (`STAR_OVR`) add a League Log entry automatically (`news/tx_<transaction id>`, `auto:true`, worded like a news report by `txStarText`); editing or deleting the transaction updates or removes it, and hand-edited entries are left alone.
- Players → Stats: column views (Overview, Shooting, Playmaking, Rebounding, Defense, Advanced), a Qualified filter (65+ games, `QUAL_GP`), and FP/G = PTS + REB + AST − TO + 3×STL + 3×BLK.
- Player cards → All Stats: blocks tinted green/red against the average qualified player (regular season) or playoff players averaging 20+ minutes (playoffs); left plain under 8 minutes a game or under 15% of the team's games.
- Team News (`teamNews`) on Jazz HQ and team pages lists the team's transactions, injuries and coaching (hot seat pinned on top).
- Shot tendency = FGA/36 × 10 ÷ 2, capped at 100.
- Team OVR tier label: "Team OVR, Top 5 / Top 10 / Top 20 / Bottom 10 / Bottom 5" from the league rank of the unrounded top-8 average (`ovrTier`).
  A team one spot either side of a cutoff (5/6, 10/11, 20/21, 25/26) shows its own label or the neighbouring one, 50/50, rolled once per session. Fewer than 20 teams with ratings → plain "Team OVR".
- Logos: `logo(code,size)` draws `logos/<CODE>.svg`. `LOGO_EDGE` holds each logo's outer-edge colours; `logoClash(code,bg)` flags a logo under 2.2:1 contrast with what's behind it,
  which then gets a white outline. Re-measure `LOGO_EDGE` if a logo file changes.

## Python helper (tested December 10, 2026)
- `stats --season 2027` returns 492 players in about a second; the app imports them as season "2027".
- `ratings --teams utah-jazz` reads 18/18 players in about 70 seconds with all attributes, potential and badges. Its Chrome skips the ad networks in `AD_HOSTS` and restarts if it dies.
- It prints `@@{json}` progress lines. The scraped ratings have not been applied to the league.
