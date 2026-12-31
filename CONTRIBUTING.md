# Contributing to Decky Mobile Mic

Search existing issues before opening a report or proposing a change. Keep patches
focused, and discuss changes to setup, audio routing, network exposure, or dependency
pins before implementing them. The plugin controls the official MicYou server;
its audio engine and phone clients belong upstream.

Report vulnerabilities privately through the [security policy](SECURITY.md), not
in an issue or pull request. Never attach active QR codes, local addresses, client
history, recordings, credentials, or unsanitized logs.

## Development

Follow [development and architecture](docs/development.md) for pinned tools,
clean-checkout test commands, isolated audio tests, packaging, and frontend
relinking. See [releasing](docs/releasing.md) for the official CI-built ZIP.
Do not commit generated bundles, dependencies, downloaded runtimes, secrets,
tokens, keys, device settings, client history, or private network details.
Keep GitHub Actions pinned to commit SHAs with minimal permissions, and do not
disable CodeQL, Dependabot, secret scanning, or release-scope checks.

A pull request should explain what changed and why, list checks performed, and
note any failures, skips, or behavior not verified. For connection or audio reports,
include OS, Decky Loader, plugin, and client versions and the connection method.
Distinguish a connection indicator from audible input in the receiving app.

AI-assisted contributions are welcome. Understand and verify the submitted work;
the contributor remains responsible for the patch.
