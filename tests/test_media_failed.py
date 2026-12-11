"""media-failed: classification, grouping by downloadId, choosing, and exactly what gets
removed/searched. No API calls: remove/search are injected."""
import importlib.machinery
import importlib.util
from datetime import datetime, timedelta, timezone
from pathlib import Path

_path = str(Path(__file__).resolve().parent.parent / "scripts" / "media-failed")
_loader = importlib.machinery.SourceFileLoader("media_failed", _path)
mf = importlib.util.module_from_spec(importlib.util.spec_from_loader("media_failed", _loader))
_loader.exec_module(mf)

NOW = datetime(2026, 12, 11, 18, tzinfo=timezone.utc)


def lrow(rid, did, album_id, title, have=0, want=10, status="completed", state="importFailed", err="", added=None,
         tstatus="warning"):
    return {"id": rid, "downloadId": did, "albumId": album_id, "title": f"Band - {title}", "status": status,
            "trackedDownloadStatus": tstatus, "trackedDownloadState": state, "errorMessage": err,
            "trackFileCount": want, "trackHasFileCount": have,
            "artist": {"artistName": "Band"}, "album": {"title": title},
            "added": (added or NOW - timedelta(days=3)).isoformat()}


def test_classify_kinds():
    assert mf.classify("lidarr", lrow(1, "d", 1, "A", have=10), NOW) == "stale"
    assert mf.classify("lidarr", lrow(1, "d", 1, "A"), NOW) == "import"
    assert mf.classify("lidarr", lrow(1, "d", 1, "A", status="warning", state="downloading", tstatus="ok",
                                      err="2 files downloaded, 10 failed"), NOW) == "failed"
    stalled = dict(status="warning", state="downloading", tstatus="ok", err="The download is stalled with no connections")
    assert mf.classify("lidarr", lrow(1, "d", 1, "A", **stalled), NOW) == "failed"
    assert mf.classify("lidarr", lrow(1, "d", 1, "A", added=NOW - timedelta(hours=2), **stalled), NOW) == "young"
    healthy = lrow(1, "d", 1, "A", status="downloading", state="downloading", tstatus="ok")
    assert mf.classify("lidarr", healthy, NOW) is None
    assert mf.classify("lidarr", lrow(1, "d", 1, "A", state="importPending"), NOW) is None


def test_sonarr_season_pack_is_one_item_and_sonarr_stale_uses_episode_file():
    rows = [{"id": i, "downloadId": "pack", "episodeId": 100 + i, "title": "Show.S01", "status": "failed",
             "trackedDownloadStatus": "warning", "trackedDownloadState": "downloading", "errorMessage": "Aborted",
             "series": {"title": "Show"}, "episode": {"seasonNumber": 1, "episodeNumber": i}} for i in (1, 2, 3)]
    items = mf.group("sonarr", rows, NOW)
    assert len(items) == 1 and items[0].name == "Show (3 episodes)" and items[0].kind == "failed"
    assert items[0].row_ids == [1, 2, 3] and items[0].search_ids == [101, 102, 103]
    assert mf.classify("sonarr", dict(rows[0], episodeHasFile=True), NOW) == "stale"


def test_one_download_mapped_to_a_complete_and_a_missing_album_only_searches_the_missing_one():
    rows = [lrow(1, "dl", 21894, "Say It Like You Mean It", have=13, want=13), lrow(2, "dl", 21895, "Self Titled")]
    (it,) = mf.group("lidarr", rows, NOW)
    assert it.kind == "import" and it.row_ids == [1, 2] and it.search_ids == [21895]
    assert it.name == "Band — Say It Like You Mean It (+1 more: Self Titled)"


def test_unmatched_release_is_named_by_its_title_and_why_drops_the_title():
    row = lrow(1, "x", None, "?", state="importFailed")
    row.update(album=None, title="Boogie.Down.Live", statusMessages=[{"title": "Boogie.Down.Live",
                                                                       "messages": ["Album match is not close enough"]}])
    (it,) = mf.group("lidarr", [row], NOW)
    assert it.name == "Boogie.Down.Live" and it.why == "Album match is not close enough" and it.search_ids == []


def _items():
    return [mf.Item("lidarr", "a", "failed", "A", "A", "", [1], [11]),
            mf.Item("lidarr", "b", "stale", "B", "B", "", [2], []),
            mf.Item("lidarr", "c", "import", "C", "C", "", [3], [33]),
            mf.Item("sonarr", "d", "failed", "D", "D", "", [4, 5], [44, 45])]


def test_choose_enter_takes_suggestion_and_a_applies_the_rest():
    answers = iter(["", "a"])
    chosen = mf.choose(_items(), ask=lambda _: next(answers), say=lambda *_: None)
    assert chosen == {0: "b", 1: "r", 2: "s", 3: "b"}


def test_choose_q_stops_and_bad_input_reprompts():
    answers = iter(["zz", "s", "q"])
    assert mf.choose(_items(), ask=lambda _: next(answers), say=lambda *_: None) == {0: "s"}


def test_apply_removes_with_the_right_flags_and_batches_one_search_per_app():
    removed, searched = [], []
    fails = mf.apply(_items(), {0: "b", 1: "r", 2: "s", 3: "b"}, say=lambda *_: None,
                     remove_fn=lambda app, ids, blocklist, from_client: removed.append((app, ids, blocklist, from_client)),
                     search_fn=lambda app, ids: searched.append((app, ids)))
    assert fails == 0
    assert removed == [("lidarr", [1], True, True), ("lidarr", [2], False, False), ("sonarr", [4, 5], True, True)]
    assert searched == [("lidarr", [11]), ("sonarr", [44, 45])]


def test_apply_counts_failures_and_still_does_the_rest():
    def boom(app, ids, blocklist, from_client):
        if ids == [1]:
            raise RuntimeError("409")
    searched = []
    fails = mf.apply(_items(), {0: "b", 3: "b"}, say=lambda *_: None, remove_fn=boom,
                     search_fn=lambda app, ids: searched.append((app, ids)))
    assert fails == 1 and searched == [("sonarr", [44, 45])]     # the failed removal isn't searched
