"""vpn-bypass: parsing the router's uci/leases/ipset, rule order, device lookup, the exact
change script sent, and verifying the result. The router is a fake runner."""
import importlib.machinery
import importlib.util
from pathlib import Path
from types import SimpleNamespace

_path = str(Path(__file__).resolve().parent.parent / "scripts" / "vpn-bypass")
_loader = importlib.machinery.SourceFileLoader("vpn_bypass", _path)
vb = importlib.util.module_from_spec(importlib.util.spec_from_loader("vpn_bypass", _loader))
_loader.exec_module(vb)

UCI = """route_policy.@rule[0]=rule
route_policy.@rule[0].name='TVs - No VPN'
route_policy.@rule[0].via='novpn'
route_policy.@rule[0].from_type='ipset'
route_policy.@rule[0].from='tv_novpn'
route_policy.@rule[0].from_mac='f4:fe:fb:71:06:e6' '6C:55:B1:91:7B:7D'
route_policy.@default[0].via='novpn'
route_policy.@rule[1]=rule
route_policy.@rule[1].name='Primary Tunnel'
route_policy.@rule[1].via='wgclient1'"""
LEASES = """1 f4:fe:fb:71:06:e6 192.168.1.247 Samsung *
1 aa:bb:cc:dd:ee:01 192.168.1.50 Dallas-iPad *
1 aa:bb:cc:dd:ee:02 192.168.1.51 Kids-iPad *
1 aa:bb:cc:dd:ee:03 192.168.1.52 * *"""
STATIC = """dhcp.@host[0].mac='aa:bb:cc:dd:ee:03'
dhcp.@host[0].ip='192.168.1.52'
dhcp.@host[0].name='printer'"""


def read_out(uci=UCI, live=("F4:FE:FB:71:06:E6", "6C:55:B1:91:7B:7D")):
    return (f"@@uci\n{uci}\n@@leases\n{LEASES}\n@@static\n{STATIC}\n@@ipset\n" + "\n".join(live)
            + "\n@@vpnip\n10.5.0.2\n@@wanip\n104.59.155.204\n")


class Router:
    def __init__(self, *outs, rc=0):
        self.outs, self.scripts, self.rc = list(outs), [], rc

    def __call__(self, cmd, input=None, **k):
        self.scripts.append(input)
        return SimpleNamespace(returncode=self.rc, stdout=self.outs.pop(0) if self.outs else "", stderr="boom")


def test_parse_rules_order_and_bypass_rule():
    rules = vb.parse_rules(UCI.splitlines())
    b = vb.bypass_rule(rules)
    assert b["idx"] == 0 and b["from_mac"] == ["f4:fe:fb:71:06:e6", "6c:55:b1:91:7b:7d"]
    assert vb.order_ok(rules) is True
    swapped = UCI.replace("@rule[0]", "@rule[X]").replace("@rule[1]", "@rule[0]").replace("@rule[X]", "@rule[1]")
    assert vb.order_ok(vb.parse_rules(swapped.splitlines())) is False


def test_devices_static_names_win_and_resolve():
    devs = vb.parse_devices(LEASES.splitlines(), STATIC.splitlines())
    assert devs["aa:bb:cc:dd:ee:03"]["name"] == "printer"
    assert [d["ip"] for d in vb.resolve("ipad", devs)] == ["192.168.1.50", "192.168.1.51"]
    assert vb.resolve("dallas-ipad", devs)[0]["mac"] == "aa:bb:cc:dd:ee:01"
    assert vb.resolve("192.168.1.247", devs)[0]["name"] == "Samsung"
    assert vb.resolve("AA:BB:CC:DD:EE:02", devs)[0]["name"] == "Kids-iPad"
    assert vb.resolve("toaster", devs) == []


def test_exits_counts_reply_destination():
    lines = ["tcp 6 57 ESTABLISHED src=192.168.1.50 dst=1.2.3.4 sport=1 dport=443 src=1.2.3.4 dst=10.5.0.2 sport=443 dport=1",
             "tcp 6 57 ESTABLISHED src=192.168.1.50 dst=5.6.7.8 sport=2 dport=443 src=5.6.7.8 dst=104.59.155.204 sport=443 dport=2",
             "udp 17 20 src=192.168.1.50 dst=192.168.1.1 sport=3 dport=53 src=192.168.1.1 dst=192.168.1.50 sport=53 dport=3"]
    assert vb.exits(lines, "10.5.0.2", "104.59.155.204") == {"vpn": 1, "wan": 1, "other": 0}


def test_list_shows_saved_live_and_offline():
    said = []
    assert vb.main([], say=said.append, runner=Router(read_out(live=("F4:FE:FB:71:06:E6",)))) == 0
    text = "\n".join(said)
    assert "Samsung  192.168.1.247" in text
    assert "6c:55:b1:91:7b:7d   (not on the network now)   ⚠️ saved but not live" in text


def test_list_warns_on_wrong_order():
    swapped = UCI.replace("@rule[0]", "@rule[X]").replace("@rule[1]", "@rule[0]").replace("@rule[X]", "@rule[1]")
    said = []
    assert vb.main([], say=said.append, runner=Router(read_out(uci=swapped))) == 1
    assert any("uci reorder route_policy.@rule[1]=0" in s for s in said)


def test_on_sends_exact_script_and_verifies():
    r = Router(read_out(), "@@uci\nf4:fe:fb:71:06:e6 aa:bb:cc:dd:ee:01\n@@test\nin\n")
    said = []
    assert vb.main(["dallas-ipad", "on"], say=said.append, ask=lambda p: "y", runner=r) == 0
    s = r.scripts[1]
    assert "uci add_list route_policy.@rule[0].from_mac='aa:bb:cc:dd:ee:01'" in s
    assert "ipset add -exist tv_novpn aa:bb:cc:dd:ee:01" in s and "conntrack -D -s 192.168.1.50" in s
    assert "route_policy.bak-" in s and "uci commit route_policy" in s
    assert said[-1].startswith("✅ Dallas-iPad now skips")


def test_off_and_unverified_result():
    r = Router(read_out(), "@@uci\n6c:55:b1:91:7b:7d\n@@test\nin\n")
    said = []
    assert vb.main(["samsung", "off", "-y"], say=said.append, runner=r) == 2      # ipset still has it
    assert "uci del_list" in r.scripts[1] and "ipset del -exist" in r.scripts[1]
    assert said[-1].startswith("❌")


def test_decline_ambiguous_already_and_unknown():
    said = []
    r = Router(read_out())
    assert vb.main(["dallas-ipad", "on"], say=said.append, ask=lambda p: "n", runner=r) == 1 and len(r.scripts) == 1
    assert vb.main(["ipad", "on"], say=said.append, runner=Router(read_out())) == 1
    assert any("matches 2 devices" in s for s in said)
    assert vb.main(["samsung", "on"], say=said.append, runner=Router(read_out())) == 0
    assert "already skips" in said[-1]
    assert vb.main(["toaster", "on"], say=said.append, runner=Router(read_out())) == 1


def test_check_reports_wrong_way():
    ct = "tcp 6 57 ESTABLISHED src=192.168.1.247 dst=1.2.3.4 sport=1 dport=443 src=1.2.3.4 dst=10.5.0.2 sport=443 dport=1\n"
    said = []
    assert vb.main(["samsung", "check"], say=said.append, runner=Router(read_out(), ct)) == 1
    assert any("should go out: WAN" in s for s in said) and any("wrong way" in s for s in said)


def test_router_unreachable():
    said = []
    assert vb.main([], say=said.append, runner=Router(rc=255)) == 2
    assert said[0].startswith("vpn-bypass: boom")


def test_change_script_rejects_bad_input():
    import pytest
    with pytest.raises(AssertionError):
        vb.change_script(0, "aa:bb; reboot", "", True, "2026-12-11")
