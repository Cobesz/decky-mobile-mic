# Contributing to Decky Mobile Mic

Search existing issues first. Keep reports and patches focused. Report suspected
vulnerabilities privately through [Security](SECURITY.md), not a bug or PR.
Do not share active QR codes, local addresses, phone names, history, or recordings.

The wrapper controls the official MicYou server; the audio engine and phone clients
belong upstream. Discuss changes to setup, network exposure or audio routing before
implementing them. Do not add a native binary or change a dependency pin casually.

## Development

Follow [development and architecture](docs/development.md) for the pinned tools,
clean-checkout tests, optional isolated audio tests, source relinking and code map.
Use [releasing](docs/releasing.md) for the CI-built installation ZIP.
Do not commit generated bundles, dependencies, downloads, logs or device settings.

A PR should explain the change, list tests actually run, and identify skips or
unverified behavior. For device testing, give the OS, Decky Loader and plugin versions
and connection mode. Report installation, startup, client connection and audible
input separately. A green indicator or passing container test is not a hardware test.

AI-assisted contributions are welcome. Explain the behavior and verify the result;
the contributor remains responsible for the patch. Independent reviews are welcome.
