"""music-import: folder-name parsing, artist matching, album discovery, the plan, and the
copy/move into Records. Tags and Plex are injected; nothing outside tmp_path is touched."""
import importlib.machinery
import importlib.util
import stat
from pathlib import Path

import pytest

_path = str(Path(__file__).resolve().parent.parent / "scripts" / "music-import")
_loader = importlib.machinery.SourceFileLoader("music_import", _path)
mi = importlib.util.module_from_spec(importlib.util.spec_from_loader("music_import", _loader))
_loader.exec_module(mi)

HS = "The Hold Steady"


@pytest.mark.parametrize("folder,name,date,live", [
    ("ths2006-04-29 Tufts University - Medford, MA [FLAC]", "2006-04-29 Tufts University, Medford, MA", "2006-04-29", True),
    ("The Hold Steady - 2005.03.18 - Emo's (SXSW), Austin, TX (SBD)", "2005-03-18 Emo's (SXSW), Austin, TX", "2005-03-18", True),
    ("Hold Steady 7-17-05 Intonation Festival Chicago IL", "2005-07-17 Intonation Festival Chicago IL", "2005-07-17", True),
    ("hold steady 20070512 Live at First Avenue", "2007-05-12 at First Avenue", "2007-05-12", True),
    ("The Hold Steady - B-Sides (2004) [MP3 320]", "B-Sides", "2004", False),
    ("Live in Chicago 2009", "2009 in Chicago", "2009", True),
])
def test_guess_album_from_folder(folder, name, date, live):
    assert mi.guess_album(folder, HS, None, None) == (name, date, live)


def test_guess_album_prefers_tag_album_for_studio_and_force_flags():
    assert mi.guess_album("hs_bsides_rip", HS, "Lost Songs", None) == ("Lost Songs", None, False)
    assert mi.guess_album("2006-04-29 Tufts", HS, None, False)[2] is False
    assert mi.guess_album("Odds and Sods", HS, None, True) == ("Odds and Sods", None, True)


def test_parse_date_rejects_impossible():
    assert mi.parse_date("13-45-2006 thing")[0] == "2006"   # no full date; the year still counts
    assert mi.parse_date("track 1999 remaster")[0] == "1999"


def test_norm_and_match_artist():
    known = ["The Hold Steady", "Simon & Garfunkel", "Hüsker Dü"]
    assert mi.match_artist("hold steady", known) == "The Hold Steady"
    assert mi.match_artist("Simon and Garfunkel", known) == "Simon & Garfunkel"
    assert mi.match_artist("husker du", known) == "Hüsker Dü"
    assert mi.match_artist(" Top Fives ", known) == "Top Fives"


@pytest.mark.parametrize("fn,title,no", [
    ("01 - Banging Camp.mp3", "Banging Camp", 1),
    ("The Hold Steady - 03 - Massive Nights.flac", "Massive Nights", None),
    ("ths2006-04-29d1t07.flac", "ths2006-04-29d1t07", None),
    ("d2t04 Stuck Between Stations.flac", "Stuck Between Stations", 4),
    ("1-12 Killer Parties.mp3", "Killer Parties", 12),
    ("hold_steady_-_chips_ahoy.mp3", "chips ahoy", None),
])
def test_clean_title_and_track_no(fn, title, no):
    assert mi.clean_title(fn, HS) == title
    assert mi.track_no(fn) == no


def test_safe_names():
    assert mi.safe("AC/DC: Live?") == "AC - DC - Live"
    assert mi.safe("  ...  ") == "Untitled"


def touch(p: Path, size=10):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"x" * size)
    return p


def test_find_albums_single_discs_and_batch(tmp_path):
    one = tmp_path / "one"
    touch(one / "01 a.mp3")
    touch(one / "cover.jpg")
    touch(one / "notes.txt")
    [a] = mi.find_albums(one)
    assert a.src == one and [len(f) for _, f in a.discs] == [1] and [p.name for p in a.art] == ["cover.jpg"]

    box = tmp_path / "box"
    touch(box / "CD1" / "01 a.flac")
    touch(box / "CD2" / "01 b.flac")
    [b] = mi.find_albums(box)
    assert [d for d, _ in b.discs] == ["Disc 1", "Disc 2"]

    shows = tmp_path / "shows"
    touch(shows / "2006-04-29 Tufts" / "01 a.mp3")
    touch(shows / "2007-01-01 Somewhere" / "Disc 1" / "01 a.mp3")
    touch(shows / "Artist" / "Album X" / "01 a.mp3")
    assert [x.src.name for x in mi.find_albums(shows)] == ["2006-04-29 Tufts", "2007-01-01 Somewhere", "Album X"]
    assert mi.find_albums(tmp_path / "one" ) and not mi.find_albums(touch(tmp_path / "e" / "x.txt").parent)


def fake_tags(table):
    return lambda p: table.get(p.name, {})


def test_plan_orders_by_tag_then_filename_and_numbers_n_of_t(tmp_path):
    d = tmp_path / "2006-04-29 Tufts"
    for n in ("b.mp3", "a.mp3", "03 c.mp3"):
        touch(d / n)
    [a] = mi.find_albums(d)
    a.name, a.date = "2006-04-29 Tufts", "2006-04-29"
    tags = fake_tags({"b.mp3": {"tracknumber": "1/3", "title": "First", "artist": "Guest"},
                      "a.mp3": {"tracknumber": "2"}})
    t = mi.plan_tracks(a, HS, tags)
    assert [x["dst"] for x in t] == ["01 - First.mp3", "02 - a.mp3", "03 - c.mp3"]
    assert t[0]["tags"] == {"album": "2006-04-29 Tufts", "albumartist": HS, "title": "First",
                            "tracknumber": "1/3", "date": "2006-04-29"}
    assert t[1]["tags"]["artist"] == HS


def test_plan_multi_disc_keeps_disc_folders(tmp_path):
    touch(tmp_path / "x" / "CD1" / "01 a.flac")
    touch(tmp_path / "x" / "CD2" / "01 b.flac")
    [a] = mi.find_albums(tmp_path / "x")
    a.name = "Box"
    t = mi.plan_tracks(a, HS, fake_tags({}))
    assert [x["dst"] for x in t] == ["Disc 1/01 - a.flac", "Disc 2/01 - b.flac"]
    assert [x["tags"]["discnumber"] for x in t] == ["1/2", "2/2"]


@pytest.fixture
def lib(tmp_path, monkeypatch):
    rec, aud = tmp_path / "Records", tmp_path / "Audio"
    (rec / HS).mkdir(parents=True)
    (aud / "Lucero").mkdir(parents=True)
    monkeypatch.setattr(mi, "RECORDS", rec)
    monkeypatch.setattr(mi, "AUDIO", aud)
    return rec


def run(argv, answers=(), tags=None, plex_ok=True):
    said, written, plexed = [], [], []
    it = iter(answers)
    rc = mi.main(argv, ask=lambda p: next(it), say=said.append, tags_of=fake_tags(tags or {}),
                 write=lambda p, t: written.append((p.name, t)),
                 plex=lambda done, say: plexed.extend(done) or plex_ok)
    return rc, said, written, plexed


def test_import_copy_live_show_end_to_end(lib, tmp_path):
    src = tmp_path / "dl" / "ths2006-04-29 Tufts University - Medford, MA"
    touch(src / "02 Hornets.mp3", 20)
    touch(src / "01 Banging Camp.mp3", 30)
    touch(src / "folder.jpg")
    src_files = sorted(p.name for p in src.iterdir())
    (src / "02 Hornets.mp3").chmod(0o600)           # the gdown trap
    rc, said, written, plexed = run([str(src)], answers=["y"], tags={"01 Banging Camp.mp3": {"artist": "hold steady"}})
    assert rc == 0
    dest = lib / HS / "2006-04-29 Tufts University, Medford, MA"
    assert sorted(p.name for p in dest.iterdir()) == ["01 - Banging Camp.mp3", "02 - Hornets.mp3", "folder.jpg"]
    assert (dest / "01 - Banging Camp.mp3").stat().st_size == 30
    assert all(p.stat().st_mode & stat.S_IROTH for p in dest.iterdir())
    assert sorted(p.name for p in src.iterdir()) == src_files       # copy leaves the source
    assert written[0][1]["date"] == "2006-04-29" and written[0][1]["albumartist"] == HS
    assert plexed[0][1].live is True
    assert not list((lib / HS).glob(".*importing"))


def test_move_removes_source_and_existing_album_is_skipped(lib, tmp_path):
    src = tmp_path / "dl" / "Lucero - Rarities (2010)"
    touch(src / "01 a.mp3")
    rc, said, *_ = run([str(src), "--move", "-y"], tags={"01 a.mp3": {"artist": "lucero"}})
    assert rc == 0 and (lib / "Lucero" / "Rarities" / "01 - a.mp3").exists() and not src.exists()
    src2 = tmp_path / "dl2" / "Lucero - Rarities (2010)"
    touch(src2 / "01 a.mp3")
    rc, said, _, plexed = run([str(src2), "--move", "-y"], tags={"01 a.mp3": {"artist": "Lucero"}})
    assert rc == 1 and plexed == [] and (src2 / "01 a.mp3").exists()
    assert any("already exists" in s for s in said)


def test_failed_tag_write_leaves_nothing_behind(lib, tmp_path):
    src = tmp_path / "dl" / "2006-04-29 Tufts"
    touch(src / "01 a.mp3")

    def boom(p, t):
        raise ValueError("bad file")
    rc = mi.main([str(src), "--artist", HS, "-y"], say=lambda *a: None, tags_of=fake_tags({}), write=boom,
                 plex=lambda d, say: True)
    assert rc == 2
    assert list((lib / HS).iterdir()) == [] and (src / "01 a.mp3").exists()


def test_edit_and_decline(lib, tmp_path):
    src = tmp_path / "dl" / "random rip"
    touch(src / "01 a.mp3")
    rc, said, written, _ = run([str(src)], answers=["someone", "e", "lucero", "e 1", "Demos", "2001", "n", "y"])
    assert rc == 0 and (lib / "Lucero" / "Demos" / "01 - a.mp3").exists()
    assert written[0][1]["date"] == "2001"
    rc, said, *_ = run([str(touch(tmp_path / "dl3" / "x" / "01 b.mp3").parent)], answers=["Someone", "n"])
    assert rc == 1 and any("Nothing imported" in s for s in said)


def test_dry_run_and_bad_args(lib, tmp_path):
    src = tmp_path / "dl" / "2006-04-29 Tufts"
    touch(src / "01 a.mp3")
    rc, said, written, plexed = run([str(src), "--artist", HS, "--dry-run"])
    assert rc == 0 and written == [] and plexed == [] and not list((lib / HS).iterdir())
    assert any("Records/The Hold Steady/2006-04-29 Tufts/" in s for s in said)
    assert run([str(tmp_path / "nope")])[0] == 1
    assert run([str(src), "extra"])[0] == 1


def test_plex_failure_is_exit_2_but_files_stay(lib, tmp_path):
    src = tmp_path / "dl" / "2006-04-29 Tufts"
    touch(src / "01 a.mp3")
    rc, *_ = run([str(src), "--artist", HS, "-y"], plex_ok=False)
    assert rc == 2 and (lib / HS / "2006-04-29 Tufts" / "01 - a.mp3").exists()


def test_in_lidarr_warns_on_similar_album(lib, tmp_path):
    (mi.AUDIO / "Lucero" / "Rebels, Rogues & Sworn Brothers (2006)").mkdir()
    assert mi.in_lidarr("Lucero", "Rebels, Rogues and Sworn Brothers") == ["Rebels, Rogues & Sworn Brothers (2006)"]
    assert mi.in_lidarr("Lucero", "Demos") == [] and mi.in_lidarr("Nobody", "Anything") == []
    src = tmp_path / "dl" / "Rebels Rogues & Sworn Brothers"
    touch(src / "01 a.mp3")
    rc, said, *_ = run([str(src), "--artist", "lucero", "--dry-run"])
    assert any("may already have it" in s for s in said)


def test_date_falls_back_to_tags(lib, tmp_path):
    src = tmp_path / "dl" / "Some Comp"
    touch(src / "01 a.mp3")
    rc, said, written, _ = run([str(src), "--artist", HS, "-y"], tags={"01 a.mp3": {"date": "2000-05-01"}})
    assert rc == 0 and written[0][1]["date"] == "2000-05-01"
