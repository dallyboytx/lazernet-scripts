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


def test_no_grab_record_is_flagged_not_claimed_as_blocklisted():
    it = mf.Item("sonarr", "d", "failed", "The Agency (2024) (10 episodes)", "X", 
                 "Aborted · Download wasn't grabbed by sonarr, skipping", [1], [2])
    assert it.unblockable and "can't blocklist" in mf.line(1, it).replace("\n", " ")
    said = []
    mf.apply([it], {0: "b"}, say=said.append, remove_fn=lambda *a, **k: None, search_fn=lambda *a: None)
    assert "not blocklisted" in said[0]


# ── --watch ───────────────────────────────────────────────────────────────────
def drow(rid, did, sizeleft, title="Big Album"):
    return dict(lrow(rid, did, 7, title, status="downloading", state="downloading", tstatus="ok"), sizeleft=sizeleft)


def test_no_progress_for_6h_becomes_stuck_and_progress_resets_the_clock():
    state = {}
    rows = [drow(1, "dl", 500)]
    assert mf.stuck_items(mf.progress_rows("lidarr", rows, NOW), state, NOW) == []
    later = NOW + timedelta(hours=7)
    (it,) = mf.stuck_items(mf.progress_rows("lidarr", rows, later), state, later)
    assert it.kind == "stuck" and it.suggestion == "b" and "no progress for 7h" in it.why and it.search_ids == [7]
    moved = [drow(1, "dl", 400)]
    assert mf.stuck_items(mf.progress_rows("lidarr", moved, later), state, later) == []


def _failed_item(did="a", ref=("tv", 430769)):
    return mf.Item("sonarr", did, "failed", "The Agency (2024) (10 episodes)", "X", "Aborted", [1], [2], ref)


def test_alert_once_per_download_and_names_who_is_waiting():
    state = {}
    waiting = {("tv", 430769): ["Sabrina (6d)"]}
    alert, remind = mf.plan_alerts([_failed_item()], state, NOW, waiting)
    assert "The Agency (2024)" in alert and "Sabrina (6d) waiting" in alert and remind is None
    mf.mark_sent(state, True, False, NOW)
    assert mf.plan_alerts([_failed_item()], state, NOW + timedelta(minutes=30), waiting)[0] is None


def test_failed_send_is_retried_next_run():
    state = {}
    mf.plan_alerts([_failed_item()], state, NOW, {})
    mf.mark_sent(state, False, False, NOW)
    assert mf.plan_alerts([_failed_item()], state, NOW, {})[0] is not None


def test_stale_and_young_never_alert_and_fixed_items_are_forgotten():
    state = {}
    quiet = [mf.Item("lidarr", "s", "stale", "S", "S", ""), mf.Item("lidarr", "y", "young", "Y", "Y", "")]
    assert mf.plan_alerts(quiet, state, NOW, {}) == (None, None)
    mf.plan_alerts([_failed_item()], state, NOW, {})
    mf.mark_sent(state, True, False, NOW)
    mf.plan_alerts([], state, NOW, {})
    assert state["open"] == {}


def test_daily_reminder_after_a_day_once_per_day():
    state = {}
    mf.plan_alerts([_failed_item()], state, NOW, {})
    mf.mark_sent(state, True, False, NOW)
    next_day = (NOW + timedelta(days=2)).astimezone().replace(hour=10)
    _, remind = mf.plan_alerts([_failed_item()], state, next_day, {})
    assert remind and remind.startswith("🔁 Still open: 1 download problem (oldest 1d)")
    mf.mark_sent(state, False, True, next_day)
    assert mf.plan_alerts([_failed_item()], state, next_day + timedelta(hours=1), {})[1] is None


def test_waiting_people_from_pending_requests():
    pending = {"tv:430769:1:1": {"type": "tv", "item_id": 430769, "requesters": [8],
                                 "requested_at": (datetime.now(timezone.utc) - timedelta(days=6)).isoformat()},
               "book:x": {"type": "book", "item_id": "x", "requesters": [8]},
               "movie:1": {"type": "movie", "item_id": 1, "requesters": [9], "ready": {}}}
    assert mf.waiting_people(pending, {"8": "Sabrina"}) == {("tv", 430769): ["Sabrina (6d)"]}


def test_unreadable_app_dms_once_then_once_when_back(tmp_path):
    sent, path = [], tmp_path / "s.json"
    send = lambda t: sent.append(t) or True        # noqa: E731
    assert mf.watch_reachability(["lidarr"], send, path) is False
    assert mf.watch_reachability(["lidarr"], send, path) is False
    assert mf.watch_reachability([], send, path) is True
    assert len(sent) == 2 and "can't read lidarr" in sent[0] and "again" in sent[1]


def test_watch_end_to_end_with_fake_queue(tmp_path, monkeypatch):
    monkeypatch.setattr(mf, "PENDING_FILE", tmp_path / "none.json")
    monkeypatch.setattr(mf, "PEOPLE_FILE", tmp_path / "none2.json")
    sent, path = [], tmp_path / "s.json"
    rows = {"lidarr": [lrow(1, "x", 5, "Refused", status="warning", state="downloading", tstatus="ok",
                            err="2 files downloaded, 10 failed")]}
    assert mf.watch(rows, NOW, send=lambda t: sent.append(t) or True, state_path=path) == 0
    assert mf.watch(rows, NOW, send=lambda t: sent.append(t) or True, state_path=path) == 0
    assert len(sent) == 1 and "Band — Refused — failed" in sent[0]


# ── slskd login check (--watch) ─────────────────────────────────────────────────
class FakeSlskd:
    def __init__(self, states, put_fails=False):
        self.states, self.puts, self.put_fails = list(states), 0, put_fails

    def __call__(self, method, path):
        if method == "PUT":
            self.puts += 1
            if self.put_fails:
                raise OSError("nope")
            return None
        st = self.states.pop(0) if len(self.states) > 1 else self.states[0]
        if st == "down":
            raise OSError("connection refused")
        return {"isLoggedIn": st == "Connected, LoggedIn", "state": st}


def test_slskd_logged_in_is_silent(tmp_path):
    sent = []
    assert mf.slskd_check(send=sent.append, call=FakeSlskd(["Connected, LoggedIn"]), sleep=lambda s: None,
                          state_path=tmp_path / "s.json")
    assert sent == []


def test_slskd_stuck_gets_reconnected_and_reported(tmp_path):
    sent, fake = [], FakeSlskd(["Disconnecting", "Disconnecting", "Connected, LoggedIn"])
    assert mf.slskd_check(send=lambda t: sent.append(t) or True, call=fake, sleep=lambda s: None,
                          state_path=tmp_path / "s.json")
    assert fake.puts == 1 and len(sent) == 1 and "reconnected" in sent[0] and "Disconnecting" in sent[0]


def test_slskd_down_dms_once_then_back(tmp_path):
    p, sent = tmp_path / "s.json", []
    send = lambda t: sent.append(t) or True
    for _ in range(3):
        assert not mf.slskd_check(send=send, call=FakeSlskd(["Disconnecting"]), sleep=lambda s: None, state_path=p)
    assert len(sent) == 1 and "reconnecting didn't work" in sent[0]
    assert mf.slskd_check(send=send, call=FakeSlskd(["Connected, LoggedIn"]), sleep=lambda s: None, state_path=p)
    assert len(sent) == 2 and sent[1].startswith("✅")
    assert mf.slskd_check(send=send, call=FakeSlskd(["Connected, LoggedIn"]), sleep=lambda s: None, state_path=p)
    assert len(sent) == 2


def test_slskd_unreachable_and_failed_send_retries(tmp_path):
    p, sent = tmp_path / "s.json", []
    assert not mf.slskd_check(send=lambda t: False, call=FakeSlskd(["down"], put_fails=True),
                              sleep=lambda s: None, state_path=p)
    # the DM didn't go out, so the next run tries again
    assert not mf.slskd_check(send=lambda t: sent.append(t) or True, call=FakeSlskd(["down"], put_fails=True),
                              sleep=lambda s: None, state_path=p)
    assert len(sent) == 1 and "unreachable" in sent[0]
