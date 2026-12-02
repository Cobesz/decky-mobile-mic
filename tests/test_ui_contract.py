import unittest
from pathlib import Path


class UiConnectionContractTests(unittest.TestCase):
    def test_process_and_client_status_are_separate_and_non_audio_claiming(self):
        source = (Path(__file__).parents[1] / "src" / "index.tsx").read_text(encoding="utf-8")
        self.assertIn("Server process:", source)
        self.assertIn("Client: {running ? connectionLabel", source)
        self.assertIn("Waiting for MicYou connection", source)
        self.assertIn("No browser clients connected", source)
        self.assertIn("1 browser client connected", source)
        self.assertIn("browser clients connected", source)
        self.assertIn("Connected does not mean audio is audible", source)
        self.assertNotIn("audio is audible" , source.replace("Connected does not mean audio is audible", ""))

    def test_history_rows_render_filled_accessible_status_and_live_refresh(self):
        source = (Path(__file__).parents[1] / "src" / "index.tsx").read_text(encoding="utf-8")
        self.assertIn('history.map(row =>', source)
        self.assertIn('>●</span>', source)
        self.assertIn('row.online?"Online":"Offline"', source)
        self.assertIn('aria-label={row.online?"Online":"Offline"}', source)
        self.assertIn('void getHistory().then(setHistory)', source)
        self.assertIn('window.setInterval(refresh, 2000)', source)
        self.assertIn('getHistory().then(setHistory)', source[source.index('const action ='):])

    def test_history_storage_warning_and_mutation_errors_are_visible(self):
        source = (Path(__file__).parents[1] / "src" / "index.tsx").read_text(encoding="utf-8")
        self.assertIn("history_persistence_available", source)
        self.assertIn("Client history storage is unavailable", source)
        self.assertIn('role="alert"', source)
        self.assertIn('.catch(e => setError(String(e)))', source)


if __name__ == "__main__":
    unittest.main()
