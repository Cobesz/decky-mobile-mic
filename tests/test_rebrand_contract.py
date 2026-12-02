import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class RebrandContractTests(unittest.TestCase):
    def test_display_metadata_and_internal_package_root_are_separate(self):
        plugin = json.loads((ROOT / "plugin.json").read_text())
        package = json.loads((ROOT / "package.json").read_text())
        builder = (ROOT / "scripts/package-developer-zip.py").read_text()
        ui = (ROOT / "src/index.tsx").read_text()
        self.assertEqual(plugin["name"], "Decky Mobile Mic")
        self.assertEqual(package["name"], "decky-mobile-mic")
        self.assertIn("PLUGIN = 'micyou-decky'", builder)
        self.assertIn('name: "Decky Mobile Mic"', ui)
        self.assertIn("micyou-client-history.json", (ROOT / "plugin/main.py").read_text())

if __name__ == "__main__":
    unittest.main()
