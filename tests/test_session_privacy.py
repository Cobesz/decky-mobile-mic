import asyncio
import json
import os
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from plugin.main import Plugin


class SessionPrivacyTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        root = Path(stack.enter_context(tempfile.TemporaryDirectory())).resolve()
        self.history_path = root / "micyou-client-history.json"
        runtime = root.parent / (root.name + "-runtime")
        runtime.mkdir()
        self.addCleanup(runtime.rmdir)
        stack.enter_context(patch.dict(os.environ, {
            "DECKY_PLUGIN_SETTINGS_DIR": str(root), "DECKY_PLUGIN_RUNTIME_DIR": str(runtime),
        }))
        manager = Mock()
        manager.ensure.return_value = root
        manager.verified_root.return_value = root
        stack.enter_context(patch("plugin.main.DependencyManager", return_value=manager))
        self.plugin = Plugin()
        await self.plugin._main()
        self.addAsyncCleanup(self.plugin._unload)
        await asyncio.wait_for(self.plugin.dependency.task, timeout=2)
        self.supervisor = self.plugin.supervisor
        stack.enter_context(patch.object(self.supervisor, "_preflight"))
        stack.enter_context(patch("plugin.main.pipewire_child_environment", side_effect=lambda env, uid: env))
        self.spawn = stack.enter_context(patch.object(self.supervisor, "_spawn_guardian", side_effect=self.fake_child))
        self.addAsyncCleanup(self.finish_child)

    class FakeProcess:
        def __init__(self, write_fd=None):
            self.returncode = None
            self.stdin = Mock()
            self.stderr = Mock(readline=AsyncMock(return_value=b"started 123\n"))
            self._done = asyncio.Event()
            self._write_fd = os.dup(write_fd) if write_fd is not None else None

        async def wait(self):
            await self._done.wait()
            return self.returncode

        def exit(self, code=0):
            self.returncode = code
            if self._write_fd is not None:
                os.close(self._write_fd)
                self._write_fd = None
            self._done.set()

    async def fake_child(self, *args, **kwargs):
        fds = kwargs.get("pass_fds") or ()
        return self.FakeProcess(fds[1] if len(fds) == 2 else None)

    async def finish_child(self):
        proc = self.supervisor.process
        if proc is not None:
            proc.exit(0)
        await self.plugin.stop_server()

    async def report(self, line):
        self.supervisor._output_reader.feed_data(line.encode() + b"\n")
        self.supervisor._output_reader.feed_eof()
        await asyncio.wait_for(self.supervisor._stdout_task, timeout=1)
        return (await self.plugin.get_status())["connection"]

    async def test_default_native_and_web_keep_live_status_without_creating_history(self):
        for mode, line, field, value in (
            ("wifi", "[mic] connected: MicYou Android (192.0.2.9)", "ip", "192.0.2.9"),
            ("web", "[web] clients: 1", "count", 1),
        ):
            with self.subTest(mode=mode):
                await self.plugin.start_server(mode)
                self.assertEqual((await self.report(line))[field], value)
                self.assertEqual(await self.plugin.get_client_history(), [])
                self.assertFalse(self.history_path.exists())
                await self.finish_child()

    async def test_opt_in_persists_only_for_that_launch_and_preserves_existing_rows(self):
        await self.plugin.start_server("wifi", True)
        await self.report("[mic] connected: MicYou iOS (192.0.2.2)")
        rows = await self.plugin.get_client_history()
        await self.plugin.set_client_alias(rows[0]["key"], "Phone")
        saved = self.history_path.read_bytes()
        self.assertEqual(self.history_path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(json.loads(saved)["clients"][0]["ip"], "192.0.2.2")
        await self.finish_child()

        await self.plugin.start_server("wifi")
        with self.assertRaisesRegex(RuntimeError, "already running"):
            await self.plugin.start_server("wifi", True)
        await self.report("[mic] connected: MicYou iOS (192.0.2.3)")
        self.assertEqual(self.history_path.read_bytes(), saved)
        self.assertEqual([row["alias"] for row in await self.plugin.get_client_history()], ["Phone"])
        await self.finish_child()

        await self.plugin.start_server("web", True)
        await self.report("[web] clients: 2")
        await self.finish_child()
        opted_in = self.history_path.read_bytes()
        self.assertEqual([row["client_type"] for row in json.loads(opted_in)["clients"]], ["native", "web"])
        await self.plugin.start_server("web", False)
        await self.report("[web] clients: 3")
        self.assertEqual(self.history_path.read_bytes(), opted_in)
        self.assertEqual(await self.plugin.clear_client_history(), [])
        self.assertFalse(self.history_path.exists())

    async def test_clear_does_not_change_live_status_or_this_launchs_opt_in(self):
        await self.plugin.start_server("web", True)
        proc = self.supervisor.process
        self.supervisor._output_reader.feed_data(b"[web] clients: 1\n")
        for _ in range(100):
            if self.history_path.exists():
                break
            await asyncio.sleep(0.001)
        self.assertTrue(self.history_path.exists())
        self.assertEqual(await self.plugin.clear_client_history(), [])
        self.assertFalse(self.history_path.exists())
        self.assertEqual((await self.plugin.get_status())["connection"]["count"], 1)
        self.assertEqual((await self.report("[web] clients: 2"))["count"], 2)
        rows = json.loads(self.history_path.read_bytes())["clients"]
        self.assertEqual([row["key"] for row in rows], ["web"])
        self.assertFalse({"ip", "count"} & rows[0].keys())

    async def test_restart_retires_reader_of_exited_opted_in_child(self):
        await self.plugin.start_server("wifi", True)
        old = self.supervisor.process
        old_reader = self.supervisor._stdout_task
        old.exit(0)
        await self.plugin.start_server("web")
        self.assertTrue(old_reader.done())
        self.assertEqual((await self.report("[web] clients: 1"))["client_type"], "web")
        self.assertFalse(self.history_path.exists())

    async def test_non_boolean_does_not_spawn_or_write(self):
        for value in ("true", 1, None):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "must be a boolean"):
                await self.plugin.start_server("wifi", value)
        self.spawn.assert_not_called()
        self.assertFalse(self.history_path.exists())


class SessionPrivacyUiContractTests(unittest.TestCase):
    def test_ui_defaults_to_no_history_and_keeps_stop_available(self):
        source = (Path(__file__).parents[1] / "src" / "index.tsx").read_text(encoding="utf-8")

        self.assertIn("[rememberClients, setRememberClients] = useState(false)", source)
        handler = source.split("const toggleServer =", 1)[1].split("const connection =", 1)[0]
        self.assertLess(handler.index("action(stopServer)"), handler.index("if (!mode) return"))
        self.assertLess(handler.index("setRememberClients(false)"), handler.index("startServer(mode, saveHistory)"))
        self.assertIn("rememberClients && status.history_persistence_available", handler)
