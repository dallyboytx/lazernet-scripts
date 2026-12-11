"""plex-scan: turning arguments into which library/folder gets scanned. No Plex calls."""
import importlib.machinery
import importlib.util
from pathlib import Path

import pytest

_path = str(Path(__file__).resolve().parent.parent / "scripts" / "plex-scan")
_loader = importlib.machinery.SourceFileLoader("plex_scan", _path)
ps = importlib.util.module_from_spec(importlib.util.spec_from_loader("plex_scan", _loader))
_loader.exec_module(ps)


@pytest.fixture
def lib(tmp_path):
    tv, mv, au, rec = (tmp_path / n for n in ("TV", "Movies", "Audio", "Records"))
    for d in (tv / "The Agency (2024)", tv / "The Bear", tv / "Severance", mv / "Heat (1995)", au, rec / "Top Fives"):
        d.mkdir(parents=True)
    (tv / "the agency notes.txt").write_text("not a folder")
    secs = [{"key": "3", "type": "show", "title": "TV", "paths": [str(tv)], "refreshing": False},
            {"key": "1", "type": "movie", "title": "Movies", "paths": [str(mv)], "refreshing": False},
            {"key": "2", "type": "artist", "title": "Music", "paths": [str(au), str(rec)], "refreshing": False}]
    return tmp_path, secs


def keys(todo):
    return [(s["key"], p and Path(p).name) for s, p in todo]


def test_aliases_and_all(lib):
    _, secs = lib
    assert keys(ps.plan(["tv"], secs)) == [("3", None)]
    assert keys(ps.plan(["Movies"], secs)) == [("1", None)]
    assert keys(ps.plan(["music"], secs)) == [("2", None)]
    assert keys(ps.plan(["all"], secs)) == [("3", None), ("1", None), ("2", None)]
    assert ps.plan([], secs) == []


def test_folder_words_match_case_insensitive_dirs_only(lib):
    _, secs = lib
    assert keys(ps.plan(["tv", "the", "AGENCY"], secs)) == [("3", "The Agency (2024)")]
    assert keys(ps.plan(["music", "top", "fives"], secs)) == [("2", "Top Fives")]


def test_folder_words_no_match_and_too_many(lib):
    _, secs = lib
    with pytest.raises(ValueError, match="no folder matching"):
        ps.plan(["tv", "succession"], secs)
    assert len(ps.plan(["tv", "e"], secs)) == 3   # 3 hits is fine
    tv = Path(secs[0]["paths"][0])
    for i in range(3):
        (tv / f"Extra {i}").mkdir()
    with pytest.raises(ValueError, match="6 folders match"):
        ps.plan(["tv", "e"], secs)


def test_unknown_library(lib):
    _, secs = lib
    with pytest.raises(ValueError, match="no library called 'books'"):
        ps.plan(["books"], secs)


def test_path_picks_section(lib):
    root, secs = lib
    assert keys(ps.plan([str(root / "TV" / "The Bear")], secs)) == [("3", "The Bear")]
    assert keys(ps.plan([str(root / "Records" / "Top Fives")], secs)) == [("2", "Top Fives")]
    with pytest.raises(ValueError, match="isn't inside"):
        ps.plan([str(root)], secs)
    with pytest.raises(ValueError, match="one path"):
        ps.plan([str(root / "TV"), "extra"], secs)


def test_token_from_env_wins(monkeypatch):
    monkeypatch.setenv("PLEX_TOKEN", "abc")
    assert ps.token() == "abc"


def test_token_from_file(monkeypatch, tmp_path):
    monkeypatch.delenv("PLEX_TOKEN", raising=False)
    f = tmp_path / "s.env"
    f.write_text('OTHER=1\nPLEX_TOKEN="xyz"\n')
    monkeypatch.setattr(ps, "SECRETS", str(f))
    assert ps.token() == "xyz"
    f.write_text("OTHER=1\n")
    with pytest.raises(ps.PlexError, match="no PLEX_TOKEN"):
        ps.token()


def test_sections_parse():
    fake = {"Directory": [{"key": "3", "type": "show", "title": "TV", "Location": [{"path": "/m/TV"}], "refreshing": 1}]}
    assert ps.sections(get=lambda p: fake) == [
        {"key": "3", "type": "show", "title": "TV", "paths": ["/m/TV"], "refreshing": True}]
