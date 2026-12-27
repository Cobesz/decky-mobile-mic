import asyncio
import ipaddress
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from plugin.main import Plugin, ServerSupervisor, _interface_addresses, _verified_endpoints


class NetworkFixture:
    ADDRESS = ["-j", "address", "show", "up"]
    ROUTE = ["-j", "-4", "route", "show", "table", "main"]

    def __init__(self, root):
        self.root = root
        self.proc = root / "123"
        self.sys = root / "sys"
        (self.sys / "class/net").mkdir(parents=True)
        (self.proc / "fd").mkdir(parents=True)
        (self.proc / "net").mkdir()
        for protocol in ("tcp", "tcp6", "udp", "udp6"):
            (self.proc / "net" / protocol).write_text("header\n")
        self.inode = 100
        self.inventory = []
        self.routes = []
        self.identity()

    def identity(self, guardian=999, started=1000):
        fields = ["S", str(guardian)] + ["0"] * 17 + [str(started)]
        (self.proc / "stat").write_text("123 (cli ) fixture) " + " ".join(fields))

    def socket(self, protocol, host, port, *, owned=True, state=None):
        address = ipaddress.ip_address(host)
        packed = address.packed
        encoded = "".join(f"{int.from_bytes(packed[i:i+4], sys.byteorder):08X}"
                          for i in range(0, len(packed), 4))
        self.inode += 1
        fd = self.proc / "fd" / str(self.inode)
        if owned:
            fd.symlink_to(f"socket:[{self.inode}]")
        state = state or ("0A" if protocol == "tcp" else "07")
        table = protocol + ("6" if address.version == 6 else "")
        with (self.proc / "net" / table).open("a") as output:
            output.write(f"0: {encoded}:{port:04X} {'0'*len(encoded)}:0000 {state} "
                         f"00000000:00000000 00:00000000 00000000 1000 0 {self.inode}\n")
        return fd

    def link(self, name, *addresses, physical=True, device_link=False, iflink=None, kind=1,
             flags=("UP", "LOWER_UP"), wireless=False):
        index = len(self.inventory) + 2
        adapter = self.sys / "devices" / "pci0000:00" / str(index)
        link = adapter / "net" / name if physical else self.sys / "devices" / "virtual" / "net" / name
        link.mkdir(parents=True)
        (self.sys / "class/net" / name).symlink_to(link)
        (link / "ifindex").write_text(str(index))
        (link / "iflink").write_text(str(index if iflink is None else iflink))
        (link / "type").write_text(str(kind))
        if physical or device_link:
            adapter.mkdir(parents=True, exist_ok=True)
            (link / "device").symlink_to(adapter)
        if wireless:
            (link / "phy80211").mkdir()
        record = {"ifname": name, "flags": list(flags), "addr_info": [
            value if isinstance(value, dict) else {"scope": "global", "local": value} for value in addresses
        ]}
        self.inventory.append(record)
        return record

    def ip(self, argv, **kwargs):
        # Reject any unexpected command, including a destination lookup/probe.
        if argv == ["/usr/bin/ip", *self.ADDRESS]:
            return SimpleNamespace(stdout=json.dumps(self.inventory))
        if argv == ["/usr/bin/ip", *self.ROUTE]:
            return SimpleNamespace(stdout=json.dumps(self.routes))
        raise AssertionError(f"Unexpected command: {argv}")

    def verify(self, pid, mode, port, *, guardian_pid=999, child_start="1000"):
        return _verified_endpoints(pid, mode, port, self.root, guardian_pid=guardian_pid,
                                   child_start=child_start, sys_root=self.sys)


def endpoint(name, host, port=9443):
    return {"host": host, "port": port, "url": f"https://{host}:{port}", "interfaces": [name]}


class NetworkTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.fixture = NetworkFixture(Path(tmp.name))
        ip_path = patch("plugin.main.shutil.which", return_value="/usr/bin/ip")
        ip_command = patch("plugin.main.subprocess.run", side_effect=self.fixture.ip)
        self.addCleanup(ip_path.stop)
        self.addCleanup(ip_command.stop)
        ip_path.start()
        self.ip_command = ip_command.start()

    def web(self):
        return self.fixture.verify(123, "web", 9443)

    def test_selects_physical_ethernet_and_then_wlan_by_active_default_metric(self):
        self.fixture.socket("tcp", "0.0.0.0", 9443)
        self.fixture.link("a", "192.0.2.7")
        self.fixture.link("b", "198.51.100.8", wireless=True)
        eth = {"dst": "default", "dev": "a", "metric": 200}
        wlan = {"dst": "default", "dev": "b", "metric": 300}
        self.fixture.routes[:] = [wlan, eth]
        self.assertEqual(self.web(), [endpoint("a", "192.0.2.7")])
        wlan["metric"] = 100
        self.assertEqual(self.web(), [endpoint("b", "198.51.100.8")])
        wlan["flags"] = ["linkdown"]
        self.assertEqual(self.web(), [endpoint("a", "192.0.2.7")])

    def test_prefers_route_source_and_uses_stable_tie_breaks(self):
        self.fixture.socket("tcp", "0.0.0.0", 9443)
        self.fixture.link("b", "192.0.2.5", "192.0.2.7")
        self.fixture.link("a", "192.0.2.5")
        self.fixture.routes[:] = [
            {"dst": "default", "nexthops": [{"dev": "b"}, {"dev": "a"}], "metric": 5},
            {"dst": "192.0.2.0/24", "dev": "b", "scope": "link", "prefsrc": "192.0.2.7"},
        ]
        self.assertEqual(self.web(), [endpoint("b", "192.0.2.7")])
        self.fixture.routes[0]["prefsrc"] = "192.0.2.5"
        self.assertEqual(self.web(), [endpoint("b", "192.0.2.5")])
        self.fixture.routes.clear()
        for _ in range(2):
            self.assertEqual(self.web(), [endpoint("a", "192.0.2.5")])
            self.fixture.inventory.reverse()

    def test_offline_lan_prefers_matching_on_link_route_then_address_only(self):
        self.fixture.socket("tcp", "0.0.0.0", 9443)
        self.fixture.link("a", "192.0.2.7")
        self.fixture.link("b", "198.51.100.8", "198.51.100.9", wireless=True)
        self.fixture.routes[:] = [
            {"dst": "198.51.100.0/24", "dev": "b", "scope": "link", "metric": 100, "prefsrc": "198.51.100.9"},
            {"dst": "203.0.113.0/24", "dev": "a", "scope": "link"},
            {"dst": "default", "type": "blackhole"},
        ]
        self.assertEqual(self.web(), [endpoint("b", "198.51.100.9")])
        self.fixture.routes.clear()
        self.assertEqual(self.web(), [endpoint("a", "192.0.2.7")])

    def test_software_stack_and_vpn_never_win_even_with_better_routes(self):
        self.fixture.socket("tcp", "0.0.0.0", 9443)
        # Names deliberately do not identify their underlying link kinds.
        self.fixture.link("odd0", "10.0.0.8", physical=False, kind=65534)  # VPN
        self.fixture.link("odd1", "10.0.0.9", physical=False, iflink=123)  # veth
        self.fixture.link("odd2", "10.0.0.10", physical=False)  # bridge
        self.fixture.link("odd3", "10.0.0.11", iflink=2)  # stacked VLAN, even if a device link exists
        self.fixture.link("odd4", "10.0.0.12", physical=False, device_link=True)
        self.fixture.link("odd5", "127.0.0.1", physical=False, kind=772, flags=("UP", "LOWER_UP", "LOOPBACK"))
        self.fixture.link("odd6", "10.0.0.13", flags=("UP",))
        self.fixture.routes[:] = [{"dst": "default", "dev": row["ifname"]} for row in self.fixture.inventory]
        self.assertEqual(self.web(), [])
        self.fixture.link("tun-sounding", "192.0.2.7")
        self.assertEqual(self.web(), [endpoint("tun-sounding", "192.0.2.7")])

    def test_dual_stack_and_unusable_addresses_only_offer_usable_ipv4(self):
        self.fixture.socket("tcp", "::", 9443)
        self.fixture.link("a", "192.0.2.7", "fd00::7", "::ffff:c000:207", "198.19.0.4",
                          {"scope": "host", "local": "127.0.0.1"},
                          {"scope": "link", "local": "fe80::a"},
                          {"scope": "global", "local": "10.0.0.1", "tentative": True},
                          {"scope": "global", "local": "10.0.0.2", "deprecated": True}, {})
        self.assertEqual(self.web(), [])  # No IPv4 inferred from an IPv6 wildcard.
        self.fixture.socket("tcp", "0.0.0.0", 9443)
        self.assertEqual(self.web(), [endpoint("a", "192.0.2.7")])
        self.fixture.inventory[0]["addr_info"].pop(0)
        self.assertEqual(self.web(), [])

    def test_explicit_bind_and_port_are_not_overridden(self):
        self.fixture.link("a", "198.51.100.8")
        self.fixture.link("b", "192.0.2.7")
        self.fixture.routes[:] = [{"dst": "default", "dev": "b"}]
        self.fixture.socket("tcp", "198.51.100.8", 9443)
        self.fixture.socket("tcp", "0.0.0.0", 9443, owned=False)
        self.assertEqual(self.web(), [endpoint("a", "198.51.100.8")])
        self.assertIsNone(self.fixture.verify(123, "web", 8443))
        self.fixture.inventory.pop(0)
        self.assertEqual(self.web(), [])

    def test_wrong_state_unowned_or_missing_listener_does_not_read_network(self):
        self.fixture.socket("tcp", "0.0.0.0", 9443, state="01")
        self.fixture.socket("tcp", "0.0.0.0", 9443, owned=False)
        self.assertIsNone(self.web())
        (self.fixture.proc / "net/tcp").unlink()
        self.assertIsNone(self.web())
        self.ip_command.assert_not_called()

    def test_pid_parent_and_start_must_match_before_and_after_inspection(self):
        self.fixture.socket("tcp", "0.0.0.0", 9443)
        self.assertIsNone(self.fixture.verify(124, "web", 9443))
        self.assertIsNone(self.fixture.verify(123, "web", 9443, guardian_pid=998))
        self.assertIsNone(self.fixture.verify(123, "web", 9443, child_start=None))
        self.fixture.identity(started=1001)
        self.assertIsNone(self.web())
        self.ip_command.assert_not_called()
        self.fixture.identity()
        with patch("plugin.main._process_start", side_effect=["1000", "1001"]):
            self.assertIsNone(self.web())

    def test_listener_disappearing_during_inspection_revokes_readiness(self):
        fd = self.fixture.socket("tcp", "0.0.0.0", 9443)

        def close_then_read(*args, **kwargs):
            fd.unlink()
            return self.fixture.ip(*args, **kwargs)

        self.ip_command.side_effect = close_then_read
        self.assertIsNone(self.web())

    def test_inventory_errors_never_publish_an_address(self):
        self.fixture.socket("tcp", "0.0.0.0", 9443)
        self.ip_command.side_effect = subprocess.TimeoutExpired("ip", 1)
        self.assertEqual(self.web(), [])
        with patch("plugin.main.shutil.which", return_value=None):
            self.assertEqual(self.web(), [])

    def test_route_hints_cannot_hide_a_verified_lan_listener(self):
        self.fixture.link("a", "192.0.2.7")
        self.fixture.link("b", "198.51.100.8")
        self.fixture.link("vpn", "10.0.0.7", physical=False)
        fd = self.fixture.socket("tcp", "0.0.0.0", 9443)

        def no_routes(argv, **kwargs):
            if argv[1:] == self.fixture.ROUTE:
                raise subprocess.TimeoutExpired("ip route", 1)
            return self.fixture.ip(argv, **kwargs)

        self.ip_command.side_effect = no_routes
        self.assertEqual(self.web(), [endpoint("a", "192.0.2.7")])
        self.ip_command.side_effect = self.fixture.ip
        self.fixture.routes[:] = [None, {"scope": "link", "dev": "a", "dst": "invalid"},
                                  {"dst": "default", "dev": "b"}]
        self.assertEqual(self.web(), [endpoint("b", "198.51.100.8")])
        fd.unlink()
        self.assertIsNone(self.web())

    def test_empty_or_failed_route_table_does_not_override_listener_scope(self):
        self.fixture.link("a", "192.0.2.7")
        self.fixture.link("b", "192.0.2.8")
        self.fixture.socket("tcp", "192.0.2.8", 9443)

        for problem in (None, subprocess.CalledProcessError(2, "ip route"), ValueError("Bad route JSON")):
            with self.subTest(problem=problem):
                def route_problem(argv, **kwargs):
                    if argv[1:] == self.fixture.ROUTE and problem is not None:
                        raise problem
                    return self.fixture.ip(argv, **kwargs)

                self.ip_command.side_effect = route_problem
                self.assertEqual(self.web(), [endpoint("b", "192.0.2.8")])
                self.assertIsNone(self.fixture.verify(123, "web", 8444))

    def test_wifi_keeps_tcp_udp_pairing_multiple_hosts_and_dual_stack(self):
        self.fixture.link("a", "192.0.2.7", "fd00::7", physical=False)
        self.fixture.link("b", "192.0.2.7", "198.51.100.8")
        self.fixture.socket("tcp", "0.0.0.0", 9561)
        self.fixture.socket("tcp", "::", 9561)
        self.fixture.socket("udp", "192.0.2.7", 9562, owned=False)
        self.assertIsNone(self.fixture.verify(123, "wifi", 9561))
        self.fixture.socket("udp", "198.51.100.8", 9562)
        self.fixture.socket("udp", "192.0.2.7", 9562)
        self.fixture.socket("udp", "fd00::7", 9562)
        self.assertEqual(self.fixture.verify(123, "wifi", 9561), [
            {"host": "192.0.2.7", "port": 9561, "interfaces": ["a", "b"]},
            {"host": "198.51.100.8", "port": 9561, "interfaces": ["b"]},
            {"host": "fd00::7", "port": 9561, "interfaces": ["a"]},
        ])
        self.assertEqual(self.ip_command.call_args.args[0], ["/usr/bin/ip", *self.fixture.ADDRESS])
        self.assertEqual(_interface_addresses()[0], ("a", ipaddress.IPv4Address("192.0.2.7")))


class ListenerReadinessTests(unittest.IsolatedAsyncioTestCase):
    async def test_rpc_distinguishes_pending_ready_and_address_changes(self):
        plugin = Plugin()
        plugin.supervisor = supervisor = ServerSupervisor()
        with tempfile.TemporaryDirectory() as root:
            config = Path(root) / "micyou/server.json"
            config.parent.mkdir()
            config.write_text('{"port":8554,"webPort":8443,"bindAddress":"127.0.0.1"}')
            fixture = NetworkFixture(Path(root))
            link = fixture.link("a", "fd00::8")
            fixture.socket("tcp", "0.0.0.0", 9443)
            proc = SimpleNamespace(pid=999, returncode=None)
            stream = asyncio.StreamReader()
            supervisor.process, supervisor.mode = proc, "web"
            supervisor._cli_pid, supervisor._cli_start = 123, "1000"
            reader = asyncio.create_task(supervisor._read_stdout(proc, stream))
            try:
                with (patch.dict("os.environ", {"XDG_CONFIG_HOME": root}),
                      patch("plugin.main.shutil.which", return_value="/usr/bin/ip"),
                      patch("plugin.main.subprocess.run", side_effect=fixture.ip),
                      patch("plugin.main._verified_endpoints", side_effect=fixture.verify)):
                    stream.feed_data(b"Server started on port 65535\nWeb server started on port 0\n")
                    stream.feed_data(b"Web server started on port 9443")
                    await asyncio.sleep(0)
                    self.assertIsNone(await plugin.get_connection_details("web"))
                    stream.feed_data(b"\n")
                    await asyncio.sleep(0)
                    self.assertEqual(await plugin.get_connection_details("web"), {"mode": "web", "endpoints": []})
                    for host in ("192.0.2.7", "192.0.2.8"):
                        link["addr_info"][:] = [{"scope": "global", "local": host}]
                        self.assertEqual(await plugin.get_connection_details("web"), {
                            "mode": "web", "endpoints": [endpoint("a", host)],
                        })
                    link["addr_info"].clear()
                    self.assertEqual(await plugin.get_connection_details("web"), {"mode": "web", "endpoints": []})
                    self.assertIsNone(await plugin.get_connection_details("wifi"))
                    self.assertIsNone(await plugin.get_connection_details("web", port=8443))
                    fixture.identity(started=1001)
                    self.assertIsNone(await plugin.get_connection_details("web"))
            finally:
                stream.feed_eof()
                await asyncio.wait_for(reader, 1)
            self.assertIsNone(await plugin.get_connection_details("web"))

    async def test_restart_during_inspection_cannot_return_old_address(self):
        supervisor = ServerSupervisor()
        proc = SimpleNamespace(pid=123, returncode=None)
        supervisor.process, supervisor.mode = proc, "web"
        supervisor._cli_pid, supervisor._cli_start = 456, "1000"
        supervisor._record_started_listener(proc, "Web server started on port 9443")
        entered, release = asyncio.Event(), asyncio.Event()

        async def inspect(_fn, *_args, **_kwargs):
            entered.set()
            await release.wait()
            return [endpoint("a", "192.0.2.7")]

        with patch("plugin.main.asyncio.to_thread", side_effect=inspect):
            query = asyncio.create_task(supervisor.get_connection_details("web"))
            try:
                await asyncio.wait_for(entered.wait(), 1)
                proc.returncode = 0
                supervisor.process = SimpleNamespace(pid=124, returncode=None)
                supervisor._record_started_listener(proc, "Web server started on port 8443")
            finally:
                release.set()
                self.assertIsNone(await asyncio.wait_for(query, 1))
        with patch("plugin.main._verified_endpoints", return_value=[]):
            self.assertIsNone(await supervisor.get_connection_details("web"))
