import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class EntrypointTests(unittest.TestCase):
    def test_loads_backend_despite_decky_plugin_namespace_collision(self):
        # Decky aliases decky_loader.plugin to sys.modules['plugin']; putting
        # our plugin root on sys.path cannot override that occupied name.
        code = """
import importlib.util
import sys
import types
from pathlib import Path
entrypoint = Path(sys.argv[1]).resolve()
conflicting_plugin = types.ModuleType('plugin')
conflicting_plugin.__path__ = [str(entrypoint.parent / 'decky_loader_plugin')]
sys.modules['plugin'] = conflicting_plugin
sys.path.insert(0, str(entrypoint.parent))
spec = importlib.util.spec_from_file_location('decky_entrypoint', entrypoint)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
assert module.Plugin.__module__ == '_micyou_decky_backend'
"""
        with tempfile.TemporaryDirectory() as cwd:
            result = subprocess.run(
                [sys.executable, "-c", code, str(ROOT / "main.py")],
                cwd=cwd,
                env={**os.environ, "PYTHONPATH": ""},
                capture_output=True,
                text=True,
                check=False,
            )
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
