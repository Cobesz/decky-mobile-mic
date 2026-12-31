#!/usr/bin/env python3
"""Reject release tags that only change docs, tests, CI or release bookkeeping."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parents[1]
DEPENDENCY_FILES = {"package.json", "pnpm-lock.yaml"}
SUBSTANTIVE_FILES = {"main.py", "plugin.json", "scripts/package-plugin.py"}
SUBSTANTIVE_PREFIXES = ("plugin/", "src/", "upstream/")


def _git(root: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=str(root),
        text=True,
        capture_output=True,
        check=check,
    )


def _show(root: Path, ref: str, path: str) -> Optional[str]:
    result = _git(root, "show", f"{ref}:{path}", check=False)
    return result.stdout if result.returncode == 0 else None


def previous_tag(root: Path, current_tag: str) -> Optional[str]:
    result = _git(root, "tag", "--list", "v*", "--sort=-v:refname")
    for line in result.stdout.splitlines():
        tag = line.strip()
        if tag and tag != current_tag:
            return tag
    return None


def _without_release_version(path: str, text: Optional[str]) -> Optional[str]:
    if text is None:
        return None
    if path == "package.json":
        try:
            data = json.loads(text)
        except ValueError:
            return text.strip()
        if isinstance(data, dict):
            data.pop("version", None)
        return json.dumps(data, sort_keys=True, separators=(",", ":"))
    return text


def file_changed_substantively(root: Path, previous: str, current: str, path: str) -> bool:
    old = _show(root, previous, path)
    new = _show(root, current, path)
    if old is None or new is None:
        return old != new
    if path == "package.json":
        return _without_release_version(path, old) != _without_release_version(path, new)
    return old != new


def substantive_changes(root: Path, previous: str, current: str) -> list[str]:
    """Return changed paths that justify a plugin release."""
    result = _git(root, "diff", "--name-only", f"{previous}..{current}")
    changed: list[str] = []
    for line in result.stdout.splitlines():
        path = line.strip()
        if not path:
            continue
        if path in SUBSTANTIVE_FILES or any(path.startswith(prefix) for prefix in SUBSTANTIVE_PREFIXES):
            changed.append(path)
        elif path in DEPENDENCY_FILES:
            if file_changed_substantively(root, previous, current, path):
                changed.append(path)
    return changed


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--tag", required=True, help="Release tag being published")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    previous = previous_tag(root, args.tag)
    if previous is None:
        print(f"No previous release tag; allowing first release {args.tag}.")
        return 0
    changes = substantive_changes(root, previous, args.tag)
    if not changes:
        print(
            f"release scope failed: {args.tag} only changes documentation, tests, "
            f"CI or release bookkeeping since {previous}; no plugin code or "
            "dependency changes found.",
            file=sys.stderr,
        )
        return 1
    print(
        f"{args.tag} includes plugin changes since {previous}: "
        + ", ".join(changes[:8])
        + (f" (+{len(changes) - 8} more)" if len(changes) > 8 else "")
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
