# Lazernet without AI: what I ask Claude for, and what covers it

Built 2026-12-11 from Dallas's own messages to Claude Code (258 prompts, 2026-11-13 → 12-11;
older transcripts are gone) checked against every command on PATH and every systemd timer.
Goal: routine operations need no AI. New tools go in `scripts/`, get a line in `lazernet`,
and `lazernet check` must pass.

Status: **done** = a command or timer covers it · **partial** = some of it · **gap** = still needs Claude.

## Recurring asks, most frequent first

| # | What I keep asking | Times | Status | Covered by / what's missing |
|---|---|---|---|---|
| 1 | "How's the conversion/encoding/sync going?", "did X finish?", "anything happen while I was out?" | ~15 | **done** | `lazernet-since [3d\|tuesday\|2026-12-08]` (12-11): reboots, failed jobs, media arrived/failed, healer findings, alerts DMed, waiting requests. Current state: `lazernet-snapshot`. |
| 2 | "Track/add <title>", "did they come in?", "check if the downloads grabbed" | ~12 | **done** | `media-get`, `media-status` (12-11). |
| 3 | "Clean up the failed ones", "look at the N import failures", "clear them" | ~8 | **done** | `media-failed` (12-11): lists failed/stuck downloads by downloadId with a suggested fix; `--fix` walks them (blocklist+search, remove stale row, skip), confirms, batches one search per app. Import failures still need a human look (reasons shown). Bindery not covered yet. |
| 3b | "Things half-download or get stuck and I never hear about it" | (12-11) | **done** | `media-failed-watch.timer` (user timer, every 30 min): one DM per new failed/import-blocked/no-progress-6h download (names who is waiting on it), a daily 9am reminder of anything open >24h, one DM if an app can't be read. Root cause it fixes: media-healer alerts once per *check*, so after the first blocked import (GoT, 381h ago) every later one was silent. Units in `systemd/`, symlinked into `~/.config/systemd/user`. |
| 4 | "Message Nick to resend…", "send Nick a message" | 3 | **done** | `discord-dm <name> [text]` (12-11): people.json names, asks before sending, mirrored to their log thread. |
| 5 | Import a folder of music I downloaded (Hold Steady live shows, b-sides) and name/date it | ~5 | **done** | `music-import <dir>` (12-11): one album or a folder of them → `Records/<Artist>/<Album>/NN - Title`; live shows named `YYYY-MM-DD Venue, City` from the folder name; tags (album, albumartist, N/T, disc, date); world-readable; Plex rescan + Live tag/locked title. Copies by default (`--move`), never merges into an existing album, warns if Lidarr's Audio folder seems to have it. Venues still need checking against setlist.fm by hand (`e N` edits). |
| 6 | Plex rescan / "read the Plex token" | 3 | **done** | `plex-scan` (12-11): `plex-scan tv the agency`, `plex-scan music`, `plex-scan <path>`, `--wait`. Token is PLEX_TOKEN from secrets.env (Preferences.xml is plex-only and not needed). |
| 7 | Search Soulseek for a specific album, outside the Lidarr queue | 3 | **done** | `slsk-search <query>` (12-11): album folders ranked (free slot, full album, FLAC/320, speed), `f N` tracklist, confirm, download to `Soulseek/<folder>/`; `--status`, `--reconnect`. Some artist names are blocked server-side; search the album title. |
| 8 | Google Takeout: download the links, then restore into Immich | ~8 | **done (download)** | `takeout-fetch` (12-11): `links <file|->` saves them privately and fixes Firefox's wrong `i=`; each round resumes every part with checked HTTP ranges (never restarts over data, never saves a sign-in page, one download per part), deletes the cookie file; `--watch` runs a round per fresh cookie file and DMs progress; `status`, `verify`, `clean`. `takeout-fetch --help` is the runbook (Firefox + scp steps). Import/restore into Immich stays separate (immich-go / `~/takeout-restore.py`). |
| 9 | "X is getting a VPN block", "split-tunnel the iPad" | 2 | **done** | `vpn-bypass [devices | <device> on|off|check]` (12-11): runs on core, ssh root@flint. Adds/removes the MAC in route_policy rule "TVs - No VPN" (uci, committed, daily backup) and the live ipset `tv_novpn` (no VPN restart), resets that device's connections; warns if the rule is after "Primary Tunnel"; `check` counts its connections out via VPN (10.5.0.2) vs WAN. |
| 10 | "Core/model/NAS went down — why?", "lost the NAS mount" | 3 | **done** | `lazernet-why [core|model|nas] [since]` (12-11): per boot, clean vs sudden stop (+ errors in its last 10 min), core+model stopping together = power cut, kernel OOM/GPU/lockup/disk/MCE/panic/link, NFS outages as episodes (soft mounts log no OK), crashed/restart-looping services, NAS ports now. Reads model over ssh. NAS has no SSH (DSM → Terminal & SNMP) so its own logs aren't read. First run found: 11-28 21:24 power cut (both down 25h), model lost NAS 11-24 17:17→22:20. |
| 11 | Docs/changelog updates, new features, plans | many | n/a | Building things is fine to do with AI. |

## Cleanup found while building this

- `media-healer-control.sh enable-notify` / `disable-notify` still say "Telegram" (the healer sends to Discord now). Wording only.
- `lazernet-since` used to miss every user-timer failure (bot timers, disk-watch…): fixed 12-11.

- `~/.local/bin/movie` and `~/.local/bin/tv` have **API keys hardcoded** in them, and `media-get` replaces them. Delete them (and rotate the Sonarr/Radarr keys if those files were ever copied anywhere).
- `gphotos-sync.timer` is still **enabled**, but it's a known 0-byte no-op (Google API scope). Disable it, or it hides the real Photos status.
- `arr-queue-cleanup.sh` is retired but still on PATH as if usable. Remove or rename it `*.retired`.
- `tg-notify-download.sh` (Telegram, retired 10-27) is still in `/usr/local/bin` and lazernet-infra.
- `/usr/local/bin` has ~15 `*.bak*` files. They're in git (lazernet-infra), so they can go.
- `scripts/install.sh` copies scripts into `/home/scripts`, which is not on PATH: `qbt-status` was unreachable until linked into `~/.local/bin` today. Switch install.sh to symlinking into `~/.local/bin` (no sudo needed).
- `discord-notify --help` sends a DM saying "--help". It should print usage instead.

- slskd wedged in "Disconnecting" 12-11 19:39 for ~20 min, every search/enqueue (Lidarr too) failed, nobody told. Its connection watchdog is **disabled**. Fixed by hand (`slsk-search --reconnect`). Now watched: `media-failed --watch` reconnects it once and DMs; if that fails, one DM until it's back (12-11).
- `/opt/lazernet/slskd/cleanup_soulseek.py` has the Lidarr API key hardcoded.
- slskd keeps every search: 25,991 stored, `search.db` 615 MB.

- core `logrotate.service` failed 2× (12-01): not looked at.
- NAS SSH is off (port 22 refused from core and model): enable in DSM if NAS-side logs are wanted.

## Suggested order

1. ~~`lazernet-since`~~ done 12-11.
2. ~~`discord-dm`~~ done 12-11.
3. ~~`media-failed`~~ done 12-11.
4. ~~`plex-scan`~~, ~~`slsk-search`~~ done 12-11.
5. ~~`music-import`~~, ~~`takeout-fetch`~~ done 12-11. ~~`lazernet-why`~~, ~~`vpn-bypass`~~ done 12-11. Every gap on this list now has a command.
