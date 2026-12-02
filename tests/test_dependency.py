import concurrent.futures
import contextlib
import hashlib
import http.client
import io
import json
import os
import shutil
import stat
import subprocess
import tempfile
import threading
import unittest
from email.message import Message
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from plugin import dependency as dep


REPO = Path(__file__).resolve().parents[1]
URL = dep._RELEASE + "v2.2.3/MicYou-Linux-2.2.3.AppImage"
ASSET = "https://release-assets.githubusercontent.com/github-production-release-asset/a1/abcd-ef01?token=test"


def pin(data):
    return {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def synthetic_image(version):
    header = bytearray(64)
    header[:7] = b"\x7fELF\x02\x01\x01"
    header[8:11] = b"AI\x02"
    header[16:24] = b"\x03\0\x3e\0\x01\0\0\0"
    header[52:54] = b"\x40\0"
    return bytes(header) + version.encode()


def put_image(work, data):
    with dep._fd(dep._IMAGE, dep._NEW, parent=work) as fd:
        with os.fdopen(os.dup(fd), "wb") as stream:
            stream.write(data)


class FakeManager(dep.DependencyManager):
    def __init__(self, path, lock, image, files):
        super().__init__(path, lock)
        self.payload = image
        self.outputs = files
        self.download_count = self.extract_count = 0
        self.before_download = self.after_extract = lambda: None

    def _download(self, work, cancelled):
        self.download_count += 1
        self.before_download()
        put_image(work, self.payload)

    def _extract(self, work, image_fd, cancelled):
        self.extract_count += 1
        self.assert_verified_inode(image_fd)
        root = next(self.runtime_dir.glob(".stage-*")) / "squashfs-root"
        assert os.path.samestat(root.parent.stat(), os.fstat(work))
        for name, content in self.outputs.items():
            target = root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
        self.after_extract()

    def assert_verified_inode(self, image_fd):
        assert stat.S_IMODE(os.fstat(image_fd).st_mode) == 0o500
        assert os.pread(image_fd, len(self.payload), 0) == self.payload


class DependencyTests(unittest.TestCase):
    def setUp(self):
        work = self.enterContext(tempfile.TemporaryDirectory())
        self.base = Path(work).resolve()
        self.cache = self.base / "cache"
        self.cancelled = threading.Event()
        self.phases = []
        self.enterContext(mock.patch.object(dep, "_check_host"))
        self.manager = self.make_manager("2.2.3")

    def make_manager(self, version, image=None):
        image = synthetic_image(version) if image is None else image
        files = {name: (name + version).encode() for name in dep._FILES}
        lock = self.base / f"lock-{version}.json"
        lock.write_text(json.dumps({
            "schemaVersion": 1,
            "appImageArtifact": {"url": dep._RELEASE + f"v{version}/MicYou-Linux-{version}.AppImage", **pin(image)},
            "appImageExtractedFiles": {name: pin(data) for name, data in files.items()},
        }))
        return FakeManager(self.cache, lock, image, files)

    def ensure(self, manager=None):
        return (manager or self.manager).ensure(self.phases.append, self.cancelled)

    def assert_no_stage(self):
        self.assertEqual(list(self.cache.glob(".stage-*")), [])

    def test_exact_install_and_read_only_cache_hit(self):
        with self.assertRaises(dep.DependencyError):
            self.manager.verified_root()
        self.assertFalse(self.cache.exists())
        installed = self.ensure()
        self.assertEqual(self.phases, ["preparing", "downloading", "verifying", "installing"])
        self.assertEqual({str(p.relative_to(installed)) for p in installed.rglob("*") if p.is_file()},
                         {name.removeprefix("usr/") for name in self.manager.outputs})
        for path in (self.cache, installed, *installed.rglob("*")):
            self.assertEqual(path.stat().st_uid, os.getuid())
            mode = 0o700 if path.is_dir() or path.name == "micyou-cli" else 0o600
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), mode)
        index = self.cache / self.manager.index
        before = index.stat()
        self.assertEqual(self.manager.verified_root(), installed)
        self.assertEqual(self.ensure(), installed)
        self.assertEqual(index.stat().st_mtime_ns, before.st_mtime_ns)
        self.assertEqual(self.manager.download_count, 1)
        self.assert_no_stage()

    def test_corrupt_index_is_repaired_without_executing_the_selected_path(self):
        original = self.ensure()
        (self.cache / self.manager.index).write_bytes(b"not a valid cache index")
        with self.assertRaises(dep.DependencyError):
            self.manager.verified_root()
        fresh = self.ensure()
        self.assertNotEqual(fresh, original)
        self.assertTrue(original.is_dir())
        self.assertEqual(self.manager.verified_root(), fresh)
        self.assert_no_stage()

    def test_download_size_and_digest_block_extraction(self):
        original = self.manager.payload
        for payload in (original + b"!", original[:-1], original[:-1] + b"!"):
            with self.subTest(payload=payload):
                self.manager.payload = payload
                with self.assertRaisesRegex(dep.DependencyError, "size|SHA-256"):
                    self.ensure()
                self.assertEqual(self.manager.extract_count, 0)
                self.assert_no_stage()
                with self.assertRaises(dep.DependencyError):
                    self.manager.verified_root()

    def test_matching_hash_of_non_appimage_is_not_enough(self):
        for index, value in ((4, 1), (10, 1), (18, 183)):
            payload = bytearray(synthetic_image("2.2.3"))
            payload[index] = value
            with self.subTest(index=index):
                manager = self.make_manager("2.2.3", bytes(payload))
                with self.assertRaisesRegex(dep.DependencyError, "Type 2"):
                    self.ensure(manager)
                self.assertEqual(manager.extract_count, 0)
                self.assert_no_stage()

    def test_extra_missing_or_corrupt_extraction_is_never_published(self):
        original = self.manager.outputs.copy()
        first = dep._FILES[0]
        for files in ({**original, "usr/bin/extra": b"extra"}, {**original, first: b"!" * len(original[first])},
                      {name: content for name, content in original.items() if name != first}):
            with self.subTest(outputs=list(files)):
                self.manager.outputs = files
                with self.assertRaises(dep.DependencyError):
                    self.ensure()
                self.assertFalse((self.cache / self.manager.index).exists())
                self.assert_no_stage()

    def test_disk_preflight_blocks_download(self):
        with mock.patch.object(dep.os, "fstatvfs", return_value=SimpleNamespace(f_flag=0, f_bavail=4, f_frsize=4096)):
            with self.assertRaisesRegex(dep.DependencyError, "free space"):
                self.ensure()
        self.assertEqual(self.manager.download_count, 0)
        self.assert_no_stage()

    def test_noexec_filesystem_is_rejected(self):
        with mock.patch.object(dep.os, "fstatvfs", return_value=SimpleNamespace(f_flag=getattr(os, "ST_NOEXEC", 8))):
            with self.assertRaisesRegex(dep.DependencyError, "no-execute"):
                self.ensure()
        self.assertEqual(self.manager.download_count, 0)

    def test_cancellation_and_stale_stage_cleanup(self):
        self.cache.mkdir(mode=0o700)
        stale = self.cache / (".stage-" + "a" * 32)
        stale.mkdir(mode=0o700)
        external = self.base / "untouched"
        external.mkdir()
        (stale / "link").symlink_to(external, target_is_directory=True)
        self.manager.after_extract = self.cancelled.set
        with self.assertRaisesRegex(dep.DependencyError, "cancelled"):
            self.ensure()
        self.assertTrue(external.is_dir())
        self.assert_no_stage()
        self.assertFalse((self.cache / self.manager.index).exists())
        self.assertEqual(list(self.cache.glob("install-*")), [])
        self.cancelled.clear()
        self.manager.after_extract = lambda: None
        self.assertTrue(self.ensure().is_dir())

    def test_cancellation_during_publication_cleans_new_generation(self):
        verified = self.manager._verified

        def cancel_after_verification(*args):
            result = verified(*args)
            self.cancelled.set()
            return result

        with mock.patch.object(self.manager, "_verified", side_effect=cancel_after_verification):
            with self.assertRaisesRegex(dep.DependencyError, "cancelled"):
                self.ensure()
        self.assertEqual(list(self.cache.glob("install-*")), [])
        self.assert_no_stage()

    def test_two_managers_share_one_verified_result(self):
        alternate = self.make_manager("2.2.3")
        first_in_download, second_preparing, finish = (threading.Event() for _ in range(3))

        def hold_download():
            first_in_download.set()
            self.assertTrue(finish.wait(5))

        def second_report(phase):
            if phase == "preparing":
                second_preparing.set()

        self.manager.before_download = hold_download
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            first = pool.submit(self.ensure)
            try:
                self.assertTrue(first_in_download.wait(5))
                second = pool.submit(alternate.ensure, second_report, threading.Event())
                self.assertTrue(second_preparing.wait(5))
                self.assertFalse(second.done())
            finally:
                finish.set()
            self.assertEqual(first.result(5), second.result(5))
        self.assertEqual((self.manager.download_count, alternate.download_count), (1, 0))

    def test_upgrade_and_failed_update_preserve_existing_root(self):
        original = self.ensure()
        upgrade = self.make_manager("2.2.4")
        with mock.patch.object(upgrade, "_extract", side_effect=dep.DependencyError("interrupted")):
            with self.assertRaisesRegex(dep.DependencyError, "interrupted"):
                self.ensure(upgrade)
        self.assertEqual(self.manager.verified_root(), original)
        with self.assertRaises(dep.DependencyError):
            upgrade.verified_root()
        current = self.ensure(upgrade)
        self.assertNotEqual(original, current)
        self.assertEqual(upgrade.verified_root(), current)
        self.assertEqual(self.manager.verified_root(), original)
        self.assert_no_stage()

    def test_retention_cap_does_not_evict_old_install(self):
        original = self.ensure()
        upgrade = self.make_manager("2.2.4")
        with mock.patch.object(dep, "_MAX_GENERATIONS", 1):
            with self.assertRaisesRegex(dep.DependencyError, "retained installations"):
                self.ensure(upgrade)
            self.assertEqual(upgrade.download_count, 0)
            self.assertEqual(self.ensure(), original)

    def test_tampering_blocks_start_and_repair_keeps_old_generation(self):
        original = self.ensure()
        cli = original / "bin/micyou-cli"
        prior = cli.read_bytes()
        cli.write_bytes(b"!" * len(prior))
        with self.assertRaisesRegex(dep.DependencyError, "SHA-256"):
            self.manager.verified_root()
        replacement = self.ensure()
        self.assertNotEqual(replacement, original)
        self.assertEqual((replacement / "bin/micyou-cli").read_bytes(), prior)
        self.assertEqual(cli.read_bytes(), b"!" * len(prior))

    def test_cache_ancestor_symlink_and_insecure_mode_are_rejected(self):
        other = self.base / "other"
        other.mkdir(mode=0o700)
        self.cache.symlink_to(other, target_is_directory=True)
        with self.assertRaises(dep.DependencyError):
            self.ensure()
        self.cache.unlink()
        self.cache.mkdir(mode=0o755)
        self.cache.chmod(0o755)
        with self.assertRaisesRegex(dep.DependencyError, "permissions"):
            self.ensure()
        link = self.base / "alias"
        link.symlink_to(other, target_is_directory=True)
        self.manager.runtime_dir = link / "cache"
        with self.assertRaises(dep.DependencyError):
            self.ensure()
        self.assertEqual(list(other.iterdir()), [])
        self.assertEqual(self.manager.download_count, 0)

    def test_index_link_and_installed_links_are_rejected(self):
        installed = self.ensure()
        cli = installed / "bin/micyou-cli"
        outside = self.base / "outside"
        outside.write_bytes(cli.read_bytes())
        outside.chmod(0o700)
        cli.unlink()
        cli.symlink_to(outside)
        with self.assertRaises(dep.DependencyError):
            self.manager.verified_root()
        cli.unlink()
        cli.hardlink_to(outside)
        with self.assertRaisesRegex(dep.DependencyError, "unsafe file"):
            self.manager.verified_root()
        index = self.cache / self.manager.index
        index.unlink()
        index.symlink_to(outside)
        with self.assertRaises(dep.DependencyError):
            self.ensure()
        self.assertEqual(self.manager.download_count, 1)

    def test_invalid_lock_is_a_permanent_error(self):
        path = self.base / "invalid.json"
        path.write_text('{"schemaVersion":1,"schemaVersion":1}')
        with self.assertRaises(dep.DependencyError) as caught:
            dep.DependencyManager(self.cache, path)
        self.assertFalse(caught.exception.retryable)


class CompatibilityTests(unittest.TestCase):
    def test_x86_64_linux_glibc_floor_and_nonroot(self):
        with contextlib.ExitStack() as stack:
            system = stack.enter_context(mock.patch.object(dep.platform, "system", return_value="Linux"))
            machine = stack.enter_context(mock.patch.object(dep.platform, "machine", return_value="x86_64"))
            uid = stack.enter_context(mock.patch.object(dep.os, "getuid", return_value=1234))
            stack.enter_context(mock.patch.object(dep.os, "geteuid", return_value=1234))
            confstr = stack.enter_context(mock.patch.object(dep.os, "confstr", return_value="glibc 2.43"))
            dep._check_host()
            for version in ("glibc 2.42", "musl 1.2.5", "", "glibc 2.9"):
                confstr.return_value = version
                with self.assertRaisesRegex(dep.DependencyError, "glibc 2.43"):
                    dep._check_host()
            machine.return_value = "aarch64"
            with self.assertRaisesRegex(dep.DependencyError, "x86-64 Linux"):
                dep._check_host()
            machine.return_value = "x86_64"
            system.return_value = "Darwin"
            with self.assertRaisesRegex(dep.DependencyError, "x86-64 Linux"):
                dep._check_host()
            system.return_value = "Linux"
            uid.return_value = 0
            with self.assertRaisesRegex(dep.DependencyError, "never as root"):
                dep._check_host()


class Response(io.BytesIO):
    def __init__(self, body=b"", status=200, headers=()):
        super().__init__(body)
        self.status = status
        self.headers = Message()
        for field, value in headers:
            self.headers[field] = value


class TransportTests(unittest.TestCase):
    def transfer(self, responses, expected_size=3):
        def connection(host, **kwargs):
            conn = mock.Mock()
            conn.getresponse.return_value = next(responses)
            return conn

        with tempfile.TemporaryDirectory() as work, dep._fd(work, dep._DIR) as fd:
            with mock.patch.object(http.client, "HTTPSConnection", side_effect=connection) as https:
                try:
                    dep._download_into(fd, URL, expected_size)
                finally:
                    self.calls = [call.args[0] for call in https.call_args_list]
            return (Path(work) / dep._IMAGE).read_bytes()

    def test_expected_https_redirect_and_identity_body(self):
        result = self.transfer(iter([Response(status=302, headers=[("Location", ASSET)]),
                                     Response(b"abc", headers=[("Content-Length", "3")])]))
        self.assertEqual(result, b"abc")
        self.assertEqual(self.calls, ["github.com", "release-assets.githubusercontent.com"])

    def test_bad_redirect_is_rejected_before_connection(self):
        invalid = ["http" + ASSET[5:], ASSET.replace(".com/", ".com.evil.test/"),
                   ASSET.replace("assets.", "assets@"), ASSET.replace(".com/", ".com:443/"),
                   ASSET.replace("github-production-release-asset", "unexpected"), URL, "//localhost/x"]
        for location in invalid:
            with self.subTest(location=location):
                with self.assertRaisesRegex(ValueError, "Unexpected download endpoint"):
                    self.transfer(iter([Response(status=302, headers=[("Location", location)])]))
                self.assertEqual(self.calls, ["github.com"])

    def test_bad_framing_and_body_sizes(self):
        for body, headers in ((b"ab", []), (b"abcd", []), (b"abc", [("Content-Length", "4")]),
                              (b"abc", [("Content-Length", "3"), ("Content-Length", "3")]),
                              (b"abc", [("Content-Encoding", "gzip")]),
                              (b"abc", [("Content-Length", "3"), ("Transfer-Encoding", "chunked")])):
            with self.subTest(body=body, headers=headers):
                with self.assertRaises(ValueError):
                    self.transfer(iter([Response(body, headers=headers)]))

    def test_worker_deadline_kills_process_group(self):
        process = mock.MagicMock()
        process.__enter__.return_value = process
        process.pid = 4321
        process.poll.return_value = None
        process.wait.side_effect = subprocess.TimeoutExpired("worker", 0.1)
        with mock.patch.object(dep.subprocess, "Popen", return_value=process) as popen, \
             mock.patch.object(dep.os, "killpg") as kill, \
             mock.patch.object(dep.time, "monotonic", side_effect=[0, 0.1, 5]):
            with self.assertRaisesRegex(dep.DependencyError, "Timed out"):
                dep._run_worker(["test"], 10, (), threading.Event(), 1, "Worker failed.")
        kill.assert_called_once_with(4321, dep.signal.SIGKILL)
        args = popen.call_args.kwargs
        self.assertEqual(args["env"], dep._ENV)
        self.assertEqual(args["stdout"], subprocess.DEVNULL)
        self.assertEqual(args["stderr"], subprocess.DEVNULL)
        self.assertTrue(args["start_new_session"])
        self.assertEqual(popen.call_args.args[0][:4], ["/usr/bin/python3", "-I", "-S", "-B"])


@unittest.skipUnless(os.environ.get("MICYOU_APPIMAGE_FIXTURE"), "set MICYOU_APPIMAGE_FIXTURE in isolated x86-64 Linux")
class RealAppImageTests(unittest.TestCase):
    def test_running_worker_is_killed_and_reaped_on_cancel(self):
        actual_popen = subprocess.Popen
        cancelled = threading.Event()
        started = threading.Event()
        workers = []

        def fake_command(command, **kwargs):
            process = actual_popen([command[0], "-I", "-S", "-B", "-c", "import time; time.sleep(20)"], **kwargs)
            workers.append(process)
            started.set()
            return process

        with tempfile.TemporaryDirectory() as work, dep._fd(work, dep._DIR) as fd:
            with mock.patch.object(dep.subprocess, "Popen", side_effect=fake_command):
                with concurrent.futures.ThreadPoolExecutor(1) as pool:
                    result = pool.submit(dep._run_worker, ["fixture"], fd, (), cancelled, 10, "Worker failed.")
                    try:
                        self.assertTrue(started.wait(5))
                    finally:
                        cancelled.set()
                    with self.assertRaisesRegex(dep.DependencyError, "cancelled"):
                        result.result(5)
        self.assertEqual([process.returncode for process in workers], [-dep.signal.SIGKILL])

    def test_pinned_runtime_extracts_five_files_without_launching_cli(self):
        fixture = Path(os.environ["MICYOU_APPIMAGE_FIXTURE"])

        class OfflineManager(dep.DependencyManager):
            def _download(self, work, cancelled):
                with fixture.open("rb") as source, dep._fd(dep._IMAGE, dep._NEW, parent=work) as fd:
                    with os.fdopen(os.dup(fd), "wb") as target:
                        shutil.copyfileobj(source, target)

        with tempfile.TemporaryDirectory() as tmp:
            manager = OfflineManager(Path(tmp).resolve() / "cache", REPO / "upstream/artifact-lock.json")
            with mock.patch.object(dep, "_run_worker", wraps=dep._run_worker) as worker:
                root = manager.ensure(lambda phase: None, threading.Event())
            self.assertEqual([(call.args[0][0], call.args[0][-1]) for call in worker.call_args_list],
                             [("extract", pattern) for pattern in dep._PATTERNS])
            self.assertEqual(manager.verified_root(), root)
            self.assertEqual({str(path.relative_to(root)) for path in root.rglob("*") if path.is_file()},
                             set(manager.files))
            for name, (size, digest) in manager.files.items():
                data = (root / name).read_bytes()
                self.assertEqual((len(data), hashlib.sha256(data).hexdigest()), (size, digest))


if __name__ == "__main__":
    unittest.main()
