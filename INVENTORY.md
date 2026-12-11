# Lazernet without AI: what I ask Claude for, and what covers it

Built 2026-12-11 from Dallas's own messages to Claude Code (258 prompts, 2026-11-13 → 12-11;
older transcripts are gone) checked against every command on PATH and every systemd timer.
Goal: routine operations need no AI. New tools go in `scripts/`, get a line in `lazernet`,
and `lazernet check` must pass.

Status: **done** = a command or timer covers it · **partial** = some of it · **gap** = still needs Claude.

## Recurring asks, most frequent first

| # | What I keep asking | Times | Status | Covered by / what's missing |
|---|---|---|---|---|
| 1 | "How's the conversion/encoding/sync going?", "did X finish?", "anything happen while I was out?" | ~15 | **gap** | `lazernet-snapshot` shows *current* state, but nothing answers "what ran and what changed since <date>". Need **`lazernet-since [2d]`**: timer results, healer actions, imports, failures, alerts sent. |
| 2 | "Track/add <title>", "did they come in?", "check if the downloads grabbed" | ~12 | **done** | `media-get`, `media-status` (12-11). |
| 3 | "Clean up the failed ones", "look at the N import failures", "clear them" | ~8 | **partial** | media-healer fixes stuck imports on a timer; `media-healer-control.sh status/logs`. Missing: a safe **`media-failed`** that lists failed/blocked downloads by downloadId and offers remove+blocklist+re-search per item. (`arr-queue-cleanup.sh` is retired: it deleted the wrong rows.) |
| 4 | "Message Nick to resend…", "send Nick a message" | 3 | **gap** | `discord-notify` only DMs Dallas. Need **`discord-dm <name> <text>`** using `people.json` names. |
| 5 | Import a folder of music I downloaded (Hold Steady live shows, b-sides) and name/date it | ~5 | **gap** | Done by hand every time. Need **`music-import <dir>`**: match to artist, tag live albums with dates, move into Records, rescan. |
| 6 | Plex rescan / "read the Plex token" | 3 | **gap** | Need **`plex-scan [music|tv|movies]`** (reads the token itself). |
| 7 | Search Soulseek for a specific album, outside the Lidarr queue | 3 | **gap** | Need **`slsk-search <query>`** with a pick list (slskd API). |
| 8 | Google Takeout: download the links, then restore into Immich | ~8 | **partial** | `immich-go` imports. Download step was painful each time (cookies, URLs). Need **`takeout-fetch <cookies> <urls…>`** + a written runbook. |
| 9 | "X is getting a VPN block", "split-tunnel the iPad" | 2 | **gap** | Needs a Flint script: **`vpn-bypass <device> on|off`** + docs. |
| 10 | "Core/model/NAS went down — why?", "lost the NAS mount" | 3 | **partial** | watchdog + `lazernet-fixnet.sh` exist. Missing **`lazernet-why`**: last boot reason, OOM/kernel errors, mount drops, from the journal. |
| 11 | Docs/changelog updates, new features, plans | many | n/a | Building things is fine to do with AI. |

## Cleanup found while building this

- `~/.local/bin/movie` and `~/.local/bin/tv` have **API keys hardcoded** in them, and `media-get` replaces them. Delete them (and rotate the Sonarr/Radarr keys if those files were ever copied anywhere).
- `gphotos-sync.timer` is still **enabled**, but it's a known 0-byte no-op (Google API scope). Disable it, or it hides the real Photos status.
- `arr-queue-cleanup.sh` is retired but still on PATH as if usable. Remove or rename it `*.retired`.
- `tg-notify-download.sh` (Telegram, retired 10-27) is still in `/usr/local/bin` and lazernet-infra.
- `/usr/local/bin` has ~15 `*.bak*` files. They're in git (lazernet-infra), so they can go.
- `scripts/install.sh` copies scripts into `/home/scripts`, which is not on PATH: `qbt-status` was unreachable until linked into `~/.local/bin` today. Switch install.sh to symlinking into `~/.local/bin` (no sudo needed).
- `discord-notify --help` sends a DM saying "--help". It should print usage instead.

## Suggested order

1. `lazernet-since`: it answers the #1 ask.
2. `discord-dm`: small, used often.
3. `media-failed`: the most common hands-on fix.
4. `plex-scan`, `slsk-search`: small.
5. `music-import`, `takeout-fetch`, `lazernet-why`, `vpn-bypass`: bigger, one at a time.
