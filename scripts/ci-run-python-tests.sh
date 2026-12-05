#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
fixture_env=$(mktemp -d "${TMPDIR:-/tmp}/micyou-tests.XXXXXX")
trap 'rm -rf -- "$fixture_env"' EXIT
export XDG_RUNTIME_DIR="$fixture_env/runtime"
export XDG_CONFIG_HOME="$fixture_env/config"
mkdir -m 700 -- "$XDG_RUNTIME_DIR" "$XDG_CONFIG_HOME"
unset DECKY_PLUGIN_DIR DECKY_PLUGIN_SETTINGS_DIR DECKY_PLUGIN_RUNTIME_DIR DECKY_PLUGIN_LOG_DIR

# Supervisor tests launch only their fake child; no PipeWire daemon is needed.
"${PYTHON:-python3}" -m unittest discover -s tests -v
