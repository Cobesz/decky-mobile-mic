# Development and architecture

## Clean-checkout checks

Use Linux for process integration tests. Match CI: Node.js `24.23.0`,
pnpm `10.34.9`, Python `3.13.18`, Git and Bash. Do not change dependency versions
or regenerate the lockfile as a side effect of testing.

```sh
pnpm install --frozen-lockfile --ignore-scripts
pnpm exec tsc --noEmit
node --test tests/frontend-order.test.mjs
pnpm build
bash scripts/ci-run-python-tests.sh
```

The default suite uses synthetic inputs and needs no phone or upstream download.
Linux-specific tests skip on other hosts. The optical QR test is also opt-in:
set `DECODE_WEB_QR=1`, `QR_TEST_ROOT` to an isolated npm prefix containing
`react@18.3.1`, `react-dom@18.3.1`, `qrcode.react@4.2.0`, `@resvg/resvg-js`,
and `PYTHON` to an interpreter with OpenCV and NumPy. Clear conflicting
`PYTHONPATH` settings. It decodes a real rendered SVG using test-only addresses.
Do not confuse the default suite’s skip with an optical pass.

For exact AppImage extraction tests, mount the official locked bytes read-only and
set `MICYOU_APPIMAGE_FIXTURE` to that path. Isolated audio tests additionally use
`DECKY_ISOLATED_PIPEWIRE_TEST=1` and `DECKY_PINNED_MICYOU_APPIMAGE` in a disposable,
non-root amd64 environment with PipeWire, WirePlumber, Pulse tools and D-Bus.
Run with no host audio devices/sockets and no external network, private executable
scratch, and at least 640 MiB of space. Use `dbus-run-session -- bash
scripts/ci-run-python-tests.sh` in that environment. Inspect skipped tests explicitly.
Never run isolated tests against a real user’s audio session.

## Code and packaging map

| Path | Purpose |
| --- | --- |
| `main.py` | Decky backend entrypoint |
| `plugin/main.py` | Dependency lifecycle, server supervisor, status, endpoints and opt-in history |
| `plugin/dependency.py` | Locked download/extraction, file verification and runtime preflight |
| `plugin/server_guardian.py` | Ownership lock, child process lifetime and scoped display-label helper |
| `src/index.tsx` | Approved Decky UI, live status and automatic Web QR |
| `upstream/artifact-lock.json` | Official MicYou source/artifact/output hashes and sizes |
| `scripts/package-plugin.py` | Current wrapper-only installation ZIP and local frontend relinker |
| `.github/workflows/ci.yml` | Tests and tag-bound build/provenance |
| `tests/` | Runtime, frontend and package regressions; no device recordings |

Historical tools `assemble-alpha.py`, `package-alpha-kit.py`,
`package-developer-zip.py` and `ci-check-exact-package.py` remain as developer/test
compatibility fixtures. They are **not** the release or end-user installation path.
The current packager reuses source-pin and bundle-inventory checks from the kit
module; retaining it avoids an unrelated build refactor. Do not distribute a
locally assembled native ZIP. Normal users install only the official CI-built ZIP.

The display identity is **Decky Mobile Mic**, the npm package is
`decky-mobile-mic`, and the ZIP root/settings identity remains `micyou-decky`.
They are deliberately different. Preserve settings and runtime ownership checks.

## Official runtime and preflight

The ZIP ships wrapper sources, compiled frontend, library sources and notices,
not the MicYou executable or AppImage. Setup downloads the official MicYou v2.2.3
AppImage, verifies its full size/hash, runs its extraction runtime in a constrained
non-root worker, and verifies only the five allowlisted output files before atomic
activation. No system package installation, OS modification or MicYou fork is used.

`ensure()` must pass before Ready. `verified_root()` rehashes and preflights again
on Start; it cannot repair/download. ELF loader diagnostics (not just exit status),
ALSA PCM/control modules, tool versions and the user PipeWire Core are checked.
Each native preflight subprocess is time-bounded. It does not open audio devices,
create nodes, start a server or change defaults. Host/session failures retain a
verified generation. Library-floor failures are non-retryable; other failures use
explicit diagnostics. See [compatibility](compatibility.md).

## Process lifetime and limits

The backend owns the guardian. The guardian owns the CLI and its process group,
acts as child subreaper, and holds the runtime ownership lock. Normal Stop closes
the guardian’s input; it delivers SIGINT, waits for graceful cleanup, then kills
remaining group members while the leader identity is pinned.

The guardian sets `PR_SET_PDEATHSIG=SIGINT` in the CLI child before exec, with a
parent-PID recheck for the fork/exec race. This is not inherited by helper forks.
The backend keeps the CLI session ID and start time; if the guardian dies, it
allows a short graceful window and reaps only members of that session. It opens
a `pidfd`, rechecks start time and session, then signals through that fd to avoid
PID reuse. It never matches processes by executable name.

The backend creates and drains the CLI output pipe; the guardian holds a duplicate
read end for draining after backend death. A guardian crash therefore does not
break the CLI’s cleanup writes. Stop performs session recovery before closing
that reader. Reaping is serialized before a new Start can acquire the same state.

Known limits retained from the functional baseline:

- If the guardian dies before the backend records the CLI identity, only the kernel
  parent-death signal is available. Startup can leave a virtual sink object until
  the next MicYou setup. No name-based node sweep is added.
- If the startup `/proc` identity read fails, safe session recovery is unavailable.
- Simultaneous backend and guardian loss removes the recovery supervisor. The CLI
  gets SIGINT, but helper cleanup is not independently guaranteed in that case.
- Forced termination may prevent restoration of the original default input.
- Setup uses a SHA-256 anchor inside the ZIP, not an independent upstream signature.
- Cold-start/stop windows are finite; slow hosts can need a retry. Cleanup errors
  must not be presented as successful Stop.

Tests use graceful and signal-ignoring children, listeners and unrelated sentinel
sessions to distinguish cleanup from accidental killing. Containers are not proof
of physical audio, exact Steam picker labels, or default restoration on every OS.

## Audio identity

The unchanged MicYou CLI uses `MicYouVirtualSink` and `MicYouVirtualMic` for routing,
existence checks, default selection and cleanup. The wrapper retains these names.
Its guardian-private `pw-loopback` forwarder matches the pinned invocation and sets
`node.description`, `node.nick` and `media.name` to **Decky Mobile Mic**. It execs
the real helper to preserve process ownership and leaves other calls untouched.
There is no global PipeWire/WirePlumber rule, duplicate source or device rename.
If the shim cannot be prepared or the invocation changes, labels fall back to upstream.
Do not share those technical names with a concurrent standalone MicYou instance.
Applications may display either the friendly or technical name; this is intentional.

## Sources and frontend relinking

The bundle incorporates `@decky/api` 1.1.3 under [LGPL 2.1](../licenses/decky-api-LGPL-2.1.txt).
The ZIP includes its complete pinned tracked source/build files at `vendor/decky-api/`,
wrapper source, lockfile, build config and sourcemap. The source revision is
`d1b7f16070777a0ada939cbacd3606eeba0574f5`, npm’s gitHead and loader-api v1.1.3.
You may modify the combined frontend for your own use and reverse engineer it to
debug those modifications without restriction from this project. The library
remains LGPL; retain its notices and source/relinking rights.

On a build workstation with the pinned tools, extract a fresh copy of the official
ZIP and enter its `micyou-decky` directory. Keep the original ZIP two directories
above that root for the example below, or adjust the path. Install the wrapper
with `pnpm install --frozen-lockfile --ignore-scripts`, edit `vendor/decky-api/src/`,
then run:

```sh
set -e
pnpm --dir vendor/decky-api install --frozen-lockfile --ignore-scripts
pnpm --dir vendor/decky-api exec tsc --project tsconfig.json --types react,react-router
# Replace only this extracted copy’s symlink, never a pnpm store directory.
test -L node_modules/@decky/api
unlink node_modules/@decky/api
ln -s ../../vendor/decky-api node_modules/@decky/api
pnpm build
python3 scripts/package-plugin.py --relink-from ../../decky-mobile-mic-v0.1.1.zip \
  --relinked-dist dist --output ../../decky-mobile-mic-local-relinked.zip
```

The local ZIP replaces only compiled frontend and sourcemap. `SOURCE.json` marks
it locally relinked and checksums what it ships; its bundled sources are from the
original ZIP, not your working edits. Keep your modified source separately. Never
present a locally relinked ZIP as an official release.

[Third-party notices](../THIRD_PARTY_NOTICES.md) explain the license boundaries.
Any future native redistribution requires a separate Corresponding Source and
notice review; upstream source availability alone is not proof of GPL compliance.
