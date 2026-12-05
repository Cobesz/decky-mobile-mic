"""Linux process-only tests: synthetic CLI, helpers, and a loopback listener."""

import asyncio
import errno
import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from textwrap import dedent

ROOT = Path(__file__).resolve().parents[1]
BACKEND = dedent('''
    import asyncio, json, sys
    from pathlib import Path
    from types import SimpleNamespace
    from plugin.main import ServerSupervisor

    async def main():
        root = Path(sys.argv[1])
        runtime = root / "runtime"
        st = runtime.stat()

        async def verified():
            return root / "payload"

        dependency = SimpleNamespace(verified_root=verified, runtime_dir=runtime, closed=False,
                                     runtime_identity=(st.st_dev, st.st_ino))
        supervisor = ServerSupervisor(root / sys.argv[2], dependency=dependency)
        try:
            status = await supervisor.start_server("wifi")
        except RuntimeError as err:
            print(json.dumps({"error": str(err)}), flush=True)
            return
        print(json.dumps(dict(status, supervisor_pid=supervisor.process.pid)), flush=True)
        while await asyncio.to_thread(sys.stdin.buffer.read, 1) == b"S":
            print(json.dumps(await supervisor.get_status()), flush=True)
        await supervisor.stop_server()

    asyncio.run(main())
''')
LISTENER = dedent('''
    import json, os, signal, socket, sys, time
    from pathlib import Path

    root = Path(sys.argv[1])
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", int(sys.argv[2])))
        sock.listen()
        tmp = root / "listener.tmp"
        tmp.write_text(json.dumps({"pid": os.getpid(), "port": sock.getsockname()[1]}))
        tmp.rename(root / "listener.json")
        while True:
            time.sleep(.1)
''')
CLI = dedent('''
    import os, signal, subprocess, sys, time
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    behavior = os.environ["FIXTURE_BEHAVIOR"]

    def stop(*_):
        # A dead backend must not break CLI stdout before graceful cleanup.
        print("synthetic cleanup output", flush=True)
        (root / "sigint").touch()
        if behavior == "graceful":
            while not (root / "release").exists():
                time.sleep(.02)
            (root / "grace-complete").touch()
            raise SystemExit(0)

    signal.signal(signal.SIGINT, stop)
    (root / "ready").touch()
    with (root / "launches").open("a") as log:
        print(os.getpid(), file=log)
    subprocess.Popen([sys.executable, str(root / "listener.py"), str(root), os.environ["FIXTURE_PORT"]])
    while True:
        if (root / "exit-7").exists():
            raise SystemExit(7)
        time.sleep(.02)
''')


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux guardian integration")
class ServerGuardianTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        storage = tempfile.TemporaryDirectory()
        self.addCleanup(storage.cleanup)
        self.root = Path(storage.name)
        (self.root / "runtime").mkdir(mode=0o700)
        (self.root / "xdg-runtime").mkdir(mode=0o700)
        (self.root / "listener.py").write_text(LISTENER, encoding="utf-8")
        (self.root / "payload/bin").mkdir(parents=True)
        cli = self.root / "payload/bin/micyou-cli"
        cli.write_text(f"#!{sys.executable}\n" + CLI, encoding="utf-8")
        cli.chmod(0o700)
        self.children = []
        self.addAsyncCleanup(self.reap_fixtures)

    async def reap_fixtures(self):
        (self.root / "release").touch()
        for child in self.children:
            if child.stdin is not None:
                child.stdin.close()
            try:
                await asyncio.wait_for(child.wait(), 5)
            except asyncio.TimeoutError:
                child.kill()
                await child.wait()

    async def until(self, probe, seconds=5):
        async def poll():
            while not (result := probe()):
                await asyncio.sleep(.02)
            return result
        return await asyncio.wait_for(poll(), seconds)

    async def launch(self, behavior="graceful", port=0, package="old-package"):
        env = dict(os.environ, XDG_RUNTIME_DIR=str(self.root / "xdg-runtime"),
                   FIXTURE_BEHAVIOR=behavior, FIXTURE_PORT=str(port))
        child = await asyncio.create_subprocess_exec(
            sys.executable, "-B", "-c", BACKEND, str(self.root), package, cwd=ROOT, env=env,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        )
        self.children.append(child)
        result = json.loads(await asyncio.wait_for(child.stdout.readline(), 5))
        return child, result

    async def listener(self):
        path = self.root / "listener.json"
        return json.loads(await self.until(lambda: path.read_text() if path.exists() else None))

    async def status(self, backend):
        backend.stdin.write(b"S")
        await backend.stdin.drain()
        return json.loads(await asyncio.wait_for(backend.stdout.readline(), 5))

    @staticmethod
    def is_open(port):
        with socket.socket() as sock:
            # Probe whether a listening socket still owns the endpoint,
            # without opening a connection that would leave a TIME_WAIT socket.
            try:
                sock.bind(("127.0.0.1", port))
            except OSError as err:
                if err.errno != errno.EADDRINUSE:
                    raise
                return True
            return False

    def launches(self):
        return list(map(int, (self.root / "launches").read_text().splitlines()))

    async def test_backend_sigkill_rejects_duplicate_then_allows_reload(self):
        sentinel = await asyncio.create_subprocess_exec(sys.executable, "-c", "import time; time.sleep(20)",
                                                        stdin=subprocess.PIPE, start_new_session=True)
        self.addAsyncCleanup(self.kill_sentinel, sentinel)
        backend, reply = await self.launch()
        self.assertEqual(reply["status"], "running")
        guardian = reply["supervisor_pid"]
        old = await self.listener()
        cli, = self.launches()
        self.assertTrue(self.is_open(old["port"]))

        backend.kill()
        self.assertEqual(await asyncio.wait_for(backend.wait(), 2), -signal.SIGKILL)
        await self.until((self.root / "sigint").exists)
        self.assertTrue(self.is_open(old["port"]))
        _, duplicate = await self.launch(package="replacement-package")
        self.assertIn("already running or stopping", duplicate["error"])
        self.assertEqual(self.launches(), [cli])

        (self.root / "release").touch()
        await self.until((self.root / "grace-complete").exists)
        await self.until(lambda: not self.is_open(old["port"]))
        await self.until(lambda: all(not Path(f"/proc/{pid}").exists() for pid in (guardian, cli, old["pid"])))
        self.assertIsNone(sentinel.returncode)

        (self.root / "listener.json").unlink()
        replacement, reply = await self.launch(port=old["port"], package="replacement-package")
        self.assertEqual(reply["status"], "running")
        new = await self.listener()
        self.assertEqual(new["port"], old["port"])
        self.assertNotEqual(new["pid"], old["pid"])
        replacement.stdin.close()
        self.assertEqual(await asyncio.wait_for(replacement.wait(), 5), 0)
        self.assertFalse(self.is_open(old["port"]))

    async def test_backend_sigkill_escalates_when_cli_does_not_stop(self):
        backend, reply = await self.launch(behavior="ignore")
        self.assertEqual(reply["status"], "running")
        listener = await self.listener()
        cli, = self.launches()
        backend.kill()
        self.assertEqual(await asyncio.wait_for(backend.wait(), 2), -signal.SIGKILL)
        await self.until((self.root / "sigint").exists)
        await self.until(lambda: not self.is_open(listener["port"]))
        await self.until(lambda: all(not Path(f"/proc/{pid}").exists() for pid in (cli, listener["pid"])))
        self.assertFalse((self.root / "grace-complete").exists())

    async def test_natural_cli_exit_reaps_listener_while_backend_is_alive(self):
        backend, reply = await self.launch()
        self.assertEqual(reply["status"], "running")
        listener = await self.listener()
        (self.root / "exit-7").touch()
        await self.until(lambda: not self.is_open(listener["port"]))
        await self.until(lambda: not Path(f"/proc/{listener['pid']}").exists())
        self.assertIsNone(backend.returncode)
        self.assertFalse((self.root / "sigint").exists())

    async def test_guardian_sigkill_reaps_cli_and_helper_and_allows_restart(self):
        sentinel = await asyncio.create_subprocess_exec(sys.executable, "-c", "import time; time.sleep(20)",
                                                        start_new_session=True)
        self.addAsyncCleanup(self.kill_sentinel, sentinel)
        backend, reply = await self.launch(behavior="ignore")
        self.assertEqual(reply["status"], "running")
        guardian = reply["supervisor_pid"]
        listener = await self.listener()
        cli, = self.launches()

        await self.until((self.root / "ready").exists)
        os.kill(guardian, signal.SIGKILL)
        self.assertIsNone(backend.returncode)
        # The backend survives its guardian and must close the orphaned
        # CLI session instead of leaving the listener and helper behind.
        await self.until(lambda: not self.is_open(listener["port"]), 8)
        await self.until(lambda: all(not Path(f"/proc/{pid}").exists() for pid in (cli, listener["pid"])), 8)
        self.assertIsNone(sentinel.returncode)
        current = await self.status(backend)
        self.assertEqual(current["status"], "error")
        self.assertIsNone(current["mode"])
        self.assertIn("guardian", current["error"])

        (self.root / "listener.json").unlink()
        replacement, reply = await self.launch(port=listener["port"], package="replacement-package")
        self.assertEqual(reply["status"], "running")
        replacement.stdin.close()
        self.assertEqual(await asyncio.wait_for(replacement.wait(), 5), 0)
        self.assertFalse(self.is_open(listener["port"]))

    async def test_guardian_sigkill_sends_sigint_for_graceful_cleanup(self):
        backend, reply = await self.launch(behavior="graceful")
        self.assertEqual(reply["status"], "running")
        guardian = reply["supervisor_pid"]
        listener = await self.listener()
        cli, = self.launches()

        await self.until((self.root / "ready").exists)
        os.kill(guardian, signal.SIGKILL)
        # PDEATHSIG must deliver SIGINT to the CLI, not only a later force-kill.
        await self.until((self.root / "sigint").exists, 2)
        (self.root / "release").touch()
        await self.until((self.root / "grace-complete").exists, 5)
        await self.until(lambda: not self.is_open(listener["port"]), 5)
        await self.until(lambda: all(not Path(f"/proc/{pid}").exists() for pid in (cli, listener["pid"])), 5)
        current = await self.status(backend)
        self.assertEqual(current["status"], "error")

    async def test_eof_without_start_does_not_spawn(self):
        runtime = self.root / "runtime"
        info = runtime.stat()
        guardian = await asyncio.create_subprocess_exec(
            "/usr/bin/python3", "-I", "-S", "-B", str(ROOT / "plugin/server_guardian.py"),
            str(runtime), str(info.st_dev), str(info.st_ino), str(self.root / "payload/bin/micyou-cli"),
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            start_new_session=True,
        )
        self.children.append(guardian)
        guardian.stdin.close()
        self.assertEqual(await asyncio.wait_for(guardian.wait(), 3), 1)
        self.assertFalse((self.root / "launches").exists())

    async def test_unsafe_lock_does_not_follow_symlink_or_spawn(self):
        target = self.root / "unrelated"
        target.write_text("untouched")
        (self.root / "runtime/.micyou-server.lock").symlink_to(target)
        _, reply = await self.launch()
        self.assertIn("Could not start", reply["error"])
        self.assertEqual(target.read_text(), "untouched")
        self.assertFalse((self.root / "launches").exists())

    @staticmethod
    async def kill_sentinel(child):
        if child.stdin is not None:
            child.stdin.close()
        if child.returncode is None:
            child.kill()
        await child.wait()
