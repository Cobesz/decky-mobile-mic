# Contributing to Decky Mobile Mic

Search existing issues before opening a new one. Use the issue forms for bugs and feature requests, and see [SECURITY.md](SECURITY.md) for suspected vulnerabilities. Keep discussions respectful and focused on the work.

Keep pull requests small and focused. Open an issue before starting a substantial change, especially one that changes network exposure, audio routing, or the bundled MicYou CLI. This plugin wraps the existing MicYou server; it does not implement a separate audio engine, mobile app, or connection protocol.

## Local checks

From a clean checkout with Git and Bash, use the CI versions: Node.js `24.23.0`, pnpm `10.34.9` and Python `3.13.18`.

```sh
pnpm install --frozen-lockfile --ignore-scripts
pnpm build
pnpm exec tsc --noEmit
bash scripts/ci-run-python-tests.sh
```

These checks use synthetic package inputs and controlled child processes. They do not require a Steam Deck, a phone or the upstream AppImage. For an exact packaging integration check, first build the frontend. On Ubuntu 24.04 with `curl`, Git and `squashfs-tools` (`1:4.6.1-1build1` in CI), run `python3 scripts/ci-check-exact-package.py`. It needs internet access to obtain the pinned inputs in [the artifact lock](upstream/artifact-lock.json), then builds and checks the ZIP twice without running MicYou. Do not commit extracted binaries or other build outputs.

In your pull request, list the checks you ran and what you did not test. For a device test, include the OS, Decky Loader version, plugin build, and connection mode. Report server startup, client connection, and audible audio separately; one does not prove the others.

Keep credentials, audio recordings, device names, network addresses, and unredacted logs or QR codes out of issues, pull requests, and commits.
