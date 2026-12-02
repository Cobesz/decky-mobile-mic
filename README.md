# Decky Mobile Mic

**A small Decky control panel for MicYou’s existing phone-microphone server.** Start and stop the existing MicYou CLI from SteamOS/Bazzite Game Mode, choose a native Wi-Fi or mobile-browser connection, and see server and client status separately.

> **Project status:** experimental alpha. This is an independent community project, not an official MicYou, Decky Loader, or Valve release, and it is not in the Decky Store.

## What it does

Decky Mobile Mic is a thin wrapper around the pinned MicYou Linux CLI. It reuses MicYou’s existing connection modes rather than implementing a second audio engine or phone protocol.

| Mode | Phone side | What Decky provides |
|---|---|---|
| **Wi-Fi** | Connect with the existing MicYou mobile app on the same trusted LAN | Host address/port, native-client status, and locally remembered client history |
| **Web** | Open the HTTPS address in a mobile browser; the QR code opens this browser client | Web URL/QR and an aggregate browser-client count |

```text
MicYou mobile app ── native Wi-Fi ──┐
                                    ├── existing MicYou CLI on SteamOS/Bazzite
Mobile browser ───── Web/HTTPS ─────┘
                                           ▲
                                  Decky Mobile Mic controls
```

Native history uses a best-effort platform/IP label, not a permanent device identity. Web history is aggregate-only; it does not identify individual browser devices.

## What it does not do

- It does not add a separate audio engine, mobile app, or transport protocol.
- It does not record or store audio.
- It does not provide live mute, gain, or level-meter controls.
- A running server or connected-client indicator does **not** by itself prove audible audio.
- The Web QR opens a browser page; it does not configure or pair the native MicYou app.

## Compatibility and verification

The alpha requires an x86-64 Linux host with Decky Loader and internet access for initial MicYou setup. The pinned MicYou CLI references `GLIBC_2.43`; the library ABI available to the Decky child process must satisfy it. **The automatic setup and exact AppImage-derived runtime are not yet verified on SteamOS or Bazzite.** A standalone MicYou desktop app working on a host does not verify this setup.

An earlier, different build was installed on Bazzite 44.20260919.0 / Decky Loader 3.3.0, and a prior manual session reported Android native Wi-Fi status and audible Web-mode audio in Discord Mic Test. Those observations do not verify this alpha's installation, compatibility or audio. The underlying device evidence is not included in this repository.

**Not verified:** iPad routes, external microphones/headsets, audible capture through native Wi-Fi, and game-specific voice chat.

## Install and use

The alpha ZIP is a Decky installation package. It does not contain MicYou. On first setup, the plugin obtains the pinned official MicYou Linux AppImage directly from MicYou, checks it against its artifact lock and prepares the dependency locally. You do not need a terminal or a separate MicYou download on the Deck.

To install the alpha:

1. Get the approved alpha plugin ZIP and check it against the separately published SHA-256. GitHub's automatically generated source ZIP is not installable.
2. With Decky Loader installed, enable Developer Mode and choose **Install Plugin from ZIP File**. Select the alpha ZIP as downloaded.
3. Open **Decky Mobile Mic** while online. Once MicYou is ready, select **MicYou app / Wi-Fi** or **Phone browser / Web** and start the server only when needed; stop it when finished.

The ZIP root and Decky settings directory intentionally remain `micyou-decky`. For a local ZIP upgrade, back up those settings privately and uninstall the current plugin in Decky before installing the replacement. See the [user guide](USER-GUIDE.md#troubleshooting-and-rollback).

## Privacy and network safety

- The wrapper does not record audio. New history is saved only when you opt in for that server session. It stays in Decky settings and may contain LAN addresses, aliases and timestamps. Clear it when no longer needed and do not share the history file in bug reports.
- The native Wi-Fi mode uses MicYou’s upstream LAN service; this wrapper adds no authentication or encryption. Use it only on a trusted local network. Do not expose or port-forward it to the internet.
- Web mode uses MicYou’s HTTPS server. Certificate trust and microphone permission are handled by the mobile browser and device.
- The user controls when the server starts; this README’s verification did not start it or change audio routing.

## Development

The UI is built with pnpm/Rollup and TypeScript. `upstream/artifact-lock.json` records the separately fetched AppImage and the expected MicYou files. See the [alpha guide](docs/ALPHA.md) for the developer packaging and frontend relinking routes.

```sh
pnpm install --frozen-lockfile --ignore-scripts
pnpm build
pnpm exec tsc --noEmit
bash scripts/ci-run-python-tests.sh
```

The local suite uses fixtures. The real-input packaging check validates the ZIP separately, without running MicYou. Neither check verifies Decky installation or audio on a device. See [Contributing](CONTRIBUTING.md) for tooling and checks, and [Security](SECURITY.md) for private reporting guidance.

## Upstream and licensing

The separately fetched dependency is pinned to [MicYou](https://github.com/MicYou-Dev/MicYou) `v2.2.3` at commit `4bd5d9f31baf4eba2c66fcfc8036304069dcf1de`. `SOURCE.json` records wrapper and dependency provenance. The ZIP includes applicable wrapper/frontend notices, build inputs, the pinned Decky API source, and MicYou's upstream license text for reference; it does not redistribute the upstream binary or its resources.

The original Decky Mobile Mic wrapper is licensed under the [MIT License](LICENSE), copyright Cobesz. Third-party components retain their own licenses. See [Third-party notices](THIRD_PARTY_NOTICES.md) for the separate obligations of the template, compiled frontend and native MicYou payload.

## Public-release status

Source publication, a redistributable ZIP and a store listing are separate approvals. See [release guidance](docs/RELEASING.md) for the checks required before any release.
