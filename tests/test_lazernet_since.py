"""lazernet-since: the pure parts (time parsing, journal/healer/history/DM summaries).
Run: /opt/lazernet/discord/venv/bin/python -m pytest tests/"""
import importlib.machinery
import importlib.util
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

_path = str(Path(__file__).resolve().parent.parent / "scripts" / "lazernet-since")
_loader = importlib.machinery.SourceFileLoader("lazernet_since", _path)
ls = importlib.util.module_from_spec(importlib.util.spec_from_loader("lazernet_since", _loader))
_loader.exec_module(ls)

CST = timezone(timedelta(hours=-6))
NOW = datetime(2026, 12, 11, 15, 30, tzinfo=CST)          # a Friday


@pytest.mark.parametrize("text,expected", [
    ("12h", NOW - timedelta(hours=12)),
    ("3d", NOW - timedelta(days=3)),
    ("2w", NOW - timedelta(weeks=2)),
    ("today", datetime(2026, 12, 11, tzinfo=CST)),
    ("yesterday", datetime(2026, 12, 10, tzinfo=CST)),
    ("tuesday", datetime(2026, 12, 8, tzinfo=CST)),
    ("fri", datetime(2026, 12, 4, tzinfo=CST)),               # today's weekday = a week ago
    ("2026-12-08", datetime(2026, 12, 8, tzinfo=CST)),
    ("2026-12-08 14:00", datetime(2026, 12, 8, 14, tzinfo=CST)),
])
def test_parse_since(text, expected):
    assert ls.parse_since(text, NOW) == expected


def test_parse_since_rejects_nonsense():
    with pytest.raises(ValueError, match="use 12h"):
        ls.parse_since("whenever", NOW)


def test_utc_handles_nanoseconds_and_z():
    assert ls._utc("2026-12-05T13:22:16.961221306Z") == datetime(2026, 12, 5, 13, 22, 16, 961221, tzinfo=timezone.utc)


def test_jobs_counts_own_units_and_every_failure():
    entries = [
        {"UNIT": "setlist-sync.service", "MESSAGE": "setlist-sync.service: Deactivated successfully."},
        {"UNIT": "setlist-sync.service", "MESSAGE": "setlist-sync.service: Deactivated successfully."},
        {"UNIT": "man-db.service", "MESSAGE": "man-db.service: Deactivated successfully."},
        {"UNIT": "certbot.service", "MESSAGE": "certbot.service: Failed with result 'exit-code'."},
        {"UNIT": "certbot.service", "MESSAGE": "Failed to start certbot.service - Certbot."},
        {"MESSAGE": "no unit"},
    ]
    ok, failed = ls.summarize_jobs(entries, {"setlist-sync.service", "certbot.service"})
    assert ok == {"setlist-sync.service": 2}                 # man-db isn't ours
    assert len(failed["certbot.service"]) == 2


def test_healer_findings_dedupe_and_would_is_not_an_action():
    lines = [
        "[2026-12-09 15:41:05] [FINDING] stuck_aging            WARNING  STUCK: lidarr importfailed for 3h"
        " 'KRS One' | action: REPORT ONLY (needs a human)",
        "[2026-12-09 16:41:05] [FINDING] stuck_aging            WARNING  STUCK: lidarr importfailed for 4h"
        " 'KRS One' | action: REPORT ONLY (needs a human)",
        "[x] [FINDING] import_blocked         WARNING  sonarr import blocked: GOT.S06E01 (2 episode rows, 1 download)"
        " | action: would force-import via manual-import command",
        "[x] [FINDING] import_blocked         WARNING  sonarr import blocked: GOT.S06E02 (2 episode rows, 1 download)"
        " | action: force-imported via manual-import command",
        "[x] [INFO] recycle_bin OK fine",
    ]
    found, acted = ls.summarize_healer(lines)
    assert found[("stuck_aging", "WARNING", "KRS One")] == 2
    assert ("import_blocked", "WARNING", "sonarr import blocked: GOT.S06E01") in found
    assert list(acted) == [("import_blocked", "sonarr import blocked: GOT.S06E02", "force-imported via manual-import command")]


def test_media_lines_per_app():
    sonarr = [{"eventType": "downloadFolderImported", "series": {"title": "Severance"},
               "episode": {"seasonNumber": 2, "episodeNumber": n}} for n in (1, 2, 2)]
    assert ls.media_lines("sonarr", sonarr) == (["Severance (2 episodes)"], [])
    lidarr = [{"eventType": "downloadImported", "artist": {"artistName": "Spoon"}, "album": {"title": "Gimme Fiction"}},
              {"eventType": "downloadFailed", "artist": {"artistName": "Spoon"}, "album": {"title": "Kill the Moonlight"}},
              {"eventType": "downloadFailed", "artist": {"artistName": "Spoon"}, "album": {"title": "Kill the Moonlight"}},
              {"eventType": "trackFileImported", "artist": {"artistName": "Spoon"}, "album": {"title": "Gimme Fiction"}}]
    assert ls.media_lines("lidarr", lidarr) == (["Spoon — Gimme Fiction"], ["Spoon — Kill the Moonlight ×2"])
    books = [{"eventType": "bookImported", "book": {"title": "Dune", "authorName": "Frank Herbert"}}]
    assert ls.media_lines("bindery", books) == (["Dune — Frank Herbert"], [])


def _msg(minute, author, text):
    return {"timestamp": f"2026-12-11T16:{minute:02d}:00+00:00", "author": {"id": author}, "content": text}


def test_dms_skip_replies_and_group_alerts():
    msgs = [
        _msg(0, "bot", "🎉 **Download complete**\n**File:** `Ramones`"),
        _msg(1, "bot", "🎉 **Download complete**\n**File:** `Ramones`"),
        _msg(10, "dallas", "severance"),
        _msg(11, "bot", "Results for **severance**:"),               # a reply: skipped
        _msg(30, "bot", "📷 immich: 968 missing originals are back."),
    ]
    out = ls.summarize_dms(msgs, "bot")
    assert [(f, n) for f, n, _ in out] == [("🎉 Download complete · File: Ramones", 2),
                                            ("📷 immich: 968 missing originals are back.", 1)]


def test_user_units_count_too():
    entries = [{"USER_UNIT": "disk-watch.service", "MESSAGE": "disk-watch.service: Failed with result 'exit-code'."},
               {"USER_UNIT": "media-failed-watch.service", "MESSAGE": "Finished media-failed-watch.service - x."},
               {"USER_UNIT": "xdg-desktop-portal.service", "MESSAGE": "Failed to start xdg-desktop-portal.service"},
               {"UNIT": "setlist-sync.service", "MESSAGE": "setlist-sync.service: Deactivated successfully."},
               {"UNIT": "setlist-sync.service", "MESSAGE": "Finished setlist-sync.service - Setlist."}]
    ok, failed = ls.summarize_jobs(entries, {"media-failed-watch.service", "setlist-sync.service"})
    assert ok == {"media-failed-watch.service": 1, "setlist-sync.service": 1}     # not double-counted
    assert set(failed) == {"disk-watch.service"}                                  # portal is noise
