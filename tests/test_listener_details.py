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

from plugin.main import ServerSupervisor, _interface_addresses, _verified_endpoints


class ListenerFixture:
    def __init__(self, root):
        self.root = root
        self.proc = root / "123"
        (self.proc / "fd").mkdir(parents=True)
        (self.proc / "net").mkdir()
        for protocol in ("tcp", "tcp6", "udp", "udp6"):
            (self.proc / "net" / protocol).write_text("header\n")
        self.inode = 100

    def identity(self, guardian, started=1000):
        fields = ["S", str(guardian)] + ["0"] * 17 + [str(started)]
        (self.proc / "stat").write_text("123 (cli ) fixture) " + " ".join(fields))

    def socket(self, protocol, host, port, *, owned=True, state=None):
        address = ipaddress.ip_address(host)
        packed = address.packed
        encoded = "".join(f"{int.from_bytes(packed[i:i+4], sys.byteorder):08X}"
                          for i in range(0, len(packed), 4))
        self.inode += 1
        if owned:
            (self.proc / "fd" / str(self.inode)).symlink_to(f"socket:[{self.inode}]")
        state = state or ("0A" if protocol == "tcp" else "07")
        table = protocol + ("6" if address.version == 6 else "")
        with (self.proc / "net" / table).open("a") as output:
            output.write(f"0: {encoded}:{port:04X} {'0'*len(encoded)}:0000 {state} "
                         f"00000000:00000000 00:00000000 00000000 1000 0 {self.inode}\n")


def addresses(*pairs):
    return [(f"net{index}", ipaddress.ip_address(address)) for index, address in pairs]


class OwnedListenerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.fixture = ListenerFixture(Path(tmp.name))

    def hosts(self, mode, port, *pairs):
        with patch("plugin.main._interface_addresses", return_value=addresses(*pairs)):
            return [endpoint["host"] for endpoint in _verified_endpoints(123, mode, port, self.fixture.root)]

    def test_explicit_bind_and_port_are_not_overridden_by_other_interfaces(self):
        self.fixture.socket("tcp", "192.0.2.7", 9561)
        self.fixture.socket("udp", "192.0.2.7", 9562)
        self.fixture.socket("tcp", "198.51.100.8", 9443)
        self.fixture.socket("tcp", "0.0.0.0", 9561, owned=False)
        interfaces = ((10, "198.51.100.8"), (20, "192.0.2.7"))
        self.assertEqual(self.hosts("wifi", 9561, *interfaces), ["192.0.2.7"])
        self.assertEqual(self.hosts("web", 9443, *interfaces), ["198.51.100.8"])
        self.assertEqual(self.hosts("web", 8443, *interfaces), [])
        self.assertEqual(self.hosts("wifi", 9443, *interfaces), [])
        self.assertEqual(self.hosts("wifi", 9561, interfaces[0]), [])  # Address removed from its interface.

    def test_wildcards_keep_all_verified_choices_without_inferring_dual_stack(self):
        self.fixture.socket("tcp", "::", 9443)
        self.assertEqual(self.hosts("web", 9443, (20, "192.0.2.7")), [])
        self.assertEqual(self.hosts("web", 9443, (20, "fd00::7")), ["fd00::7"])
        self.fixture.socket("tcp", "0.0.0.0", 9443)
        self.assertEqual(self.hosts("web", 9443, (20, "fd00::7"), (20, "192.0.2.7")), ["192.0.2.7", "fd00::7"])
        self.assertEqual(self.hosts("web", 9443, (10, "198.51.100.8"), (20, "192.0.2.7")), ["192.0.2.7", "198.51.100.8"])
        self.assertEqual(self.hosts("web", 9443, (20, "192.0.2.8"), (20, "192.0.2.7")), ["192.0.2.7", "192.0.2.8"])

    def test_duplicate_address_is_one_endpoint_with_both_interface_names(self):
        self.fixture.socket("tcp", "0.0.0.0", 9443)
        with patch("plugin.main._interface_addresses", return_value=addresses((20, "192.0.2.7"), (10, "192.0.2.7"))):
            self.assertEqual(_verified_endpoints(123, "web", 9443, self.fixture.root), [{
                "host": "192.0.2.7", "port": 9443, "url": "https://192.0.2.7:9443", "interfaces": ["net10", "net20"],
            }])

    def test_web_does_not_offer_proxy_fake_ips_or_ipv4_mapped_ipv6_as_origins(self):
        self.fixture.socket("tcp", "0.0.0.0", 9443)
        self.fixture.socket("tcp", "::", 9443)
        self.assertEqual(self.hosts("web", 9443, (20, "192.0.2.7"), (10, "198.19.0.4"), (11, "::ffff:c000:207")),
                         ["192.0.2.7"])

    def test_wrong_state_unowned_or_missing_listener_is_not_confirmed(self):
        self.fixture.socket("tcp", "198.51.100.8", 9443, state="01")
        self.fixture.socket("tcp", "198.51.100.8", 9443, owned=False)
        self.assertEqual(self.hosts("web", 9443, (10, "198.51.100.8")), [])
        self.fixture.socket("tcp", "192.0.2.7", 9561)
        self.fixture.socket("udp", "198.51.100.8", 9562)
        self.fixture.socket("udp", "192.0.2.7", 9562, owned=False)
        self.assertEqual(self.hosts("wifi", 9561, (10, "198.51.100.8"), (20, "192.0.2.7")), [])
        (self.fixture.proc / "net/tcp").unlink()
        self.assertEqual(self.hosts("web", 9443, (10, "198.51.100.8")), [])

    def test_listener_must_belong_to_the_guardians_original_child(self):
        self.fixture.identity(999)
        self.fixture.socket("tcp", "192.0.2.7", 9443)
        with patch("plugin.main._interface_addresses", return_value=addresses((20, "192.0.2.7"))):
            self.assertEqual(_verified_endpoints(123, "web", 9443, self.fixture.root, guardian_pid=998), [])
            self.assertEqual(_verified_endpoints(123, "web", 9443, self.fixture.root, guardian_pid=999)[0]["host"], "192.0.2.7")
            with patch("plugin.main._process_start", side_effect=["1000", "1001"]):
                self.assertEqual(_verified_endpoints(123, "web", 9443, self.fixture.root, guardian_pid=999), [])

    def test_interface_inventory_excludes_unusable_addresses(self):
        inventory = [
            {"ifname": "net2", "flags": ["UP"], "addr_info": [{"scope": "global", "local": "192.0.2.3"}]},
            {"ifname": "net3", "flags": ["UP", "LOWER_UP"], "addr_info": [
                {"scope": "host", "local": "127.0.0.1"},
                {"scope": "link", "local": "fe80::a"},
                {"scope": "global", "local": "fd00::a", "tentative": True},
                {"scope": "global", "local": "fd00::b", "deprecated": True},
                {"scope": "global", "local": "192.0.2.7"},
                {},  # iproute2 can emit this for a filtered link-local address.
            ]},
        ]
        with patch("plugin.main.shutil.which", return_value="/usr/bin/ip"), patch(
                "plugin.main.subprocess.run", return_value=SimpleNamespace(stdout=json.dumps(inventory))) as run:
            self.assertEqual(_interface_addresses(), addresses((3, "192.0.2.7")))
            self.assertEqual(run.call_args.args[0], ["/usr/bin/ip", "-j", "address", "show", "up"])
        self.fixture.socket("tcp", "0.0.0.0", 9443)
        with patch("plugin.main.shutil.which", return_value="/usr/bin/ip"), patch(
                "plugin.main.subprocess.run", side_effect=subprocess.TimeoutExpired("ip", 1)):
            self.assertEqual(_verified_endpoints(123, "web", 9443, self.fixture.root), [])
        with patch("plugin.main.shutil.which", return_value=None):
            self.assertEqual(_verified_endpoints(123, "web", 9443, self.fixture.root), [])


class ListenerReadinessTests(unittest.IsolatedAsyncioTestCase):
    async def test_mode_specific_readiness_config_edits_and_ipv6_url(self):
        supervisor = ServerSupervisor()
        with tempfile.TemporaryDirectory() as root:
            config = Path(root) / "micyou/server.json"
            config.parent.mkdir()
            config.write_text('{"port":9561,"webPort":9443,"bindAddress":"0.0.0.0"}')
            fixture = ListenerFixture(Path(root))
            fixture.socket("tcp", "192.0.2.7", 9561)
            fixture.socket("udp", "192.0.2.7", 9562)
            fixture.socket("tcp", "fd00::8", 9443)
            # File has changed since the fixture started; details must ignore it.
            config.write_text('{"port":8554,"webPort":8443,"bindAddress":"127.0.0.1"}')
            for mode, line, expected in (
                ("wifi", b"Server started on port 9561", {"host": "192.0.2.7", "port": 9561, "interfaces": ["net10"]}),
                ("web", b"Web server started on port 9443", {"host": "fd00::8", "port": 9443,
                                                            "url": "https://[fd00::8]:9443", "interfaces": ["net20"]}),
            ):
                with self.subTest(mode=mode):
                    proc = SimpleNamespace(pid=999, returncode=None, stdout=asyncio.StreamReader())
                    fixture.identity(proc.pid)
                    supervisor.process = proc
                    supervisor._cli_pid = 123
                    supervisor.mode = mode
                    reader = asyncio.create_task(supervisor._read_stdout(proc))
                    try:
                        other = "web" if mode == "wifi" else "wifi"
                        proc.stdout.feed_data(b"Server started on port 65535\nWeb server started on port 0\n")
                        proc.stdout.feed_data(b"Web server started on port 9443\n" if mode == "wifi"
                                              else b"Server started on port 9561\n")
                        proc.stdout.feed_data(line[:15])
                        await asyncio.sleep(0)
                        self.assertIsNone(await supervisor.get_connection_details(mode))
                        proc.stdout.feed_data(line[15:] + b"\n")
                        await asyncio.sleep(0)
                        with patch.dict("os.environ", {"XDG_CONFIG_HOME": root}), patch(
                            "plugin.main._interface_addresses", return_value=addresses((10, "192.0.2.7"), (20, "fd00::8"))
                        ), patch("plugin.main._verified_endpoints", side_effect=lambda *a, **kw: _verified_endpoints(*a, fixture.root, **kw)):
                            self.assertEqual(await supervisor.get_connection_details(mode), {"mode": mode, "endpoints": [expected]})
                            self.assertIsNone(await supervisor.get_connection_details(other))
                            self.assertIsNone(await supervisor.get_connection_details(mode, port=8554))
                    finally:
                        proc.stdout.feed_eof()
                        await asyncio.wait_for(reader, 1)
                    self.assertIsNone(await supervisor.get_connection_details(mode))

    async def test_restart_during_inspection_cannot_return_old_address(self):
        supervisor = ServerSupervisor()
        proc = SimpleNamespace(pid=123, returncode=None)
        supervisor.process, supervisor.mode = proc, "web"
        supervisor._cli_pid = 456
        supervisor._record_started_listener(proc, "Web server started on port 9443")
        entered, release = asyncio.Event(), asyncio.Event()

        async def inspect(_fn, *_args, **_kwargs):
            entered.set()
            await release.wait()
            return [{"host": "192.0.2.7", "port": 9443, "interfaces": ["net20"], "url": "https://192.0.2.7:9443"}]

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
