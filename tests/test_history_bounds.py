import json
import os
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from plugin.main import ServerSupervisor


class HistoryBoundsTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.settings = self.root / "settings"
        self.settings.mkdir()
        self.path = self.settings / "micyou-client-history.json"
        stack.enter_context(patch.dict(os.environ, {"DECKY_PLUGIN_SETTINGS_DIR": str(self.settings)}))

    @staticmethod
    def row(index, *, last=100):
        label, ip = "MicYou Android", f"2001:db8::{index:x}"
        return dict(key=f"native:{label}:{ip}", client_type="native", label=label, ip=ip,
                    first_seen=50, last_seen=last, alias="Phone")

    def load(self):
        return ServerSupervisor(self.root)

    def write(self, rows, *, version=1):
        self.path.write_text(json.dumps({"version": version, "clients": rows}), encoding="utf-8")
        return self.path.read_bytes()

    def event(self, supervisor, index, **kwargs):
        row = self.row(index)
        supervisor._parse_connection_line(f"[mic] connected: {row['label']} ({row['ip']})", **kwargs)

    def test_exact_byte_limit_and_oversize_regular_file_clear(self):
        original = self.write([self.row(1)])
        cap = ServerSupervisor.HISTORY_MAX_BYTES
        self.path.write_bytes(original.ljust(cap, b" "))
        self.assertEqual(len(self.load().get_client_history()), 1)
        with self.path.open("ab") as fd:
            fd.write(b" ")
        other = self.settings / ".mic-history-unrelated"
        other.write_bytes(b"leave me alone")
        supervisor = self.load()
        self.assertEqual(supervisor.get_client_history(), [])
        self.assertIn("size limit", supervisor.history_warning)
        self.event(supervisor, 2, remember_clients=True)
        self.assertEqual(self.path.read_bytes(), original.ljust(cap + 1, b" "))
        self.assertEqual(supervisor.clear_client_history(), [])
        self.assertEqual(supervisor.clear_client_history(), [])
        self.assertFalse(self.path.exists())
        self.assertEqual(other.read_bytes(), b"leave me alone")
        self.assertIsNone(supervisor.history_warning)
        self.event(supervisor, 2, remember_clients=True)
        self.assertEqual(self.load().get_client_history()[0]["key"], self.row(2)["key"])

    def test_invalid_file_kinds_are_neither_read_nor_removed(self):
        unrelated = self.settings / "unrelated.json"
        unrelated.write_bytes(b"untouched")
        for kind, create in (
            ("symlink", lambda: self.path.symlink_to(unrelated)),
            ("dangling symlink", lambda: self.path.symlink_to(self.settings / "missing")),
            ("hard link", lambda: os.link(unrelated, self.path)),
            ("fifo", lambda: os.mkfifo(self.path)),
            ("directory", self.path.mkdir),
        ):
            with self.subTest(kind=kind):
                create()
                before = self.path.lstat()
                supervisor = self.load()
                self.assertEqual(supervisor.get_client_history(), [])
                self.assertFalse(supervisor.persistence_available)
                self.event(supervisor, 2, remember_clients=True)
                with self.assertRaisesRegex(RuntimeError, "Could not clear"):
                    supervisor.clear_client_history()
                self.assertEqual(before, self.path.lstat())
                self.assertEqual(unrelated.read_bytes(), b"untouched")
                if kind == "directory":
                    self.path.rmdir()
                else:
                    self.path.unlink()

    def test_growth_after_initial_size_check_is_rejected(self):
        original = self.write([self.row(1)])
        cap = ServerSupervisor.HISTORY_MAX_BYTES
        fstat = os.fstat

        def grow_after_stat(fd):
            info = fstat(fd)
            with self.path.open("ab") as target:
                target.write(b" " * cap)
            return info

        with patch("plugin.main.os.fstat", side_effect=grow_after_stat) as checked:
            supervisor = self.load()
        checked.assert_called_once()
        self.assertIn("size limit", supervisor.history_warning)
        self.assertEqual(supervisor.get_client_history(), [])
        self.assertEqual(self.path.read_bytes(), original + b" " * cap)

    def test_refuses_symlink_settings_directory_and_replaced_history(self):
        original = self.write([self.row(1)])
        other_settings = self.root / "other-settings"
        other_settings.symlink_to(self.settings, target_is_directory=True)
        with patch.dict(os.environ, {"DECKY_PLUGIN_SETTINGS_DIR": str(other_settings)}):
            supervisor = self.load()
            self.assertFalse(supervisor.persistence_available)
            with self.assertRaisesRegex(RuntimeError, "Could not clear"):
                supervisor.clear_client_history()
        self.assertEqual(self.path.read_bytes(), original)
        supervisor = self.load()
        self.path.rename(self.settings / "kept.json")
        replacement = self.write([self.row(2)])
        self.event(supervisor, 3, remember_clients=True)
        with self.assertRaisesRegex(RuntimeError, "Could not clear"):
            supervisor.clear_client_history()
        self.assertEqual(self.path.read_bytes(), replacement)
        self.assertEqual((self.settings / "kept.json").read_bytes(), original)
        self.assertEqual(supervisor.get_client_history()[0]["key"], self.row(1)["key"])

    def test_missing_clear_does_not_create_dir_or_file(self):
        self.settings.rmdir()
        supervisor = self.load()
        self.assertEqual(supervisor.clear_client_history(), [])
        self.assertFalse(self.settings.exists())
        self.event(supervisor, 1)
        self.assertEqual(supervisor.connection_state["ip"], self.row(1)["ip"])
        self.assertFalse(self.settings.exists())

    def test_invalid_schema_keeps_valid_rows_and_original_bytes(self):
        good = self.row(1)
        other = self.row(2)
        invalid = [dict(other, first_seen=True), dict(other, last_seen=-1),
                   dict(other, first_seen=ServerSupervisor.HISTORY_MAX_TIMESTAMP + 1),
                   dict(other, label={}), dict(other, ip=[]), dict(other, key="wrong"),
                   dict(other, alias="x" * (ServerSupervisor.HISTORY_MAX_ALIAS + 1)),
                   dict(other, alias="\ud800"), dict(good, alias="duplicate"),
                   dict(other, key="web", client_type="web")]
        for index, row in enumerate(invalid):
            with self.subTest(index=index):
                original = self.write([good, row])
                supervisor = self.load()
                self.assertFalse(supervisor.persistence_available)
                self.assertEqual(supervisor.get_client_history(), [dict(good, online=False)])
                self.event(supervisor, 3, remember_clients=True)
                self.assertEqual(self.path.read_bytes(), original)
        for original in (b"\xff", b"[" * 2000, b'{"version":' + b"1" * 5000 + b',"clients":[]}'):
            self.path.write_bytes(original)
            supervisor = self.load()
            self.assertFalse(supervisor.persistence_available)
            self.assertEqual(supervisor.get_client_history(), [])
            self.assertEqual(self.path.read_bytes(), original)
        self.write([good], version=True)
        self.assertFalse(self.load().persistence_available)

    def test_legacy_and_new_records_keep_newest_with_deterministic_ties(self):
        cap = ServerSupervisor.HISTORY_MAX_RECORDS
        rows = [self.row(0, last=90), self.row(1, last=200)] + [self.row(i) for i in range(2, cap + 2)]
        original = self.write(rows)
        supervisor = self.load()
        self.assertTrue(supervisor.persistence_available)
        self.assertEqual([row["key"] for row in supervisor.get_client_history()], [row["key"] for row in rows[1:2] + rows[3:]])
        self.event(supervisor, cap + 2)
        self.assertEqual(self.path.read_bytes(), original)
        with patch("plugin.main.time.time", return_value=200):
            self.event(supervisor, cap + 2, remember_clients=True)
        self.assertLess(self.path.stat().st_size, ServerSupervisor.HISTORY_MAX_BYTES)
        persisted = json.loads(self.path.read_bytes())["clients"]
        self.assertEqual(len(persisted), cap)
        self.assertEqual(persisted[0], rows[1])
        self.assertEqual(persisted[-1]["key"], self.row(cap + 2)["key"])
        self.assertNotIn(rows[3]["key"], [row["key"] for row in persisted])
        self.assertEqual(len(self.load().get_client_history()), cap)

    def test_oversized_live_fields_are_not_persisted(self):
        supervisor = self.load()
        for label, ip in (("x" * (ServerSupervisor.HISTORY_MAX_LABEL + 1), "192.0.2.1"),
                          ("MicYou Android", "x" * (ServerSupervisor.HISTORY_MAX_IP + 1))):
            supervisor._parse_connection_line(f"[mic] connected: {label} ({ip})", remember_clients=True)
            self.assertEqual(supervisor.connection_state["state"], "connected")
            self.assertEqual(supervisor.get_client_history(), [])
            self.assertFalse(self.path.exists())
        self.event(supervisor, 1, remember_clients=True)
        old = self.path.read_bytes()
        with self.assertRaises(ValueError):
            supervisor.set_client_alias(self.row(1)["key"], "x" * (ServerSupervisor.HISTORY_MAX_ALIAS + 1))
        self.assertEqual(self.path.read_bytes(), old)
