"""Display-only argv contract; opt in to a private, hardware-free PipeWire graph."""

import json
import os
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from plugin.server_guardian import _audio_label_environment

ROOT = Path(__file__).resolve().parents[1]
# Pinned MicYou v2.2.3's exact Command::new("pw-loopback") arguments.
CAPTURE = '--capture-props={"node.target": "MicYouVirtualSink", "media.class": "Stream/Input/Audio", "stream.capture.sink": true}'
SOURCE = '--playback-props={"node.name": "MicYouVirtualMic", "node.description": "MicYouVirtualMic", "media.class": "Audio/Source"}'
MONITOR = '--playback-props={"media.class": "Stream/Output/Audio"}'
LABEL = "Decky Mobile Mic"
LABEL_PROPS = dict.fromkeys(("node.description", "node.nick", "media.name"), LABEL)


class AudioLabelArguments(unittest.TestCase):
    def test_only_exact_mic_command_gets_new_labels(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bin_dir = root / "bin with 'quote"
            bin_dir.mkdir()
            exe = bin_dir / "pw-loopback"
            exe.write_text(f"#!{sys.executable}\nimport json, sys\nprint(json.dumps(sys.argv[1:]))\n")
            exe.chmod(0o700)
            parent = {"PATH": str(bin_dir), "PIPEWIRE_REMOTE": "preserved"}
            runtime = root / "runtime"
            runtime.mkdir()
            with _audio_label_environment(str(runtime), parent) as env:
                helper_dir = Path(env["PATH"].split(os.pathsep)[0])
                self.assertEqual(list(helper_dir.iterdir()), [helper_dir / "pw-loopback"])
                self.assertEqual(env["PIPEWIRE_REMOTE"], "preserved")
                self.assertEqual(parent["PATH"], str(bin_dir))
                for args in ((CAPTURE, SOURCE), (CAPTURE, MONITOR), (CAPTURE, SOURCE, "--help"),
                             (CAPTURE.replace("MicYouVirtualSink", "DifferentSink"), SOURCE),
                             (CAPTURE, SOURCE.replace("Audio/Source", "Audio/Sink")), ("--version",)):
                    with self.subTest(args=args):
                        result = json.loads(subprocess.check_output(["pw-loopback", *args], env=env))
                        if args == (CAPTURE, SOURCE):
                            self.assertEqual(result[0], CAPTURE)
                            props = json.loads(result[1].removeprefix("--playback-props="))
                            self.assertEqual(props, {"node.name": "MicYouVirtualMic", "media.class": "Audio/Source",
                                                     **LABEL_PROPS})
                        else:
                            self.assertEqual(result, list(args))
            self.assertEqual(list(runtime.iterdir()), [])

    def test_failed_shim_setup_preserves_original_environment(self):
        parent = {"PATH": "/usr/bin"}
        with tempfile.TemporaryDirectory() as root:
            with patch("plugin.server_guardian.shutil.which", return_value="/usr/bin/pw-loopback"), \
                 patch("plugin.server_guardian.tempfile.TemporaryDirectory", side_effect=PermissionError):
                with _audio_label_environment(root, parent) as env:
                    self.assertIs(env, parent)

    @unittest.skipUnless(getattr(os, "ST_NOEXEC", 0), "requires ST_NOEXEC")
    def test_noexec_runtime_does_not_shadow_host_tool(self):
        parent = {"PATH": "/usr/bin"}
        with tempfile.TemporaryDirectory() as root:
            with patch("plugin.server_guardian.shutil.which", return_value="/usr/bin/pw-loopback"), \
                 patch("plugin.server_guardian.os.statvfs", return_value=SimpleNamespace(f_flag=os.ST_NOEXEC)):
                with _audio_label_environment(root, parent) as env:
                    self.assertIs(env, parent)
                    self.assertEqual(list(Path(root).iterdir()), [])


@unittest.skipUnless(os.environ.get("DECKY_ISOLATED_PIPEWIRE_TEST") == "1", "requires isolated PipeWire container")
class AudioLabelPipeWire(unittest.TestCase):
    def wait_for(self, probe):
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            if answer := probe():
                return answer
            time.sleep(.05)
        self.fail(f"Timed out: {probe.__name__}")

    def start(self, command, **options):
        child = subprocess.Popen(command, env=self.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **options)
        self.addCleanup(self.reap, child)
        return child

    @staticmethod
    def reap(child):
        if child.poll() is None:
            child.kill()
        child.communicate(timeout=5)

    def query(self, *args):
        try:
            return subprocess.check_output(args, env=self.env, stderr=subprocess.DEVNULL, timeout=2).decode()
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            return ""

    def graph(self):
        return json.loads(self.query("pw-dump") or "[]")

    def pulse(self):
        return json.loads(self.query("pactl", "--format=json", "list", "sources") or "[]")

    def named_nodes(self, name):
        return [o for o in self.graph() if o.get("info", {}).get("props", {}).get("node.name") == name]

    def named_sources(self, name):
        return [s for s in self.pulse() if s["name"] == name]

    def assert_display_properties(self, node, source):
        props = node["info"]["props"]
        self.assertEqual({key: props.get(key) for key in LABEL_PROPS}, LABEL_PROPS)
        self.assertEqual(props["node.name"], "MicYouVirtualMic")
        self.assertEqual(props["media.class"], "Audio/Source")
        self.assertNotIn("device.description", props)
        self.assertNotIn("device.id", props)
        self.assertEqual(source["description"], LABEL)
        self.assertEqual(source["properties"]["device.description"], LABEL)
        self.assertEqual(source["properties"]["node.nick"], LABEL)
        self.assertEqual(source["properties"]["media.name"], LABEL)
        self.assertEqual(int(source["properties"]["object.id"]), node["id"])
        inspect = self.query("wpctl", "inspect", str(node["id"]))
        for key in LABEL_PROPS:
            self.assertIn(f'{key} = "{LABEL}"', inspect)

    def setUp(self):
        self.assertFalse(Path("/dev/snd").exists(), "Never run this test with access to hardware")
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.runtime = Path(scratch.name)
        self.env = {"PATH": os.defpath, "HOME": scratch.name, "XDG_RUNTIME_DIR": scratch.name,
                    "XDG_CONFIG_HOME": scratch.name, "PIPEWIRE_REMOTE": "pipewire-0",
                    "PULSE_SERVER": f"unix:{scratch.name}/pulse/native",
                    "DBUS_SESSION_BUS_ADDRESS": os.environ["DBUS_SESSION_BUS_ADDRESS"]}
        self.start(["pipewire"])
        self.wait_for(lambda: (self.runtime / "pipewire-0").is_socket())
        self.start(["wireplumber"])
        self.start(["pipewire-pulse"])
        self.wait_for(lambda: self.query("pactl", "info"))

    def test_label_ownership_and_exit_paths(self):
        # Unrelated source with the old description must never be relabeled, even
        # while there is an alias with the same description it used to have.
        sentinel = self.start(["pw-loopback", CAPTURE, SOURCE.replace('"node.name": "MicYouVirtualMic"',
                                                                    '"node.name": "isolated-sentinel"')])
        self.wait_for(lambda: any(s["name"] == "isolated-sentinel" for s in self.pulse()))
        sink = self.create_fixture_sink()
        for how in ("stop", "backend SIGKILL", "backend SIGKILL / forced CLI stop"):
            with self.subTest(how=how):
                self.exercise_lifetime(how, sink)
        self.assertIsNone(sentinel.poll())
        self.assertEqual([s["description"] for s in self.pulse() if s["name"] == "isolated-sentinel"], ["MicYouVirtualMic"])

    @unittest.skipUnless(os.environ.get("DECKY_PINNED_MICYOU_APPIMAGE"), "requires the pinned official AppImage")
    def test_verified_cli_wifi_and_web(self):
        from plugin import dependency

        self.assertNotEqual(os.geteuid(), 0)
        self.assertEqual({p.name for p in Path("/sys/class/net").iterdir()}, {"lo"}, "container must use --network none")
        image = Path(os.environ["DECKY_PINNED_MICYOU_APPIMAGE"])

        class OfflineDependency(dependency.DependencyManager):
            def _download(self, work, cancelled):
                # Replace only the HTTPS transfer. Keep production hash checks,
                # extraction, allowlist, activation and native preflight.
                with dependency._fd(dependency._IMAGE, dependency._NEW, parent=work) as fd, \
                     os.fdopen(os.dup(fd), "wb") as out, image.open("rb") as inp:
                    shutil.copyfileobj(inp, out)

        runtime = self.runtime / "cache"
        dep = OfflineDependency(runtime, ROOT / "upstream/artifact-lock.json")
        with patch.dict(os.environ, self.env, clear=True):
            cli = dep.ensure(lambda _: None, threading.Event()) / "bin/micyou-cli"
        self.assertEqual(self.query(cli, "--version").strip(), "micyou-cli 2.2.3")
        original = "isolated-original-default"
        self.start(["pw-loopback", CAPTURE, SOURCE.replace('"node.name": "MicYouVirtualMic"',
                                                          f'"node.name": "{original}"')])
        self.wait_for(lambda: self.named_sources(original))
        subprocess.run(["pactl", "set-default-source", original], env=self.env, check=True, timeout=2)
        default = lambda: self.query("pactl", "get-default-source").strip()
        self.wait_for(lambda: default() == original)
        info = runtime.stat()
        for mode in ("wifi", "web"):
            with self.subTest(mode=mode):
                command = ["/usr/bin/python3", "-I", "-S", "-B", str(ROOT / "plugin/server_guardian.py"),
                           str(runtime), str(info.st_dev), str(info.st_ino), cli, "serve", "--mode", mode, "--quiet"]
                guardian = subprocess.Popen(command, env={**self.env, "DECKY_MICYOU_STDOUT_FD": "1",
                                                             "DECKY_MICYOU_DRAIN_FD": "-1"},
                                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                self.addCleanup(self.reap, guardian)
                guardian.stdin.write(b"S")
                guardian.stdin.flush()
                try:
                    self.assertTrue(select.select([guardian.stderr], [], [], 5)[0])
                    started = guardian.stderr.readline()
                    self.assertRegex(started, rb"^started [0-9]+\n$")
                    cli_pid = int(started.split()[1])
                    output = bytearray()

                    def ready():
                        if select.select([guardian.stdout], [], [], .1)[0]:
                            output.extend(os.read(guardian.stdout.fileno(), 4096))
                        return b"Press Ctrl+C to stop" in output

                    self.wait_for(ready)
                    (node,) = self.wait_for(lambda: self.named_nodes("MicYouVirtualMic"))
                    (source,) = self.wait_for(lambda: self.named_sources("MicYouVirtualMic"))
                    self.assert_display_properties(node, source)
                    self.wait_for(lambda: default() == "MicYouVirtualMic")
                    (sink,) = self.wait_for(lambda: self.named_nodes("MicYouVirtualSink"))
                    helper_pid = self.assert_owned_route(node, sink["id"], cli_pid=cli_pid)
                    self.assertEqual(self.named_sources(original)[0]["description"], "MicYouVirtualMic")
                finally:
                    guardian.stdin.close()
                    guardian.stdin = None
                    guardian.wait(timeout=8)
                self.assertEqual(guardian.returncode, 0)
                self.assertFalse(Path(f"/proc/{helper_pid}").exists())
                self.wait_for(lambda: not self.named_nodes("MicYouVirtualMic") and not self.named_nodes("MicYouVirtualSink")
                              and not self.named_sources("MicYouVirtualMic") and default() == original)
                self.assertFalse(list(runtime.glob(".audio-label-*")))

    def assert_owned_route(self, node, sink, cli_pid=None, helper_pid=None):
        client_id = node["info"]["props"]["client.id"]

        def linked():
            objects = self.graph()
            props = lambda o: o.get("info", {}).get("props", {})
            (client,) = [o for o in objects if o["id"] == client_id and o["type"] == "PipeWire:Interface:Client"]
            pid = int(props(client)["pipewire.sec.pid"])
            if cli_pid is not None:
                self.assertIn(f"PPid:\t{cli_pid}\n", Path(f"/proc/{pid}/status").read_text())
            if helper_pid is not None:
                self.assertEqual(pid, helper_pid)
            capture = {o["id"] for o in objects if props(o).get("client.id") == client_id
                       and props(o).get("media.class") == "Stream/Input/Audio"}
            if any(o["info"].get("output-node-id") == sink and o["info"].get("input-node-id") in capture
                   for o in objects if o["type"] == "PipeWire:Interface:Link"):
                return pid

        return self.wait_for(linked)

    def create_fixture_sink(self):
        # This sink lives across cases and is test-owned, not guardian-owned.
        # A forced CLI stop does not promise to remove upstream's lingering sink.
        subprocess.run(["pw-cli", "create-node", "adapter", "factory.name=support.null-audio-sink",
                        "node.name=MicYouVirtualSink", "media.class=Audio/Sink", "object.linger=true",
                        "audio.position=[FL FR]", "monitor.mode=disabled"], env=self.env, timeout=2, check=True)
        return self.wait_for(lambda: next((o["id"] for o in self.graph() if o.get("info", {}).get("props", {}).get("node.name")
                                          == "MicYouVirtualSink"), None))

    def exercise_lifetime(self, how, sink):
        backend = subprocess.Popen([sys.executable, "-B", "-m", "tests.test_audio_label", "backend",
                                    str(self.runtime), how], cwd=ROOT, env=self.env,
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.addCleanup(self.reap, backend)
        self.assertTrue(select.select([backend.stdout], [], [], 5)[0], "fixture never reported loopback PID")
        helper_pid = int(backend.stdout.readline())

        (node,) = self.wait_for(lambda: self.named_nodes("MicYouVirtualMic"))
        (source,) = self.wait_for(lambda: self.named_sources("MicYouVirtualMic"))
        self.assert_display_properties(node, source)
        self.assert_owned_route(node, sink, helper_pid=helper_pid)
        if how == "stop":
            backend.stdin.close()
            backend.stdin = None
            self.assertEqual(backend.wait(timeout=6), 0)
        else:
            backend.kill()
            self.assertEqual(backend.wait(timeout=6), -signal.SIGKILL)

        def gone():
            if Path(f"/proc/{helper_pid}").exists() or list(self.runtime.glob(".audio-label-*")):
                return False
            graph = self.graph()
            pulse = self.pulse()
            return (any(o["id"] == sink for o in graph) and any(s["name"] == "isolated-sentinel" for s in pulse)
                    and not any(s["name"] == "MicYouVirtualMic" or s["description"] == "Decky Mobile Mic" for s in pulse)
                    and not any(p.get("node.name") == "MicYouVirtualMic" or p.get("node.description") == "Decky Mobile Mic"
                                for o in graph for p in (o.get("info", {}).get("props", {}),)))

        self.wait_for(gone)


def run_fixture(mode, runtime, how):
    if mode == "backend":
        stats = Path(runtime).stat()
        child = subprocess.Popen(["/usr/bin/python3", "-I", "-S", "-B", str(ROOT / "plugin/server_guardian.py"),
                                  runtime, str(stats.st_dev), str(stats.st_ino),
                                  sys.executable, "-B", "-m", "tests.test_audio_label", "cli", runtime, how],
                                 stdin=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                 env={**os.environ, "DECKY_MICYOU_STDOUT_FD": "1", "DECKY_MICYOU_DRAIN_FD": "-1"})
        child.stdin.write(b"S")
        child.stdin.flush()
        sys.stdin.buffer.read(1)
        child.stdin.close()
        return child.wait(timeout=6)

    def stop(*_):
        raise SystemExit(0)

    signal.signal(signal.SIGINT, signal.SIG_IGN if "forced" in how else stop)
    loopback = subprocess.Popen(["pw-loopback", CAPTURE, SOURCE])
    print(loopback.pid, flush=True)
    try:
        return loopback.wait()
    finally:
        loopback.terminate()
        loopback.wait(timeout=2)


if __name__ == "__main__":
    sys.exit(run_fixture(*sys.argv[1:]))
