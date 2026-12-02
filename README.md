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

The exact M11 candidate ZIP (SHA-256 `40cd2b9e6136cc176f5d5cb54dfa2e7634af751082ff823c26a5ff26f5385ddf`) was installed and read back on **Bazzite 44.20260919.0 / Decky Loader 3.3.0** on December 2, 2026. Runtime and plugin order showed exactly one `Decky Mobile Mic` entry and no legacy `MicYou` entry. The installed manifest and packaged files matched the ZIP, and both saved-history records were preserved. No MicYou CLI process was running, and the microphone server was not started for this check.

An earlier manual session reported Android native Wi-Fi status and audible Web-mode audio in Discord Mic Test. The audio result was user-reported; no recording was retained. The source screenshots and raw target readbacks are not included here, so those observations are not independently reproducible from this repository. **This evidence predates the alpha and does not validate the alpha kit or a local assembly.**

**Not verified:** iPad routes, external microphones/headsets, audible capture through native Wi-Fi, and game-specific voice chat.

## Install and use

The alpha is distributed as a wrapper kit through the [GitHub release](https://github.com/Cobesz/decky-mobile-mic/releases): download the kit, obtain MicYou directly from upstream, and assemble your own Decky ZIP. The release page publishes the kit's SHA-256. See the [alpha assembly guide](docs/ALPHA.md).

To install the alpha:

1. Install Decky Loader on a compatible SteamOS/Bazzite system.
2. Obtain the wrapper kit and follow the alpha guide to assemble the **local installation ZIP**. Neither the kit nor GitHub's source-code ZIP is directly installable.
3. In Decky, enable Developer Mode and select **Install Plugin from ZIP**.
4. Open Decky Mobile Mic and choose **MicYou app / Wi-Fi** or **Phone browser / Web**.
5. Start the server only when needed, then stop it when finished.

The ZIP root and Decky settings directory intentionally remain `micyou-decky` to preserve existing client history. Do not rename or delete that settings directory during a manual upgrade. The [user guide](USER-GUIDE.md) covers setup, troubleshooting and rollback.

## Privacy and network safety

- The wrapper does not record audio. New history is saved only when you opt in for that server session. It stays in Decky settings and may contain LAN addresses, aliases and timestamps. Clear it when no longer needed and do not share the history file in bug reports.
- The native Wi-Fi mode uses MicYou’s upstream LAN service; this wrapper adds no authentication or encryption. Use it only on a trusted local network. Do not expose or port-forward it to the internet.
- Web mode uses MicYou’s HTTPS server. Certificate trust and microphone permission are handled by the mobile browser and device.
- The user controls when the server starts; this README’s verification did not start it or change audio routing.

## Development

The UI is built with pnpm/Rollup and TypeScript. The CLI and required resources are extracted from a pinned official MicYou AppImage and recorded in `upstream/artifact-lock.json`.

```sh
pnpm install --frozen-lockfile --ignore-scripts
pnpm build
pnpm exec tsc --noEmit
bash scripts/ci-run-python-tests.sh
```

The local suite uses fixtures. The real-input packaging check validates the ZIP separately, without running MicYou. Neither check verifies Decky installation or audio on a device. See [Contributing](CONTRIBUTING.md) for tooling and checks, and [Security](SECURITY.md) for private reporting guidance.

## Upstream and licensing

The bundled CLI is pinned to [MicYou](https://github.com/MicYou-Dev/MicYou) `v2.2.3` at commit `4bd5d9f31baf4eba2c66fcfc8036304069dcf1de`. `SOURCE.json` in the ZIP records upstream and wrapper provenance; the package also includes the upstream license and resource notices.

The original Decky Mobile Mic wrapper is licensed under the [MIT License](LICENSE), copyright Cobesz. Third-party components retain their own licenses. See [Third-party notices](THIRD_PARTY_NOTICES.md) for the separate obligations of the template, compiled frontend and native MicYou payload.

## Public-release status

Source publication, a redistributable ZIP and a store listing are separate approvals. See [release guidance](docs/RELEASING.md) for the checks required before any release.
