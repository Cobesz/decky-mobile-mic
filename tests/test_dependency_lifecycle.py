import asyncio
import os
import tempfile
import threading
import unittest
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from plugin import main as backend


class FakeGuardian:
    def __init__(self):
        self.returncode = None
        self._done = asyncio.Event()
        self.stdin = Mock()
        self.stdin.close.side_effect = self._close
        self.stderr = Mock(readline=AsyncMock(return_value=b"started 123\n"))
        self.wait = AsyncMock(side_effect=self._wait)

    def _close(self):
        self.returncode = 0
        self._done.set()

    async def _wait(self):
        await self._done.wait()
        return self.returncode


class DependencyLifecycleTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory())).resolve()
        self.runtime = self.root / "data" / "plugin"
        self.settings = self.root / "settings" / "plugin"
        self.package = self.root / "plugins" / "plugin"
        for path in (self.runtime, self.settings, self.package):
            path.mkdir(parents=True)
        stack.enter_context(patch.dict(os.environ, {
            "DECKY_PLUGIN_RUNTIME_DIR": str(self.runtime),
            "DECKY_PLUGIN_SETTINGS_DIR": str(self.settings),
            "DECKY_PLUGIN_DIR": str(self.package),
            "DECKY_PLUGIN_LOG_DIR": str(self.root / "logs" / "plugin"),
        }))
        self.private = self.runtime / "micyou-dependency"
        self.installed = self.private / "verified-root"
        self.manager = Mock()
        self.manager.ensure.return_value = self.installed
        self.manager.verified_root.return_value = self.installed
        self.factory = stack.enter_context(patch.object(backend, "DependencyManager", return_value=self.manager))
        self.spawn = stack.enter_context(patch.object(backend.asyncio, "create_subprocess_exec", new_callable=AsyncMock))
        stack.enter_context(patch.object(backend, "pipewire_child_environment", side_effect=lambda env, uid: env))
        self.plugin = backend.Plugin()
        self.addAsyncCleanup(self.plugin._unload)

    async def ready(self):
        await self.plugin._main()
        await asyncio.wait_for(self.plugin.dependency.task, timeout=2)
        self.assertEqual(await self.plugin.get_dependency_status(), {"phase": "ready", "error": None, "retryable": False})

    async def wait_phase(self, phase):
        async def seek():
            while (await self.plugin.get_dependency_status())["phase"] != phase:
                await asyncio.sleep(.005)
        await asyncio.wait_for(seek(), timeout=2)

    async def test_real_verified_dependency_manager_enables_audio_route_guard(self):
        with patch.object(backend, "DependencyManager", backend._VerifiedDependencyManager):
            dependency = backend.DependencyLifecycle()
        self.assertIsInstance(dependency.manager, backend._VerifiedDependencyManager)
        self.assertTrue(dependency.require_private_audio_route)

    async def test_background_progress_gates_start_without_launching_any_binary(self):
        loop_thread = threading.get_ident()
        worker_threads = []
        release = threading.Event()
        self.addCleanup(release.set)

        def ensure(report, cancelled):
            worker_threads.append(threading.get_ident())
            report("downloading")
            if not release.wait(2):
                raise AssertionError("setup was not released")
            report("verifying")
            report("installing")
            return self.installed

        self.manager.ensure.side_effect = ensure
        try:
            await self.plugin._main()
            self.factory.assert_called_once_with(self.private, backend._LOCK_PATH)
            self.assertEqual((await self.plugin.get_dependency_status())["phase"], "preparing")
            await self.wait_phase("downloading")
            self.assertNotEqual(worker_threads, [loop_thread])
            with self.assertRaisesRegex(RuntimeError, "has not completed"):
                await self.plugin.start_server("wifi")
            await self.plugin.retry_dependency()
            self.manager.ensure.assert_called_once()
            self.manager.verified_root.assert_not_called()
            self.spawn.assert_not_awaited()
        finally:
            release.set()
        await self.wait_phase("ready")
        self.spawn.assert_not_awaited()

    async def test_retry_is_single_flight_and_only_for_actionable_failure(self):
        release = threading.Event()
        self.addCleanup(release.set)
        self.manager.ensure.side_effect = backend.DependencyError("Check Wi-Fi and retry.", retryable=True)
        await self.plugin._main()
        await self.wait_phase("error")
        self.assertEqual(await self.plugin.get_dependency_status(), {
            "phase": "error", "error": "Check Wi-Fi and retry.", "retryable": True,
        })

        def retry(report, cancelled):
            report("installing")
            if not release.wait(2):
                raise AssertionError("retry was not released")
            raise backend.DependencyError("This device is unsupported.", retryable=False)

        self.manager.ensure.side_effect = retry
        try:
            statuses = await asyncio.gather(*(self.plugin.retry_dependency() for _ in range(8)))
            self.assertTrue(all(not status["retryable"] for status in statuses))
            await self.wait_phase("installing")
            self.assertEqual(self.manager.ensure.call_count, 2)
        finally:
            release.set()
        await self.wait_phase("error")
        self.assertFalse((await self.plugin.retry_dependency())["retryable"])
        self.assertEqual(self.manager.ensure.call_count, 2)
        self.spawn.assert_not_awaited()

    async def test_missing_runtime_does_not_fall_back_to_package(self):
        del os.environ["DECKY_PLUGIN_RUNTIME_DIR"]
        await self.plugin._main()
        status = await self.plugin.retry_dependency()
        self.assertEqual(status["phase"], "error")
        self.assertFalse(status["retryable"])
        self.assertIn("runtime directory", status["error"])
        with self.assertRaisesRegex(RuntimeError, "runtime directory"):
            await self.plugin.start_server("web")
        self.factory.assert_not_called()
        self.spawn.assert_not_awaited()

    async def test_start_rechecks_installed_tree_and_never_repairs_on_start(self):
        await self.ready()
        self.manager.verified_root.side_effect = backend.DependencyError("MicYou files changed. Retry setup.", retryable=True)
        with self.assertRaisesRegex(backend.DependencyError, "files changed"):
            await self.plugin.start_server("wifi")
        self.manager.verified_root.assert_called_once_with()
        self.manager.ensure.assert_called_once()
        self.spawn.assert_not_awaited()
        self.assertTrue((await self.plugin.get_dependency_status())["retryable"])

    async def test_verified_start_uses_runtime_path_and_active_retry_does_not_repair(self):
        await self.ready()
        child = self.guardian_fixture()
        self.spawn.return_value = child
        with patch.object(backend.sys, "platform", "linux"), \
                patch.object(self.plugin.supervisor, "_pw_audio_route_snapshot", return_value="ready"):
            self.assertEqual((await self.plugin.start_server("web"))["status"], "running")
        args = self.spawn.await_args.args
        self.assertEqual(args[:4], ("/usr/bin/python3", "-I", "-S", "-B"))
        self.assertEqual(Path(args[4]).name, "server_guardian.py")
        info = self.runtime.stat()
        self.assertEqual(args[5:], (str(self.runtime), str(info.st_dev), str(info.st_ino),
                                    str(self.installed / "bin/micyou-cli"), "serve", "--mode", "web", "--quiet"))
        child.stdin.write.assert_called_once_with(b"S")
        self.manager.verified_root.assert_called_once_with()
        # Even a stale retryable error must not trigger repair for a live child.
        self.plugin.dependency._fail("stale status", retryable=True)
        self.assertFalse((await self.plugin.retry_dependency())["retryable"])
        self.manager.ensure.assert_called_once()
        await self.plugin._unload()
        child.stdin.close.assert_called_once()
        self.assertIsNone(self.plugin.supervisor.process)
        child.wait.assert_awaited()

    @staticmethod
    def guardian_fixture():
        return FakeGuardian()

    async def test_frozen_linux_child_uses_system_library_path_and_keeps_pipewire(self):
        await self.ready()
        for frozen, original, expected in ((True, None, None), (True, "/system/lib", "/system/lib"), (False, None, "/decky/_internal")):
            with self.subTest(frozen=frozen, original=original):
                self.spawn.return_value = self.guardian_fixture()
                with patch.object(backend.sys, "platform", "linux"), \
                        patch.object(backend.sys, "frozen", frozen, create=True), \
                        patch.object(self.plugin.supervisor, "_pw_audio_route_snapshot", return_value="ready"), \
                        patch.dict(os.environ):
                    os.environ.update(LD_LIBRARY_PATH="/decky/_internal", PIPEWIRE_REMOTE="test-pipewire")
                    os.environ.pop("LD_LIBRARY_PATH_ORIG", None)
                    if original is not None:
                        os.environ["LD_LIBRARY_PATH_ORIG"] = original
                    try:
                        await self.plugin.start_server("web")
                        env = self.spawn.await_args.kwargs["env"]
                        self.assertEqual(env.get("LD_LIBRARY_PATH"), expected)
                        self.assertNotIn("LD_LIBRARY_PATH_ORIG", env)
                        self.assertEqual(env["PIPEWIRE_REMOTE"], "test-pipewire")
                        self.assertEqual(os.environ["LD_LIBRARY_PATH"], "/decky/_internal")
                    finally:
                        await self.plugin.stop_server()

    async def test_unload_during_start_verification_prevents_launch(self):
        await self.ready()
        verifying = threading.Event()
        release = threading.Event()

        def verify():
            verifying.set()
            if not release.wait(2):
                raise AssertionError("verification was not released")
            return self.installed

        self.manager.verified_root.side_effect = verify
        start = asyncio.create_task(self.plugin.start_server("wifi"))
        unload = None
        try:
            self.assertTrue(await asyncio.to_thread(verifying.wait, 1))
            unload = asyncio.create_task(self.plugin._unload())
            await self.wait_phase("closed")
        finally:
            release.set()
        with self.assertRaisesRegex(RuntimeError, "unloading"):
            await start
        await unload
        self.spawn.assert_not_awaited()

    async def test_cancelled_spawn_never_arms_guardian(self):
        await self.ready()
        child = self.guardian_fixture()
        entered, release, closed = asyncio.Event(), asyncio.Event(), asyncio.Event()
        child.stdin.close.side_effect = closed.set

        async def late_spawn(*args, **kwargs):
            entered.set()
            await release.wait()
            return child

        self.spawn.side_effect = late_spawn
        with patch.object(backend.sys, "platform", "linux"):
            operation = asyncio.create_task(self.plugin.start_server("wifi"))
            try:
                await asyncio.wait_for(entered.wait(), 2)
                operation.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await operation
            finally:
                release.set()
            await asyncio.wait_for(closed.wait(), 2)
        child.stdin.write.assert_not_called()
        self.assertIsNone(self.plugin.supervisor.process)

    async def test_unload_cancels_worker_and_uninstall_only_removes_private_runtime(self):
        self.private.mkdir()
        (self.private / "worker-data").touch()
        history = self.settings / "micyou-client-history.json"
        history.write_text('{"version":1,"clients":[]}', encoding="utf-8")
        unrelated = self.runtime / "other-data"
        unrelated.write_text("keep", encoding="utf-8")
        (self.private / "unrelated-link").symlink_to(self.settings, target_is_directory=True)
        cancelled_seen = threading.Event()

        def ensure(report, cancelled):
            report("downloading")
            if not cancelled.wait(2):
                raise AssertionError("unload did not signal the worker")
            cancelled_seen.set()
            report("installing")
            return self.installed

        self.manager.ensure.side_effect = ensure
        await self.plugin._main()
        await self.wait_phase("downloading")
        await self.plugin._unload()
        self.assertTrue(cancelled_seen.is_set())
        self.assertTrue(self.plugin.dependency.task.done())
        self.assertEqual((await self.plugin.retry_dependency())["phase"], "closed")
        self.assertTrue(self.private.exists())
        await self.plugin._uninstall()
        self.assertFalse(self.private.exists())
        self.assertTrue(history.is_file())
        self.assertTrue(unrelated.is_file())
        self.assertTrue(self.package.is_dir())
        self.spawn.assert_not_awaited()
