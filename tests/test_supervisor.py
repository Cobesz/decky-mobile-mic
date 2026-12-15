import asyncio
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from plugin.main import (
    Plugin, ServerSupervisor, _parse_pw_cli_objects, _private_audio_route_state,
    _session_members, pipewire_child_environment,
)


class PipeWireEnvironmentTests(unittest.TestCase):
    def test_preserves_valid_inherited_runtime(self):
        with tempfile.TemporaryDirectory() as root:
            runtime = Path(root) / "runtime"
            runtime.mkdir(mode=0o700)
            runtime.chmod(0o700)
            env = pipewire_child_environment({"XDG_RUNTIME_DIR": str(runtime)}, os.getuid(), root)
            self.assertEqual(env["XDG_RUNTIME_DIR"], str(runtime))

    def test_rejects_relative_inherited_runtime(self):
        with self.assertRaisesRegex(RuntimeError, "must be absolute"):
            pipewire_child_environment({"XDG_RUNTIME_DIR": "relative/runtime"}, os.getuid())

    def test_derives_runtime_and_rejects_invalid_candidates(self):
        with tempfile.TemporaryDirectory() as root:
            candidate = Path(root) / str(os.getuid())
            candidate.mkdir(mode=0o700)
            candidate.chmod(0o700)
            self.assertEqual(pipewire_child_environment({}, os.getuid(), root)["XDG_RUNTIME_DIR"], str(candidate))
            candidate.chmod(0o755)
            with self.assertRaisesRegex(RuntimeError, "mode 0700"):
                pipewire_child_environment({}, os.getuid(), root)
        with tempfile.TemporaryDirectory() as root:
            with self.assertRaisesRegex(RuntimeError, "unavailable"):
                pipewire_child_environment({}, os.getuid(), root)
        with tempfile.TemporaryDirectory() as root:
            runtime = Path(root) / "runtime"
            runtime.mkdir(mode=0o700)
            runtime.chmod(0o700)
            with self.assertRaisesRegex(RuntimeError, "owned by UID"):
                pipewire_child_environment({"XDG_RUNTIME_DIR": str(runtime)}, os.getuid() + 1, root)

    def test_helper_returns_exact_validated_environment(self):
        with tempfile.TemporaryDirectory() as root:
            runtime = Path(root) / "runtime"
            runtime.mkdir(mode=0o700)
            runtime.chmod(0o700)
            inherited = {"XDG_RUNTIME_DIR": str(runtime), "KEEP": "yes"}
            self.assertEqual(pipewire_child_environment(inherited, os.getuid()), inherited)


class SessionReapScopeTests(unittest.TestCase):
    @staticmethod
    def write_stat(proc_root, pid, session, start):
        fields = ["S", "1", "1", str(session), *(["0"] * 15), str(start)]
        directory = proc_root / str(pid)
        directory.mkdir()
        (directory / "stat").write_text(f"{pid} (mic) {' '.join(fields)}\n", encoding="utf-8")

    def test_reused_leader_pid_is_not_treated_as_the_old_session(self):
        with tempfile.TemporaryDirectory() as root:
            proc_root = Path(root)
            self.write_stat(proc_root, 100, 100, 500)
            self.write_stat(proc_root, 101, 100, 501)
            self.assertEqual(sorted(_session_members(100, 500, proc_root)), [(100, "500"), (101, "501")])
            # The old leader is gone and PID 100 now leads an unrelated session.
            (proc_root / "100" / "stat").write_text(
                f"100 (new) {' '.join(['S', '1', '1', '100', *(['0'] * 15), '900'])}\n", encoding="utf-8")
            self.assertEqual(_session_members(100, 500, proc_root), [])


class PipeWireAudioRouteTests(unittest.TestCase):
    NODES = '''\
id 40, type PipeWire:Interface:Node/3
    node.name = "MicYouVirtualSink"
    media.class = "Audio/Sink"
id 41, type PipeWire:Interface:Node/3
    node.name = "MicYouVirtualMic"
    media.class = "Audio/Source"
id 42, type PipeWire:Interface:Node/3
    node.name = "input./usr/bin/pw-loopback-90"
    node.description = "/usr/bin/pw-loopback-90"
    media.class = "Stream/Input/Audio"
id 43, type PipeWire:Interface:Node/3
    node.name = "alsa_playback.micyou-cli"
    application.name = "PipeWire ALSA [micyou-cli]"
    application.process.id = "123"
    media.class = "Stream/Output/Audio"
id 50, type PipeWire:Interface:Node/3
    node.name = "LabSpeakers"
    media.class = "Audio/Sink"
'''
    LINKS = '''\
id 60, type PipeWire:Interface:Link/3
    link.output.node = "40"
    link.input.node = "42"
id 61, type PipeWire:Interface:Link/3
    link.output.node = "43"
    link.input.node = "40"
'''

    def test_pipewire_cli_blocks_are_parsed(self):
        nodes = _parse_pw_cli_objects(self.NODES, "Node")
        self.assertEqual(nodes[43]["application.process.id"], "123")
        self.assertEqual(nodes[40]["media.class"], "Audio/Sink")
        self.assertEqual(_parse_pw_cli_objects(self.LINKS, "Link")[61]["link.input.node"], "40")

    def test_only_a_complete_private_mic_route_is_accepted(self):
        self.assertEqual(_private_audio_route_state(123, self.NODES, self.LINKS), "ready")
        external = self.LINKS + '''id 62, type PipeWire:Interface:Link/3
    link.output.node = "43"
    link.input.node = "50"
'''
        self.assertEqual(_private_audio_route_state(123, self.NODES, external), "unsafe")
        missing_source = self.NODES.replace('id 41, type PipeWire:Interface:Node/3\n'
                                             '    node.name = "MicYouVirtualMic"\n'
                                             '    media.class = "Audio/Source"\n', '')
        self.assertEqual(_private_audio_route_state(123, missing_source, self.LINKS), "pending")
        wrong_process = self.NODES.replace('application.process.id = "123"',
                                           'application.process.id = "456"')
        self.assertEqual(_private_audio_route_state(123, wrong_process, self.LINKS), "pending")

class SupervisorTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "bin").mkdir()
        (self.root / "lib/micyou/resources").mkdir(parents=True)
        self.log = self.root / "argv.log"
        script = self.root / "bin/micyou-cli"
        script.write_text("#!/usr/bin/env python3\nimport signal,sys,time\nopen(sys.argv[-1] if False else %r,'a').write(' '.join(sys.argv[1:])+'\\n')\nsignal.signal(signal.SIGINT, lambda *_: sys.exit(0))\nwhile True: time.sleep(.1)\n" % str(self.log))
        script.chmod(0o755)
        self.s = ServerSupervisor(self.root)

    def use_private_dependency(self):
        runtime = self.root / "private-runtime"
        runtime.mkdir(exist_ok=True)
        info = runtime.stat()

        async def verified_root():
            return self.root

        self.s.dependency = type("TestDependency", (), {
            "runtime_dir": runtime,
            "runtime_identity": (info.st_dev, info.st_ino),
            "closed": False,
            "require_private_audio_route": True,
            "verified_root": staticmethod(verified_root),
        })()
        self.s._require_private_audio_route = True
        return runtime

    async def asyncTearDown(self):
        await self.s.stop_server()
        self.tmp.cleanup()

    async def _wait_for_argv(self, expected_count):
        for _ in range(200):
            if self.log.exists() and len(self.log.read_text().splitlines()) >= expected_count:
                return self.log.read_text().splitlines()
            await asyncio.sleep(0.025)
        self.fail(f"fake CLI did not become ready within 5 seconds; log={self.log}")

    def test_native_connection_labels_and_disconnect_clear_device(self):
        for label, expected in (("MicYou Android", "MicYou Android"), ("MicYou iOS", "MicYou iOS"), ("MicYou Mobile", "MicYou Mobile")):
            self.s._parse_connection_line(f"[mic] connected: {label} (192.0.2.15)")
            self.assertEqual(self.s.connection_state, {"state": "connected", "client_type": "native", "label": expected, "ip": "192.0.2.15", "count": None})
            self.s._parse_connection_line("[mic] disconnected")
            self.assertEqual(self.s.connection_state["state"], "disconnected")
            self.assertIsNone(self.s.connection_state["ip"])

    def test_web_counts_generic_event_and_malformed_connection_events(self):
        for count in (0, 1, 4):
            self.s._parse_connection_line(f"[web] clients: {count}")
            self.assertEqual(self.s.connection_state["count"], count)
            self.assertEqual(self.s.connection_state["state"], "connected" if count else "disconnected")
            self.assertEqual(self.s.connection_state["client_type"], "web")
        self.s._parse_connection_line("[mic] connected: Web Browser (browser)")
        self.assertEqual(self.s.connection_state["count"], 4)
        self.s._parse_connection_line("[web] clients: 0")
        self.s._parse_connection_line("[mic] disconnected")
        self.assertEqual(self.s.connection_state, {"state": "disconnected", "client_type": "web", "label": None, "ip": None, "count": 0})
        self.s._parse_connection_line("[mic] connected: broken")
        self.assertEqual(self.s.connection_state["state"], "unknown")
        self.assertIsNone(self.s.connection_state["count"])
        self.s._parse_connection_line("[mic] connected malformed")
        self.assertEqual(self.s.connection_state["state"], "unknown")
        self.s._parse_connection_line("[mic] disconnected unexpectedly")
        self.assertEqual(self.s.connection_state["state"], "unknown")
        self.s._parse_connection_line("[web] clients: many")
        self.assertEqual(self.s.connection_state["state"], "unknown")
        self.s._parse_connection_line("routine log line")
        self.assertEqual(self.s.connection_state["state"], "unknown")

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux guardian integration")
    async def test_stdout_is_drained_and_connection_resets_on_stop(self):
        self.s.executable.write_text("#!/usr/bin/env python3\nimport signal,sys,time\nprint('[mic] connected: MicYou Android (192.0.2.9)', flush=True)\nfor _ in range(20000): print('noise'*20, flush=True)\nsignal.signal(signal.SIGINT, lambda *_: sys.exit(0))\nwhile True: time.sleep(.1)\n")
        self.s.executable.chmod(0o755)
        await self.s.start_server("wifi")
        for _ in range(200):
            if self.s.connection_state["state"] == "connected":
                break
            await asyncio.sleep(0.025)
        self.assertEqual(self.s.connection_state["ip"], "192.0.2.9")
        await asyncio.wait_for(self.s.stop_server(), timeout=5)
        self.assertEqual(self.s.connection_state["state"], "waiting")

    def test_client_history_persists_dedupes_aliases_and_clears(self):
        settings = self.root / "durable-settings"
        old = os.environ.get("DECKY_PLUGIN_SETTINGS_DIR")
        os.environ["DECKY_PLUGIN_SETTINGS_DIR"] = str(settings)
        try:
            first = ServerSupervisor(self.root)
            with patch("plugin.main.time.time", side_effect=[100, 200, 300]):
                first._parse_connection_line("[mic] connected: MicYou Android (192.0.2.3)", remember_clients=True)
                first._parse_connection_line("[mic] connected: MicYou Android (192.0.2.3)", remember_clients=True)
                first._parse_connection_line("[web] clients: 4", remember_clients=True)
            self.assertEqual(len(first.get_client_history()), 2)
            # Same IP with different platform labels is a separate best-effort identity.
            with patch("plugin.main.time.time", return_value=400):
                first._parse_connection_line("[mic] connected: MicYou iOS (192.0.2.3)", remember_clients=True)
                first._parse_connection_line("[web] clients: 1", remember_clients=True)
                first._parse_connection_line("[web] clients: 9", remember_clients=True)
            rows = first.get_client_history()
            self.assertEqual(len(rows), 3)
            self.assertEqual(sum(row["client_type"] == "web" for row in rows), 1)
            self.assertEqual({row["label"] for row in rows if row["client_type"] == "native"}, {"MicYou Android", "MicYou iOS"})
            native = first.get_client_history()[0]
            self.assertEqual(native["first_seen"], 100)
            self.assertEqual(native["last_seen"], 200)
            first.set_client_alias(native["key"], "Kitchen")
            second = ServerSupervisor(self.root)
            self.assertEqual(second.get_client_history()[0]["alias"], "Kitchen")
            self.assertTrue(all(not row["online"] for row in second.get_client_history()))
            second.clear_client_history()
            self.assertEqual(ServerSupervisor(self.root).get_client_history(), [])
        finally:
            if old is None: os.environ.pop("DECKY_PLUGIN_SETTINGS_DIR", None)
            else: os.environ["DECKY_PLUGIN_SETTINGS_DIR"] = old

    def test_corrupt_or_unsupported_history_is_preserved_and_read_only(self):
        valid = {
            "key": "native:MicYou Android:192.0.2.3", "client_type": "native", "label": "MicYou Android",
            "ip": "192.0.2.3", "first_seen": 100, "last_seen": 100, "alias": "",
        }
        cases = (
            ("malformed", b"{", 0),
            ("unsupported", json.dumps({"version": 2, "clients": [valid]}).encode(), 0),
            ("partially-invalid", json.dumps({"version": 1, "clients": [valid, {"client_type": "native"}]}).encode(), 1),
        )
        old = os.environ.get("DECKY_PLUGIN_SETTINGS_DIR")
        try:
            for name, contents, expected_rows in cases:
                settings = self.root / name
                settings.mkdir()
                history_path = settings / "micyou-client-history.json"
                history_path.write_bytes(contents)
                original = history_path.read_bytes()
                os.environ["DECKY_PLUGIN_SETTINGS_DIR"] = str(settings)
                supervisor = ServerSupervisor(self.root)
                self.assertEqual(len(supervisor.get_client_history()), expected_rows)
                self.assertFalse(supervisor.persistence_available)
                self.assertTrue(supervisor.history_write_blocked)
                with patch("plugin.main.time.time", return_value=200):
                    supervisor._parse_connection_line("[mic] connected: MicYou Android (192.0.2.9)", remember_clients=True)
                self.assertEqual(history_path.read_bytes(), original)
                with self.assertRaisesRegex(RuntimeError, "refusing to overwrite"):
                    supervisor.set_client_alias(valid["key"], "Kitchen")
                self.assertEqual(history_path.read_bytes(), original)
                self.assertEqual(supervisor.clear_client_history(), [])
                self.assertFalse(history_path.exists())
                self.assertTrue(supervisor.persistence_available)
        finally:
            if old is None:
                os.environ.pop("DECKY_PLUGIN_SETTINGS_DIR", None)
            else:
                os.environ["DECKY_PLUGIN_SETTINGS_DIR"] = old

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux guardian integration")
    async def test_modes_lifecycle_duplicate_and_exact_argv(self):
        for index, mode in enumerate(("wifi", "web"), start=1):
            result = await self.s.start_server(mode)
            self.assertEqual(result["status"], "running")
            with self.assertRaisesRegex(RuntimeError, "already running"):
                await self.s.start_server(mode)
            await self._wait_for_argv(index)
            await self.s.stop_server()
            self.assertEqual((await self.s.get_status())["status"], "stopped")
        self.assertEqual(self.log.read_text().splitlines(), ["serve --mode wifi --quiet", "serve --mode web --quiet"])

    async def test_invalid_mode_and_missing_package_are_errors(self):
        with self.assertRaises(ValueError):
            await self.s.start_server("other")
        self.assertEqual((await self.s.get_status())["status"], "stopped")
        self.s.executable.unlink()
        with self.assertRaisesRegex(RuntimeError, "package bin/micyou-cli"):
            await self.s.start_server("wifi")
        self.assertEqual((await self.s.get_status())["status"], "error")

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux guardian integration")
    async def test_fail_closed_alsa_guard_is_child_scoped_and_removed_on_stop(self):
        runtime = self.use_private_dependency()
        self.s.executable.write_text(
            "#!/usr/bin/env python3\nimport os,signal,sys,time\n"
            "open(%r,'w').write(os.environ.get('ALSA_CONFIG_PATH',''))\n"
            "print('Server started on port 8554',flush=True)\n"
            "signal.signal(signal.SIGINT,lambda *_:sys.exit(0))\n"
            "while True: time.sleep(.1)\n" % str(self.root / "alsa-config-path")
        )
        self.s.executable.chmod(0o755)
        with patch.object(self.s, "_pw_audio_route_snapshot", return_value="ready"):
            await self.s.start_server("wifi")
        config_path = Path((self.root / "alsa-config-path").read_text())
        self.assertTrue(config_path.is_file())
        self.assertTrue(config_path.is_relative_to(runtime))
        self.assertEqual(config_path.stat().st_mode & 0o777, 0o600)
        self.assertIn("pcm.!default { type null }", config_path.read_text())
        self.assertIn("pcm.pipewire { type null }", config_path.read_text())
        self.assertIsNone(os.environ.get("ALSA_CONFIG_PATH"))
        await self.s.stop_server()
        self.assertFalse(config_path.exists())
        self.assertEqual({p.name for p in runtime.iterdir()}, {".micyou-server.lock"})

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux guardian integration")
    async def test_unsafe_pipewire_route_stops_cli_before_start_returns(self):
        runtime = self.use_private_dependency()
        self.s.executable.write_text(
            "#!/usr/bin/env python3\nimport signal,sys,time\n"
            "print('Server started on port 8554',flush=True)\n"
            "signal.signal(signal.SIGINT,lambda *_:sys.exit(0))\n"
            "while True: time.sleep(.1)\n"
        )
        self.s.executable.chmod(0o755)
        with patch.object(self.s, "_pw_audio_route_snapshot", return_value="unsafe"):
            with self.assertRaisesRegex(RuntimeError, "stopped to prevent audio"):
                await self.s.start_server("wifi")
        status = await self.s.get_status()
        self.assertEqual(status["status"], "error")
        self.assertIn("stopped to prevent audio", status["error"])
        self.assertIsNone(self.s.process)
        self.assertEqual({p.name for p in runtime.iterdir()}, {".micyou-server.lock"})

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux guardian integration")
    async def test_connection_details_require_a_live_started_child(self):
        config_dir = self.root / "config/micyou"
        config_dir.mkdir(parents=True)
        (config_dir / "server.json").write_text(json.dumps({"port": 9561, "webPort": 9443}))
        with patch.dict(os.environ, {"XDG_CONFIG_HOME": str(config_dir.parent)}):
            self.assertIsNone(await self.s.get_connection_details("wifi"))
            await self.s.start_server("wifi")  # The fixture does not emit a readiness line.
            self.assertIsNone(await self.s.get_connection_details("wifi"))
            self.assertIsNone(await self.s.get_connection_details("web"))

    async def test_package_root_finds_binary_and_resources(self):
        original = os.environ.get("DECKY_PLUGIN_DIR")
        os.environ["DECKY_PLUGIN_DIR"] = str(self.root)
        try:
            supervisor = ServerSupervisor()
            self.assertEqual(supervisor.plugin_dir, self.root.resolve())
            self.assertEqual(supervisor.executable, self.root.resolve() / "bin/micyou-cli")
            supervisor._preflight()
        finally:
            if original is None:
                os.environ.pop("DECKY_PLUGIN_DIR", None)
            else:
                os.environ["DECKY_PLUGIN_DIR"] = original

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux guardian integration")
    async def test_requested_sigint_exit_is_not_reported_as_crash(self):
        script = chr(10).join([
            "#!/usr/bin/env python3",
            "print('[mic] connected: MicYou Android (192.0.2.32)', flush=True)",
            "import time",
            "time.sleep(10)",
            "",
        ])
        self.s.executable.write_text(script)
        self.s.executable.chmod(0o755)
        await self.s.start_server("wifi")
        for _ in range(200):
            if self.s.connection_state["state"] == "connected":
                break
            await asyncio.sleep(0.025)
        self.assertEqual(self.s.connection_state["ip"], "192.0.2.32")
        status = await asyncio.wait_for(self.s.stop_server(), timeout=5)
        self.assertEqual(status["status"], "stopped")
        self.assertIsNone(status["error"])
        self.assertEqual(status["connection"]["state"], "waiting")
        self.assertIsNone(self.s._stdout_task)

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux guardian integration")
    async def test_unexpected_nonzero_exit_is_error(self):
        self.s.executable.write_text("#!/usr/bin/env python3\nprint('[mic] connected: MicYou iOS (192.0.2.21)', flush=True)\nimport time\ntime.sleep(.4)\nraise SystemExit(7)\n")
        self.s.executable.chmod(0o755)
        await self.s.start_server("wifi")
        await asyncio.sleep(.9)
        self.assertIsNone(self.s.process)
        status = await self.s.get_status()
        self.assertEqual(status["status"], "error")
        self.assertEqual(status["error"], "MicYou CLI exited unexpectedly (code 7)")
        self.assertEqual(status["connection"]["state"], "disconnected")
        self.assertIsNone(status["connection"]["ip"])

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux guardian integration")
    async def test_stop_after_crashed_child_clears_connection_and_reader(self):
        script = chr(10).join([
            "#!/usr/bin/env python3",
            "print('[mic] connected: MicYou Android (192.0.2.31)', flush=True)",
            "import time",
            "time.sleep(.5)",
            "raise SystemExit(7)",
            "",
        ])
        self.s.executable.write_text(script)
        self.s.executable.chmod(0o755)
        await self.s.start_server("wifi")
        proc = self.s.process
        for _ in range(200):
            if self.s.connection_state["state"] == "connected":
                break
            await asyncio.sleep(0.025)
        self.assertEqual(self.s.connection_state["ip"], "192.0.2.31")
        await asyncio.wait_for(proc.wait(), timeout=2)
        status = await self.s.stop_server()
        self.assertEqual(status["status"], "error")
        self.assertEqual(status["connection"]["state"], "waiting")
        self.assertIsNone(status["connection"]["ip"])
        self.assertIsNone(self.s._stdout_task)

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux guardian integration")
    async def test_unload_kills_and_reaps_sigint_ignoring_child(self):
        self.s.executable.write_text("#!/usr/bin/env python3\nimport signal,time\nsignal.signal(signal.SIGINT, signal.SIG_IGN)\nopen(%r,'w').write('ready')\nwhile True: time.sleep(.1)\n" % str(self.root / "ignore.ready"))
        self.s.executable.chmod(0o755)
        plugin = Plugin()
        plugin.supervisor = self.s
        await plugin.start_server("wifi")
        for _ in range(200):
            if (self.root / "ignore.ready").exists():
                break
            await asyncio.sleep(0.025)
        else:
            self.fail("SIGINT-ignoring fake CLI did not become ready")
        proc = self.s.process
        await asyncio.wait_for(plugin._unload(), timeout=4)
        self.assertIsNone(self.s.process)
        self.assertIsNotNone(proc.returncode)
        self.assertEqual(proc.returncode, 128 + 9)  # Guardian encodes CLI signal exits.

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux guardian integration")
    async def test_unload_stops_owned_process(self):
        plugin = Plugin()
        plugin.supervisor = self.s
        await plugin.start_server("wifi")
        pid = self.s.process.pid
        await plugin._unload()
        self.assertIsNone(self.s.process)
        with self.assertRaises(ProcessLookupError):
            os.kill(pid, 0)


if __name__ == "__main__":
    unittest.main()
