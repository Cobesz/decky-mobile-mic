"""Decky backend entrypoint; implementation lives beside this file."""
import importlib.util
from pathlib import Path
import sys

# Decky owns sys.modules['plugin']. Load only files from this package, under
# private names, not from Decky's namespace or via a sys.path search.
_BACKEND_DIR = Path(__file__).resolve().parent / "plugin"


def _load_local(name, filename):
    path = _BACKEND_DIR / filename
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load MicYou module from {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(name, None)
        raise
    return module


_load_local("_micyou_decky_dependency", "dependency.py")
Plugin = _load_local("_micyou_decky_backend", "main.py").Plugin

__all__ = ["Plugin"]
