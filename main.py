"""Decky backend entrypoint; implementation lives beside this file."""
import importlib.util
from pathlib import Path
import sys

# Decky aliases its own decky_loader.plugin as sys.modules['plugin']; load
# our backend by file path under a private name to avoid that collision.
_BACKEND_PATH = Path(__file__).resolve().parent / "plugin" / "main.py"
_BACKEND_NAME = "_micyou_decky_backend"
_SPEC = importlib.util.spec_from_file_location(_BACKEND_NAME, _BACKEND_PATH)
if _SPEC is None or _SPEC.loader is None:
    raise ImportError(f"Cannot load MicYou backend from {_BACKEND_PATH}")
_BACKEND = importlib.util.module_from_spec(_SPEC)
sys.modules[_BACKEND_NAME] = _BACKEND
_SPEC.loader.exec_module(_BACKEND)
Plugin = _BACKEND.Plugin

__all__ = ["Plugin"]
