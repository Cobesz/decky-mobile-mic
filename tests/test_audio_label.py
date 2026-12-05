"""Display-only argv contract; opt in to a private, hardware-free PipeWire graph."""

import json
import os
import select
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from plugin.server_guardian import _audio_label_environment

ROOT = Path(__file__).resolve().parents[1]
# Pinned MicYou v2.2.3's exact Command::new("pw-loopback") arguments.
CAPTURE = '--capture-props={"node.target": "MicYouVirtualSink", "media.class": "Stream/Input/Audio", "stream.capture.sink": true}'
SOURCE = '--playback-props={"node.name": "MicYouVirtualMic", "node.description": "MicYouVirtualMic", "media.class": "Audio/Source"}'
MONITOR = '--playback-props={"media.class": "Stream/Output/Audio"}'


class AudioLabelArguments(unittest.TestCase):
    def test_only_exact_mic_command_gets_a_new_description(self):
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
                            self.assertEqual(props, {"node.name": "MicYouVirtualMic", "node.description": "Decky Mobile Mic",
                                                     "media.class": "Audio/Source"})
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

    def test_description_ownership_and_exit_paths(self):
        # Unrelated source with the old description must never be relabeled, even
        # while there is an alias with the same description it used to have.
        sentinel = self.start(["pw-loopback", CAPTURE, SOURCE.replace('"node.name": "MicYouVirtualMic"',
                                                                    '"node.name": "isolated-sentinel"')])
        self.wait_for(lambda: any(s["name"] == "isolated-sentinel" for s in self.pulse()))
        sink = self.create_fixture_sink()
        for how in ("stop", "backend SIGKILL", "backend SIGKILL / forced CLI stop"):
            with self.subTest(how=how):
                result = self.exercise_lifetime(how, sink)
                print(f"{how}: PipeWire and Pulse description={result!r}; matching ID/name, no surviving source or shim")
        self.assertIsNone(sentinel.poll())
        self.assertEqual([s["description"] for s in self.pulse() if s["name"] == "isolated-sentinel"], ["MicYouVirtualMic"])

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

        def labeled():
            objects = self.graph()
            nodes = [(o, o.get("info", {}).get("props", {})) for o in objects]
            matches = [(o, p) for o, p in nodes if p.get("node.description") == "Decky Mobile Mic"]
            pulse = [s for s in self.pulse() if s["name"] == "MicYouVirtualMic"]
            links = [o["info"] for o in objects if o["type"] == "PipeWire:Interface:Link"]
            if not matches or not pulse:
                return False
            (node, props), = matches
            (source,) = pulse
            self.assertEqual(props["node.name"], "MicYouVirtualMic")
            self.assertEqual(props["media.class"], "Audio/Source")
            self.assertEqual(source["description"], "Decky Mobile Mic")
            clients = [p for o, p in nodes if o["id"] == props["client.id"] and o["type"] == "PipeWire:Interface:Client"]
            (client,) = clients
            self.assertEqual(int(client["pipewire.sec.pid"]), helper_pid)
            self.assertEqual(int(source["properties"]["object.id"]), node["id"])
            capture = [o["id"] for o, p in nodes if p.get("client.id") == props["client.id"]
                       and p.get("media.class") == "Stream/Input/Audio"]
            if not any(link.get("output-node-id") == sink and link.get("input-node-id") in capture for link in links):
                return False
            self.assertEqual(len([p for _, p in nodes if p.get("node.name") == "MicYouVirtualMic"]), 1)
            return source["description"]

        description = self.wait_for(labeled)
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
        return description


def run_fixture(mode, runtime, how):
    if mode == "backend":
        stats = Path(runtime).stat()
        child = subprocess.Popen(["/usr/bin/python3", "-I", "-S", "-B", str(ROOT / "plugin/server_guardian.py"),
                                  runtime, str(stats.st_dev), str(stats.st_ino),
                                  sys.executable, "-B", "-m", "tests.test_audio_label", "cli", runtime, how],
                                 stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)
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
