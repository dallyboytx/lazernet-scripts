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

Fixed 12-11:
- `~/.local/bin/movie` and `tv` (API keys written into them) removed; `media-get` replaces them. Those keys appear only in the PRIVATE lazernet / lazernet-infra history; this public repo's history has no secrets (scanned 12-11).
- `install.sh` symlinks every command into `~/.local/bin` and links the user timers; dotfiles only with `--dotfiles`. `qbt-status`/`qbt-rescan` made executable.
- `discord-notify --help` prints usage (it used to DM "--help").
- `cleanup_soulseek.py` reads the Lidarr key from config.xml at run time.
- slskd `retention.search: 1440` (applied live, no restart): the 25,991 stored searches get purged.
- Sonarr custom format "x265 / HEVC" now `\b[xh]\.?265\b|\bhevc\b` (also H265 / H.265); backup `/opt/lazernet/sonarr-cf2-backup-2026-12-11.json`.
- slskd wedge: watched by `media-failed --watch` (reconnect once + DM).
- `lazernet-since` user-timer failures: fixed.
- Docs: https://docs.lazernet.org/how-to/command-line/ (all commands, "I want to…" table).

Needs root: `~/cleanup-2026-12-11.sh` (review, then `sudo bash ~/cleanup-2026-12-11.sh`; it archives, never deletes):
- disable `gphotos-sync.timer` (0-byte no-op)
- move `arr-queue-cleanup.sh`, `tg-notify-download.sh` and the 19 `*.bak*` files out of `/usr/local/bin` (the .bak files are NOT in git, so archived to `/var/backups/lazernet-retired-2026-12-11/`)
- `media-healer-control.sh` says Discord, not Telegram
- logrotate: `/etc/logrotate.d/bandcamp-watch` `su dallas media` → `su root syslog` (failed 12-01: dallas can't create files in /var/log; recurs monthly). The 11-29 failure was fail2ban not up yet after the power-cut boot: one-off.

Needs Dallas:
- certbot: Cloudflare token for oddfestwaxa80.com invalid ("9109 Invalid access token") since at least 11-25; cert valid to 2027-02-07. New token → `/etc/letsencrypt/` credentials file.
- NAS SSH is off (port 22 refused from core and model): DSM → Control Panel → Terminal & SNMP, if NAS-side logs are wanted.
- Optional: rotate Sonarr/Radarr/Lidarr API keys (they're in private git history). Every client that stores them (bot .env, Prowlarr, Bindery…) would need the new ones.

## Suggested order

1. ~~`lazernet-since`~~ done 12-11.
2. ~~`discord-dm`~~ done 12-11.
3. ~~`media-failed`~~ done 12-11.
4. ~~`plex-scan`~~, ~~`slsk-search`~~ done 12-11.
5. ~~`music-import`~~, ~~`takeout-fetch`~~ done 12-11. ~~`lazernet-why`~~, ~~`vpn-bypass`~~ done 12-11. Every gap on this list now has a command.
