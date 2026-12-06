# Decky Mobile Mic

**Turn your phone into a microphone for your Steam Deck.**

Choose a connection mode, start the server, and connect your phone, all from
Decky Loader in Game Mode. Use the MicYou phone app or your phone’s browser.

**Download → Install → Connect → Talk.**

## Download

Get the installable ZIP from the [official releases](https://github.com/Cobesz/decky-mobile-mic/releases).
For version 0.1.1, choose **`decky-mobile-mic-v0.1.1.zip`** under **Assets**
once that release is available.
Do not download GitHub’s automatically generated **Source code (zip)**.

This plugin is installed from a ZIP, not from the official Decky Store.
Version 0.1.1 is a narrow Bazzite/Btrfs setup fix, not a promise of universal compatibility.
The existing v0.1.0 release remains unchanged and retrievable; it is not renamed.

## Features

- Use your phone’s microphone in games, voice chat, and other apps on your Deck.
- Connect through the **MicYou app / Wi-Fi** or **Phone browser / Web**.
- Scan the automatically displayed QR code in Web mode, or enter its address.
- Let the plugin download and verify what it needs on first use.
- See connection status and stop the server without leaving Game Mode.
- Optionally save connection history locally, only when you choose to.

## Install

You need [Decky Loader](https://github.com/SteamDeckHomebrew/decky-loader) first.

1. Download the plugin ZIP above and keep it unextracted.
2. Open Decky’s settings. Under **General**, enable **Developer mode**.
3. Open **Developer**, then select **Browse** beside **Install Plugin from ZIP File**.
   Choose the ZIP.
4. Open **Decky Mobile Mic** while connected to the internet.
5. Wait for automatic setup to reach **Ready** before starting the server.

No terminal commands or separate host-side dependency installation are required.
For updates and removal, follow the [user guide](docs/user-guide.md#updates-and-removal).

## Connect and talk

Put your phone and Deck on the same **trusted local network**, then:

1. Choose a mode in Decky Mobile Mic and press **Start**.
2. Connect your phone using the matching method:

   | Mode | On your phone |
   | --- | --- |
   | **MicYou app / Wi-Fi** | Open [MicYou](https://github.com/MicYou-Dev/MicYou) and discover the server, or enter the host and port shown by Decky. |
   | **Phone browser / Web** | Scan the QR code or open the HTTPS address below it. Read the [certificate guidance](docs/user-guide.md#web-mode-and-browser-permissions) before proceeding. |

3. Allow microphone access if your phone asks.
4. Select **Decky Mobile Mic** or **MicYouVirtualMic** as the input in the receiving app.
5. Use that app’s input test to check that it can hear you.
6. Choose **Stop server** in Decky when you are finished.

**Connected** confirms a phone connection, not that audio is reaching your game.
Need help? See [troubleshooting](docs/user-guide.md#troubleshooting).

## Compatibility

The maintainer reports a successful **v0.1.0 Steam Machine** test, not a Steam Deck
test. Earlier reference functionality was also tested on a **Bazzite desktop**.
A later Bazzite/Btrfs diagnostic confirmed a v0.1.0 setup failure and an isolated
fresh-directory-handle correction; it did not test phone connections or audible audio.
SteamOS 3.9 or newer, or a recent compatible Bazzite release, is expected; older
systems may not work. The new 0.1.1 ZIP has not passed hardware acceptance.
See the [technical requirements and test evidence](docs/compatibility.md),
including what still needs testing on the new 0.1.1 ZIP.

## Privacy and safety

Use this only on a trusted local network. **Connections are not authenticated**,
and **MicYou app / Wi-Fi traffic is unencrypted**. Do not expose the service to
the internet or configure port forwarding. Stop it when not in use.

Web mode uses a self-signed HTTPS certificate, not verified phone pairing.
Connection history is off by default; saved entries stay locally and can be cleared.
The wrapper does not implement audio recording. See the [user guide](docs/user-guide.md#privacy-and-safety)
for upstream audio handling, browser permissions, and stored connection details.

## Development and AI transparency

Decky Mobile Mic was developed with **substantial AI assistance**, including
[OpenCode](https://opencode.ai/) and Hermes Agent, for implementation, tests,
documentation, and code reviews. As maintainer, Cobesz sets the product direction,
tests on physical hardware, and takes responsibility for release decisions.

The source, tests, and build workflows are available for inspection when this
repository is public. Independent reviews and contributions are welcome.
AI assistance is not a quality guarantee.

## Support and contributions

Use [GitHub Issues](https://github.com/Cobesz/decky-mobile-mic/issues) for bugs and suggestions.
Include OS, Decky and plugin versions, and the connection mode. Never share active
QR codes, local addresses, connection history, or unsanitized logs.
See [Contributing](CONTRIBUTING.md) for patches and development checks.
Report vulnerabilities through the [security policy](SECURITY.md), not a public issue.

## Credits and license

[MicYou](https://github.com/MicYou-Dev/MicYou) provides the phone clients, microphone
streaming, browser client, and audio integration. [SteamDeckHomebrew](https://github.com/SteamDeckHomebrew)
provides Decky Loader, its API, and the plugin template this work builds on.

This is an independent project, not an official product of Valve, MicYou, or
SteamDeckHomebrew. The original wrapper is [MIT-licensed](LICENSE); dependencies
retain their own licenses. See [Third-party notices](THIRD_PARTY_NOTICES.md).
