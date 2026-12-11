"""slsk-search: grouping search answers into album folders, ranking, the pick prompt,
what gets enqueued, and the search wait loop. No slskd calls: the API is injected."""
import importlib.machinery
import importlib.util
from pathlib import Path

_path = str(Path(__file__).resolve().parent.parent / "scripts" / "slsk-search")
_loader = importlib.machinery.SourceFileLoader("slsk_search", _path)
ss = importlib.util.module_from_spec(importlib.util.spec_from_loader("slsk_search", _loader))
_loader.exec_module(ss)


def f(path, size=5_000_000, br=None, locked=False):
    d = {"filename": path, "size": size, "isLocked": locked}
    if br:
        d["bitRate"] = br
    return d


def resp(user, files, free=True, speed=2_000_000, queue=0):
    return {"username": user, "files": files, "hasFreeUploadSlot": free, "uploadSpeed": speed, "queueLength": queue}


ALBUM = "Music\\Hold Steady\\Separation Sunday (2005)"
FLAC = [f(f"{ALBUM}\\{i:02} Song.flac") for i in range(1, 12)]
MP3 = [f(f"music/hs/Separation Sunday/{i:02} Song.mp3", br=320) for i in range(1, 12)]


def test_groups_audio_by_user_and_dir_skipping_locked_and_non_audio():
    r = [resp("a", FLAC + [f(f"{ALBUM}\\cover.jpg"), f(f"{ALBUM}\\log.txt"), f(f"{ALBUM}\\12 Bonus.flac", locked=True)])]
    fs = ss.folders(r)
    assert len(fs) == 1
    v = fs[0]
    assert v["label"] == "Separation Sunday (2005)" and v["format"] == "FLAC" and len(v["files"]) == 11
    assert v["user"] == "a" and v["dir"] == ALBUM


def test_unix_separators_and_mp3_bitrate():
    v = ss.folders([resp("b", MP3)])[0]
    assert v["label"] == "Separation Sunday" and v["format"] == "MP3" and v["bitrate"] == 320


def test_disc_folders_show_album():
    assert ss.label("Music\\Band\\Big Album\\CD2") == "Big Album / CD2"
    assert ss.label("Music\\Band\\Big Album\\Disc 1") == "Big Album / Disc 1"
    assert ss.label("Music\\Band\\Discovery") == "Discovery"
    assert ss.label("") == "(top level)"


def test_format_filter():
    r = [resp("a", FLAC), resp("b", MP3)]
    assert [v["user"] for v in ss.folders(r, "flac")] == ["a"]
    assert [v["user"] for v in ss.folders(r, "mp3")] == ["b"]


def test_rank_free_slot_then_album_shape_then_quality():
    busy_flac = resp("busy", FLAC, free=False, queue=40)
    free_mp3 = resp("free", MP3)
    single = resp("single", [f(f"{ALBUM}\\01 Song.flac")])
    low = resp("low", [f(f"x\\Album\\{i} s.mp3", br=128) for i in range(10)])
    order = [v["user"] for v in ss.folders([busy_flac, single, low, free_mp3])]
    assert order == ["free", "low", "single", "busy"]
    flac_free = resp("flacfree", [f(f"y\\Album\\{i} s.flac") for i in range(10)])
    assert ss.folders([free_mp3, flac_free])[0]["user"] == "flacfree"


def test_choose_handles_tracks_bad_input_and_quit():
    fs = ss.folders([resp("a", FLAC), resp("b", MP3)])
    said = []
    answers = iter(["f 1", "9", "x", "2"])
    v = ss.choose(fs, 2, ask=lambda p: next(answers), say=said.append)
    assert v is fs[1]
    assert "01 Song.flac" in said[0] and said[1] == said[2] == "Not one of the choices."
    assert ss.choose(fs, 2, ask=lambda p: "q", say=said.append) is None
    assert ss.choose(fs, 2, ask=lambda p: (_ for _ in ()).throw(EOFError()), say=said.append) is None


def test_download_flow_enqueues_exact_files_only_on_yes():
    v = ss.folders([resp("peer one", FLAC)])[0]
    calls, said = [], []
    get = lambda m, p, body=None: calls.append((m, p, body))
    assert ss.download_flow(v, ask=lambda p: "n", say=said.append, get=get) == 1 and calls == []
    assert ss.download_flow(v, ask=lambda p: "y", say=said.append, get=get) == 0
    m, p, body = calls[0]
    assert m == "POST" and p == "/transfers/downloads/peer%20one"
    assert body == [{"filename": x["filename"], "size": x["size"]} for x in sorted(FLAC, key=lambda x: x["filename"])]
    assert any("Soulseek/Separation Sunday (2005)/" in s for s in said)


def test_run_search_waits_retries_empty_fetch_and_deletes():
    state = {"polls": 0, "fetches": 0}
    calls = []

    def get(m, p, body=None):
        calls.append((m, p))
        if m == "GET" and p.endswith("/responses"):
            state["fetches"] += 1
            return [] if state["fetches"] == 1 else [resp("a", FLAC)]
        if m == "GET":
            state["polls"] += 1
            return {"responseCount": 3, "isComplete": state["polls"] >= 2}
        return None

    r = ss.run_search("q", get=get, sleep=lambda s: None, say=lambda *a, **k: None)
    assert len(r) == 1 and state["fetches"] == 2
    assert calls[0][0] == "POST" and calls[-1][0] == "DELETE"


def test_run_search_stops_at_limit():
    calls = []

    def get(m, p, body=None):
        calls.append(m)
        return [] if p.endswith("/responses") else {"responseCount": 0, "isComplete": False}

    assert ss.run_search("q", get=get, sleep=lambda s: None, say=lambda *a, **k: None, limit_s=6) == []
    assert "PUT" in calls and calls[-1] == "DELETE"


def test_status_hides_finished_unless_all():
    users = [{"username": "u", "directories": [
        {"directory": "M\\A\\Done Album", "files": [{"state": "Completed, Succeeded", "size": 10, "bytesTransferred": 10}]},
        {"directory": "M\\A\\Live Album", "files": [
            {"state": "Completed, Succeeded", "size": 10, "bytesTransferred": 10},
            {"state": "Completed, Rejected", "size": 10, "bytesTransferred": 0},
            {"state": "InProgress", "size": 20, "bytesTransferred": 10}]}]}]
    lines = ss.status_lines(users)
    assert len(lines) == 1
    assert lines[0].startswith("Live Album  —  1/3 done, 1 failed 50%") and "InProgress" in lines[0]
    assert len(ss.status_lines(users, show_done=True)) == 2


def test_key_from_file(monkeypatch, tmp_path):
    monkeypatch.delenv("SLSKD_KEY", raising=False)
    p = tmp_path / ".env"
    p.write_text("X=1\nSLSKD_KEY='k1'\n")
    monkeypatch.setattr(ss, "ENV_FILE", str(p))
    assert ss.key() == "k1"
    monkeypatch.setenv("SLSKD_KEY", "k2")
    assert ss.key() == "k2"
