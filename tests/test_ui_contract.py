import unittest
from pathlib import Path


class UiConnectionContractTests(unittest.TestCase):
    def test_simple_server_controls_keep_the_non_audio_claiming_status_indicator(self):
        source = (Path(__file__).parents[1] / "src" / "index.tsx").read_text(encoding="utf-8")
        self.assertIn(': "Start server"', source)
        self.assertNotIn("Diagnostics", source)
        self.assertNotIn("setDiagnostics", source)
        self.assertIn("<ClientIndicator status={status} busy={busy}", source)
        self.assertIn("Waiting for connection", source)
        self.assertIn("Connection error", source)
        self.assertIn("Connected does not mean audio is audible", source)
        self.assertIn("Use only on trusted local networks. Connections are not authenticated.", source)
        self.assertNotIn("audio is audible" , source.replace("Connected does not mean audio is audible", ""))

    def test_history_rows_render_filled_accessible_status_and_live_refresh(self):
        source = (Path(__file__).parents[1] / "src" / "index.tsx").read_text(encoding="utf-8")
        self.assertIn('history.map(row =>', source)
        self.assertIn('>●</span>', source)
        self.assertIn('aria-label={presence}', source)
        self.assertIn('historyPresence(row, busy ? null : status)', source)
        self.assertIn('window.setInterval(refreshServer, 1000)', source)
        self.assertIn('window.setInterval(refreshMaintenance, 2000)', source)

    def test_history_storage_warning_and_mutation_errors_are_visible(self):
        source = (Path(__file__).parents[1] / "src" / "index.tsx").read_text(encoding="utf-8")
        self.assertIn("history_persistence_available", source)
        self.assertIn("Client history storage is unavailable", source)
        self.assertIn('role="alert"', source)
        self.assertIn('{historyError && <div role="alert"', source)
        self.assertIn('clearing history does not turn it off', source)


if __name__ == "__main__":
    unittest.main()
