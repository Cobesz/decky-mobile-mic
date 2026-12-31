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
`react@19.3.1`, `react-dom@19.3.1`, `qrcode.react@4.2.0`, `@resvg/resvg-js`,
and `PYTHON` to an interpreter with OpenCV and NumPy. Clear conflicting
`PYTHONPATH` settings. It decodes a real rendered SVG using test-only addresses.
The opt-in SVG unit test is additional coverage; the packaged QR test below
runs by default in GitHub Actions.

### Packaged browser tests

CI builds the same install ZIP it makes available for review or release, then
runs Chromium and iPhone-sized WebKit against that ZIP. The test mounts the
shipped UI bundle in React with a minimal Decky API adapter. The shipped backend
checks a real Linux socket; the LAN inventory and failed route lookup are fixtures.
The test decodes the rendered QR, scans it into the exact MicYou HTML from the
locked source, checks English with an existing Chinese preference, and verifies
that stopping removes the code. These tests do not start a MicYou process or use
sound hardware. They run even for branch builds and on manual workflow runs.

On Linux, point the harness at a built plugin ZIP and the locked MicYou checkout:

```sh
export DECKY_TEST_ZIP=/absolute/path/to/plugin.zip
export MICYOU_SOURCE=/absolute/path/to/MicYou
npm ci --prefix tests/e2e --ignore-scripts
(cd tests/e2e && npx --no-install playwright install --with-deps chromium webkit)
npm --prefix tests/e2e test
```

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
| `src/index.tsx` | Decky UI, live status and automatic browser QR |
| `upstream/artifact-lock.json` | Official MicYou source/artifact/output hashes and sizes |
| `scripts/package-plugin.py` | Current wrapper-only installation ZIP and local frontend relinker |
| `.github/workflows/ci.yml` | Tests and tag-bound build/provenance |
| `tests/` | Runtime, frontend and package regressions; no device recordings |

Use `scripts/package-plugin.py` for the wrapper-only installation ZIP. Its
`WRAPPER` allowlist defines committed package inputs; `validate_members()` admits
only those files, the compiled frontend/sourcemap, pinned API sources, and the
required notices. It rejects native payloads and unexpected archive paths.
The packager imports source-pin and bundle-inventory checks from
`package-alpha-kit.py`; keep that build dependency when working from source.
Other assembly scripts are not the release or end-user installation path.
Do not distribute locally assembled native payloads as plugin releases.

The display identity is **Decky Mobile Mic**, the npm package is
`decky-mobile-mic`, and the ZIP root/settings identity remains `micyou-decky`.
They are deliberately different. Preserve settings and runtime ownership checks.

## Official runtime and preflight

The ZIP ships wrapper sources, compiled frontend, library sources and notices,
not the MicYou executable or AppImage. Setup downloads the official MicYou v2.3.0
AppImage over HTTPS from the official release endpoint, with redirects restricted
to approved GitHub asset hosts. It verifies the full size and SHA-256, executes
the verified AppImage inode for extraction in a time/resource-limited non-root
worker with no added privileges, and verifies the five allowlisted output files
before atomic activation. The worker is **not an OS sandbox**: the pinned upstream
extraction runtime executes code. The SHA-256 anchor is shipped inside the plugin,
not an independent upstream signature. No system package installation, OS
modification, or MicYou fork is used.

Runtime layout validation must list through a fresh no-follow directory handle
after population and confirm its inode identity. Preserve the strict layout,
size, hash, ownership, and permission checks; do not bypass them for a filesystem.

`ensure()` must pass before Ready. `verified_root()` rehashes and preflights again
on Start; it cannot repair/download. ELF loader diagnostics (not just exit status),
ALSA PCM/control modules, tool versions and the user PipeWire Core are checked.
Each native preflight subprocess is time-bounded. It does not open audio devices,
create nodes, start a server or change defaults. Host/session failures retain a
verified generation. Library-floor failures are non-retryable; other failures use
explicit diagnostics. See [system requirements](compatibility.md).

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

Cleanup limits:

- If the guardian dies before the backend records the CLI identity, only the kernel
  parent-death signal is available. Startup can leave a virtual sink object until
  the next MicYou setup. No name-based node sweep is added.
- If the startup `/proc` identity read fails, safe session recovery is unavailable.
- Simultaneous backend and guardian loss removes the recovery supervisor. The CLI
  gets SIGINT, but helper cleanup is not independently guaranteed in that case.
- Forced termination may prevent restoration of the original default input.
- Cold-start/stop windows are finite; slow hosts can need a retry. Cleanup errors
  must not be presented as successful Stop.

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

## CI, releases and security automation

The CI workflow runs the Python tests, frontend typecheck and build, verifies the
packaged browser E2E suite and release ZIP, and uploads provenance. On tag pushes
it also verifies the version/tag match and rejects tags that only change
documentation, tests, CI or release bookkeeping through
`scripts/check_release_scope.py`; the guard requires a runtime, package-builder or
dependency change since the previous release tag.

The CodeQL workflow scans Python and TypeScript/JavaScript on pushes to `main`,
pull requests and a weekly schedule; findings appear under Security → Code
scanning alerts. Dependabot pull requests skip CodeQL because they cannot run
untrusted scans with a write token; CI still tests their package.

`.github/dependabot.yml` groups minor/patch root npm/pnpm updates by production and
development dependencies, groups `tests/e2e` updates, and groups GitHub Actions
updates; major updates stay individual pull requests. The Dependabot automation
workflow labels production updates `release-pending`, critical production security
updates `security-release`, and major production updates `maintenance-release`,
then enables auto-merge for semver updates that touch only package/lock files or
workflow files after required CI checks pass. Failed checks leave the pull request
open for manual work. Releases remain manual and follow [releasing](releasing.md);
labels mark urgency, they do not publish a release.

The automation requires an `AUTOMATION_TOKEN` secret in both Actions and Dependabot
secrets; see [releasing](releasing.md#dependency-automation-and-security-settings).
Without it, Dependabot pull requests are still tested by CI but labeling and
auto-merge skip with a warning. The same releasing guide lists the repository
security settings that must stay enabled: secret scanning, push protection,
Dependabot alerts and security updates, private vulnerability reporting, auto-merge
and `main` branch protection with the CI check required.

## Sources and frontend relinking

The bundle incorporates `@decky/api` 1.2.0 under [LGPL 2.1](../licenses/decky-api-LGPL-2.1.txt).
The ZIP includes its complete pinned tracked source/build files at `vendor/decky-api/`,
wrapper source, lockfile, build config and sourcemap. The source revision is
`4c004aa33ac5e244b6ef4bbfc71310797427d3b5`, the loader-api v1.2.0 tag used by `@decky/api` 1.2.0.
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
release_tag="v$(node -p 'JSON.parse(require("fs").readFileSync("package.json", "utf8")).version')"
original_zip="../../decky-mobile-mic-${release_tag}.zip"
relinked_zip="../../decky-mobile-mic-${release_tag}-local-relinked.zip"
pnpm --dir vendor/decky-api install --frozen-lockfile --ignore-scripts
pnpm --dir vendor/decky-api exec tsc --project tsconfig.json --types react,react-router
# Replace only this extracted copy’s symlink, never a pnpm store directory.
test -L node_modules/@decky/api
unlink node_modules/@decky/api
ln -s ../../vendor/decky-api node_modules/@decky/api
pnpm build
python3 scripts/package-plugin.py --relink-from "$original_zip" \
  --relinked-dist dist --output "$relinked_zip"
```

The local ZIP replaces only compiled frontend and sourcemap. `SOURCE.json` marks
it locally relinked and checksums what it ships; its bundled sources are from the
original ZIP, not your working edits. Keep your modified source separately. Never
present a locally relinked ZIP as an official release.

[Third-party notices](../THIRD_PARTY_NOTICES.md) explain the license boundaries.
Any future native redistribution requires a separate Corresponding Source and
notice review; upstream source availability alone is not proof of GPL compliance.
