# MyNBA League Tracker

A franchise tracker for an NBA 2K MyNBA league: standings, power rankings, rosters, contracts, stats, playoffs, the draft and a league log.

**Open it:** https://tantacl.github.io/mynba-tracker/

This repo holds the app only. The league itself is saved in a private repo (`tantacl/mynba-tracker-data`) that the app reads and writes through the GitHub API, so the phone and the computer show the same league. The first time you open the app on a device, it asks for a GitHub access token for that data repo (see HANDOFF.md, "Connecting a device").

See [HANDOFF.md](HANDOFF.md) for how the app is built, hosted and changed.
