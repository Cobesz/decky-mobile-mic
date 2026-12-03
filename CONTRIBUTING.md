# Contributing to Decky Mobile Mic

Search existing issues before opening a bug or feature request. Report suspected vulnerabilities privately using the [security policy](SECURITY.md), not the bug form.

Keep pull requests focused. If you want to change how the plugin exposes the server, routes audio, or sets up MicYou, discuss it with maintainers first. The plugin controls MicYou’s existing server; the audio engine, mobile app and protocols belong upstream.

## Local checks

Use the same versions as CI: Node.js `24.23.0`, pnpm `10.34.9` and Python `3.13.18`. From a clean checkout with Git and Bash, run:

```sh
pnpm install --frozen-lockfile --ignore-scripts
pnpm exec tsc --noEmit
pnpm build
bash scripts/ci-run-python-tests.sh
```

These checks don’t need a phone, Steam Deck or the upstream AppImage. To build the installable ZIP, see the [release instructions](docs/RELEASING.md#build-the-zip). Don’t commit generated build files or extracted binaries.

In your pull request, say what you tested and what you didn’t. If you tested on a device, give the OS, Decky Loader version, plugin build and connection mode. Say separately whether the server started, the phone connected and the receiving app heard audio.

Remove credentials, device names, network addresses and QR codes from anything you share. Don’t attach audio recordings or client history.
