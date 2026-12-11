"""takeout-fetch: link fixing, resume safety (never restart over data, never append at the
wrong offset, never save a sign-in page), the per-part lock, rounds, cookies. No network."""
import fcntl
import importlib.machinery
import importlib.util
import io
import json
from pathlib import Path

import pytest

_path = str(Path(__file__).resolve().parent.parent / "scripts" / "takeout-fetch")
_loader = importlib.machinery.SourceFileLoader("takeout_fetch", _path)
tf = importlib.util.module_from_spec(importlib.util.spec_from_loader("takeout_fetch", _loader))
_loader.exec_module(tf)

BASE = "https://takeout-download.usercontent.google.com/download/takeout-20261209T224733Z-1-{:03d}.tgz?j=abc&i={}&user=9&authuser=0"


def test_fix_index_uses_part_number():
    u, changed = tf.fix_index(BASE.format(4, 0))
    assert changed and "i=3" in u and "j=abc" in u and "user=9" in u
    assert tf.fix_index(BASE.format(1, 0)) == (BASE.format(1, 0), False)


def test_parse_links_sorts_fixes_and_rejects_button_links():
    text = "\n".join([BASE.format(7, 0), BASE.format(2, 1), "https://example.com/x",
                      "https://takeout.google.com/takeout/download?j=abc&i=0", BASE.format(2, 1)])
    urls, notes = tf.parse_links(text)
    assert [tf.part_name(u) for u in urls] == ["takeout-20261209T224733Z-1-002.tgz", "takeout-20261209T224733Z-1-007.tgz"]
    assert "i=6" in urls[1]
    assert any("Download-button" in n for n in notes) and any("not a Takeout" in n for n in notes)
    assert any("007" in n and "fixed" in n for n in notes)


def test_content_range():
    assert tf.content_range("bytes 100-199/1000") == (100, 1000)
    assert tf.content_range("bytes */1000") == (None, 1000)
    assert tf.content_range(None) == (None, None)


def fake(status, body=b"", headers=None):
    def open_fn(url, start, jar):
        open_fn.starts.append(start)
        return tf.Resp(status, headers or {}, io.BytesIO(body))
    open_fn.starts = []
    return open_fn


GZ = b"\x1f\x8b" + b"z" * 98


def test_fresh_download_complete(tmp_path):
    p, totals = tmp_path / "t-1-001.tgz", {}
    r = tf.download_part("u", p, None, totals, fake(200, GZ, {"Content-Length": "100"}))
    assert "complete" in r and p.read_bytes() == GZ and totals == {"t-1-001.tgz": 100}
    # a second round doesn't even ask
    o = fake(500)
    assert tf.download_part("u", p, None, totals, o) == "t-1-001.tgz: complete" and o.starts == []


def test_resume_appends_at_exact_offset(tmp_path):
    p = tmp_path / "t-1-002.tgz"
    p.write_bytes(GZ[:40])
    o = fake(206, GZ[40:], {"Content-Range": "bytes 40-99/100"})
    r = tf.download_part("u", p, None, {}, o)
    assert o.starts == [40] and p.read_bytes() == GZ and "complete" in r


def test_resume_wrong_offset_or_200_never_touches_file(tmp_path):
    p = tmp_path / "t-1-003.tgz"
    p.write_bytes(GZ[:40])
    r = tf.download_part("u", p, None, {}, fake(206, GZ, {"Content-Range": "bytes 0-99/100"}))
    assert "not appending" in r and p.read_bytes() == GZ[:40]
    r = tf.download_part("u", p, None, {}, fake(200, GZ, {"Content-Length": "100"}))
    assert "not restarting" in r and p.read_bytes() == GZ[:40]


def test_sign_in_page_is_not_saved(tmp_path):
    p = tmp_path / "t-1-004.tgz"
    r = tf.download_part("u", p, None, {}, fake(200, b"<!DOCTYPE html><html>Sign in</html>"))
    assert "web page" in r and not p.exists()


def test_stale_cookies_and_416(tmp_path):
    p = tmp_path / "t-1-005.tgz"
    p.write_bytes(GZ)
    assert "cookies stale" in tf.download_part("u", p, None, {}, fake(400))
    totals = {}
    r = tf.download_part("u", p, None, totals, fake(416, b"", {"Content-Range": "bytes */100"}))
    assert r.endswith("complete") and totals["t-1-005.tgz"] == 100
    r = tf.download_part("u", p, None, {}, fake(416, b"", {"Content-Range": "bytes */500"}))
    assert "by hand" in r


def test_interrupted_stream_keeps_partial(tmp_path):
    class Breaks(io.BytesIO):
        def read(self, n):
            if self.tell() >= 50:
                raise TimeoutError()
            return super().read(min(n, 50))
    p = tmp_path / "t-1-006.tgz"
    r = tf.download_part("u", p, None, {}, lambda u, s, j: tf.Resp(200, {"Content-Length": "100"}, Breaks(GZ)))
    assert "next round resumes" in r and p.stat().st_size == 50


def test_lock_prevents_two_downloads_of_one_part(tmp_path):
    p = tmp_path / "t-1-007.tgz"
    held = open(tmp_path / ".t-1-007.tgz.lock", "w")
    fcntl.flock(held, fcntl.LOCK_EX)
    o = fake(200, GZ)
    assert "already downloading" in tf.download_part("u", p, None, {}, o) and o.starts == []
    held.close()


@pytest.fixture
def state(tmp_path, monkeypatch):
    monkeypatch.setattr(tf, "STATE_DIR", tmp_path / "st")
    monkeypatch.setattr(tf, "LINKS", tmp_path / "st" / "links.json")
    urls = [BASE.format(n, n - 1) for n in (1, 2)]
    tf.save_links(urls, tmp_path / "dest")
    return tf.load()


def test_save_links_is_private(state):
    assert oct(tf.LINKS.stat().st_mode & 0o777) == "0o600"
    assert oct(tf.LINKS.parent.stat().st_mode & 0o777) == "0o700"


def test_round_then_status(state, tmp_path):
    def open_fn(url, start, jar):
        if "-001" in url:
            return tf.Resp(200, {"Content-Length": "100"}, io.BytesIO(GZ))
        return tf.Resp(400, {}, io.BytesIO(b""))
    res = tf.run_round(state, None, open_fn, say=lambda *a: None, tick=0)
    assert "complete" in res[0] and "cookies stale" in res[1]
    rows = tf.status_rows(tf.load())
    assert [r[3] for r in rows] == [True, False]
    assert "1/2 parts complete" in tf.status_text(tf.load())


def write_cookies(p, header=True):
    line = ".google.com\tTRUE\t/\tTRUE\t2000000000\tSID\tsecret\n"
    p.write_text(("# Netscape HTTP Cookie File\n" if header else "") + line)
    return p


def test_one_round_deletes_cookies_and_exit_codes(state, tmp_path):
    c = write_cookies(tmp_path / "takeout-cookies.txt", header=False)
    ok = lambda u, s, j: tf.Resp(200, {"Content-Length": "100"}, io.BytesIO(GZ))
    assert tf.one_round(state, c, say=lambda *a: None, open_fn=ok) == 0
    assert not c.exists()
    st = tf.load()
    for r in tf.status_rows(st):
        (Path(st["dest"]) / r[0]).unlink()
    st["totals"] = {}
    c = write_cookies(tmp_path / "takeout-cookies.txt")
    stale = lambda u, s, j: tf.Resp(403, {}, io.BytesIO(b""))
    assert tf.one_round(st, c, say=lambda *a: None, open_fn=stale) == 2 and not c.exists()


def test_bad_cookie_file_is_still_deleted(state, tmp_path):
    c = tmp_path / "cookies.txt"
    c.write_text("garbage\n")
    said = []
    assert tf.one_round(state, c, say=said.append) == 2 and not c.exists()
    assert "Can't read" in said[0]


def test_cmd_links_from_paste(state, tmp_path, monkeypatch):
    said = []
    rc = tf.cmd_links(["-", "--dest", str(tmp_path / "d2")], say=said.append,
                      read_stdin=lambda: BASE.format(4, 0) + "\n" + BASE.format(3, 2))
    st = tf.load()
    assert rc == 0 and st["dest"] == str(tmp_path / "d2") and "i=3" in st["urls"][1]
    assert tf.cmd_links(["-"], say=said.append, read_stdin=lambda: "nothing here") == 2


def test_verify_only_complete_parts(state):
    st = tf.load()
    dest = Path(st["dest"])
    dest.mkdir(parents=True)
    (dest / tf.part_name(st["urls"][0])).write_bytes(GZ)
    st["totals"][tf.part_name(st["urls"][0])] = 100
    ran = []

    class R:
        returncode, stderr = 0, ""
    said = []
    assert tf.verify(st, said.append, run=lambda cmd, **k: ran.append(cmd) or R()) == 2   # part 2 incomplete
    assert len(ran) == 1 and ran[0][0] == "gzip"
