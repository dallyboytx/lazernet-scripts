"""lazernet-why: reading how a boot ended, kernel trouble, NFS outages, crashed services,
and same-moment stops across hosts. Pure functions only; no journal is read."""
import importlib.machinery
import importlib.util
import json
from datetime import datetime, timedelta
from pathlib import Path

_path = str(Path(__file__).resolve().parent.parent / "scripts" / "lazernet-why")
_loader = importlib.machinery.SourceFileLoader("lazernet_why", _path)
lw = importlib.util.module_from_spec(importlib.util.spec_from_loader("lazernet_why", _loader))
_loader.exec_module(lw)

T0 = datetime(2026, 11, 28, 21, 0)


def e(minute, msg, prio=6, ident="kernel", boot="b1"):
    return {"t": T0 + timedelta(minutes=minute), "msg": msg, "prio": prio, "ident": ident, "boot": boot}


def test_clean_shutdown_with_reason():
    tail = [e(0, "something routine"),
            e(1, "COMMAND=/usr/sbin/reboot", ident="sudo"),
            e(1, "System is rebooting.", ident="systemd-logind"),
            e(2, "Reached target shutdown.target - Shutdown.", ident="systemd")]
    end = lw.boot_ending(tail)
    assert end["clean"] is True and end["why"] == "logind: system is rebooting"


def test_sudden_stop_quiet_vs_errors():
    quiet = lw.boot_ending([e(0, "magicsock: derp-27 connected", ident="tailscaled"),
                            e(24, "Unable to connect, retry", prio=4, ident="python3")])
    assert quiet["clean"] is False and quiet["trouble"] == [] and quiet["last"] == T0 + timedelta(minutes=24)
    noisy = lw.boot_ending([e(0, "old error long before", prio=3),
                            e(20, "amdgpu: ring gfx timeout", prio=3),
                            e(20, "amdgpu: ring gfx timeout", prio=3),
                            e(24, "last line")])
    assert noisy["clean"] is False and len(noisy["trouble"]) == 1 and "ring gfx timeout" in noisy["trouble"][0]


def test_kernel_trouble_categories():
    k = lw.kernel_trouble([
        e(0, "Out of memory: Killed process 1234 (llama-server) total-vm:..."),
        e(1, "Out of memory: Killed process 99 (llama-server) total-vm:..."),
        e(2, "watchdog: BUG: soft lockup - CPU#3 stuck for 22s!"),
        e(3, "igc 0000:03:00.0 enp3s0: NIC Link is Down"),
        e(4, "br-1234abcd: port 1(veth12ab) entered disabled state Link is Down"),
        e(5, "amdgpu 0000:c5:00.0: amdgpu: ring gfx_0.0.0 timeout, signaled seq=1"),
        e(6, "blk_update_request: I/O error, dev sda, sector 123"),
        e(7, "mce: [Hardware Error]: Machine check events logged"),
        e(8, "nothing interesting"),
    ])
    assert k["OOM kill"]["n"] == 2 and dict(k["OOM kill"]["what"]) == {"llama-server": 2}
    assert k["lockup"]["n"] == 1 and k["NIC link down"]["n"] == 1      # docker veth ignored
    assert set(k) == {"OOM kill", "lockup", "NIC link down", "GPU hang/reset", "disk/FS error", "hardware (MCE)"}


def test_nfs_outages_ok_gap_and_reboot():
    D = "nfs: server 192.168.1.115 not responding, timed out"
    ents = [e(0, D), e(1, D), e(3, "nfs: server 192.168.1.115 OK"),       # 1: ended by OK
            e(10, D), e(11, D),                                            # 2: soft mount, no OK, gap
            e(40, D),                                                      # 3: cut by reboot
            e(41, D, boot="b2"),                                           # 4: still open, recent
            ]
    o = lw.nfs_outages(ents, T0 + timedelta(minutes=45))
    assert [(x["n"], x["ok"]) for x in o] == [(2, True), (2, False), (1, False), (1, False)]
    assert o[0]["end"] == T0 + timedelta(minutes=3)
    assert o[1]["end"] == T0 + timedelta(minutes=11)
    assert o[2]["end"] == T0 + timedelta(minutes=40)
    assert o[3]["end"] is None                                             # 4 min ago: still going
    assert "still" in lw.nfs_line(o[3]) and "soft mounts" in lw.nfs_line(o[1]) and "<1m" in lw.nfs_line(o[2])


def test_one_bad_section_doesnt_hide_the_rest(monkeypatch):
    now = T0 + timedelta(days=2)
    bs = [{"id": "b1", "idx": -1, "first": T0 - timedelta(days=1), "last": T0 + timedelta(minutes=24)},
          {"id": "b2", "idx": 0, "first": T0 + timedelta(days=1), "last": now}]
    monkeypatch.setattr(lw, "boots", lambda p: bs)
    monkeypatch.setattr(lw, "boot_tail", lambda p, b: [e(24, "routine")])

    def grep(prefix, since, match, pattern):
        if match == ["_PID=1"]:
            raise lw.ReadError("timed out")
        return [e(30, "nfs: server 192.168.1.115 not responding, timed out")] if "nfs" in pattern else []
    monkeypatch.setattr(lw, "grep", grep)
    said = []
    found, sudden, unread = lw.host_report("model", [], T0 - timedelta(days=7), now, said.append)
    assert sudden == [T0 + timedelta(minutes=24)] and unread == 1 and found == 2
    text = "\n".join(said)
    assert "SUDDEN STOP" in text and "couldn't read service failures" in text and "not responding" in text


def test_service_trouble():
    s = lw.service_trouble([
        e(0, "llama-swap.service: Main process exited, code=killed, status=9/KILL", ident="systemd"),
        e(0, "llama-swap.service: Failed with result 'signal'.", ident="systemd"),
        e(1, "llama-swap.service: Scheduled restart job, restart counter is at 3.", ident="systemd"),
        e(2, "foo.service: Main process exited, code=dumped, status=11/SEGV", ident="systemd"),
        e(3, "certbot.service: Failed with result 'exit-code'.", ident="systemd"),
    ])
    assert set(s) == {"llama-swap.service", "foo.service"}
    ls = s["llama-swap.service"]
    assert ls["killed"] == 1 and dict(ls["failed"]) == {"signal": 1} and ls["restarts"] == 3
    assert s["foo.service"]["dumped"] == 1


def test_same_moment():
    t = T0 + timedelta(minutes=24)
    pairs = lw.same_moment({"core": [t], "model": [t + timedelta(seconds=1)]})
    assert pairs == [("core", "model", t)]
    assert lw.same_moment({"core": [t], "model": [t + timedelta(minutes=5)]}) == []


def test_parse_since():
    now = datetime(2026, 12, 11, 15, 0)      # a Friday
    assert lw.parse_since("12h", now) == now - timedelta(hours=12)
    assert lw.parse_since("yesterday", now) == datetime(2026, 12, 10)
    assert lw.parse_since("monday", now) == datetime(2026, 12, 7)
    assert lw.parse_since("friday", now) == datetime(2026, 12, 4)
    assert lw.parse_since("2026-11-28", now) == datetime(2026, 11, 28)
    assert lw.parse_since("soon", now) is None


def test_entries_decodes_byte_messages():
    line = json.dumps({"__REALTIME_TIMESTAMP": "1764386648000000", "MESSAGE": list(b"hi \xff"),
                       "_BOOT_ID": "b", "PRIORITY": "3"})
    [x] = lw.entries(line + "\nnot json\n")
    assert x["msg"].startswith("hi ") and x["prio"] == 3


def test_remote_command_quoting():
    assert lw._q("_TRANSPORT=kernel") == "_TRANSPORT=kernel"
    assert lw._q("nfs: server \\S+ (a|b)") == "'nfs: server \\S+ (a|b)'"
    assert lw._q("it's") == "'it'\\''s'"
