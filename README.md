# Decky Mobile Mic

**Use your phone as a microphone, with controls right in Game Mode.** Decky Mobile Mic brings [MicYou](https://github.com/MicYou-Dev/MicYou) to Decky Loader. Connect with the MicYou app over Wi-Fi, or scan a QR code to use your phone’s browser instead.

> **Experimental alpha.**

## What you can do

- Start and stop MicYou from the Decky menu and see when a phone connects.
- Connect with the MicYou app over Wi-Fi or use Web mode without installing a phone app.
- Let Decky prepare MicYou automatically on first use. No terminal or separate MicYou download on the gaming device.

## Install

Requires x86-64 Linux, Decky Loader, glibc 2.43 or newer, and a working PipeWire audio session. See [compatibility and tested platforms](docs/COMPATIBILITY.md) for the expected SteamOS and Bazzite versions and the [user guide](USER-GUIDE.md) for runtime details.

1. In [GitHub Releases](https://github.com/Cobesz/decky-mobile-mic/releases), download `decky-mobile-mic-v0.1.0-alpha.7.zip` under **Assets**. Don’t use GitHub’s **Source code (zip)**.
2. In [Decky Loader](https://github.com/SteamDeckHomebrew/decky-loader), enable **Developer Mode**, then choose **Settings → Developer → Install Plugin from ZIP File**. Select the ZIP without extracting it.
3. Open **Decky Mobile Mic** while online. The plugin downloads and verifies the required MicYou files automatically. Wait until it’s ready before starting the microphone server.

Already have the plugin? See [updating and removing the plugin](USER-GUIDE.md) before installing another ZIP.

## Connect your phone

Put both devices on the same trusted local network. In Decky Mobile Mic, choose a mode and select **Start**:

| Mode | On your phone |
| --- | --- |
| **MicYou app / Wi-Fi** | Open the MicYou app and find the server on the same local network. You can also enter the address and port if Decky shows them. |
| **Phone browser / Web** | Start the server, then scan the QR code or enter the HTTPS address below it. Decky chooses a local IPv4 address automatically. |

Select **Decky Mobile Mic** in the receiving app if it appears, then use that app’s input test. The app may show the original name `MicYouVirtualMic` instead. A connection indicator alone doesn’t confirm that audio is reaching the app. Select **Stop** in Decky when you’re done. See the [user guide](USER-GUIDE.md) for troubleshooting.

## Privacy and network safety

Decky Mobile Mic doesn’t record audio. Connection history is off unless you opt in for that session. Saved history stays on the device and can include local IP addresses, aliases and timestamps; you can clear it in Decky.

Use both modes only on a trusted local network and never port-forward the service to the internet. Native Wi-Fi traffic is unencrypted, and neither mode verifies who is connecting. Web mode uses HTTPS; only open the address shown on your own device, and don’t bypass browser certificate warnings or trust an unexpected certificate.

## About this project

Decky Mobile Mic is a personal open-source project built with substantial AI assistance using [OpenCode](https://opencode.ai/). AI helps with implementation, testing, documentation, and code review. I set the direction and make the release decisions as the maintainer.

Alongside automated tests, I use two dedicated machines for development and hands-on testing: a Steam Machine and a desktop PC running Bazzite. Feedback and contributions are welcome.

## Contributing

Tried it on your setup? Feedback and bug reports are welcome in [GitHub Issues](https://github.com/Cobesz/decky-mobile-mic/issues). Include your OS, Decky version, and connection mode, but leave out local addresses, QR codes and connection history. For patches, see [Contributing](CONTRIBUTING.md). For vulnerabilities, see [Security](SECURITY.md).

## Credits and license

Thanks to the [MicYou team](https://github.com/MicYou-Dev/MicYou) for the phone clients, microphone streaming and audio integration this plugin relies on, and to [SteamDeckHomebrew](https://github.com/SteamDeckHomebrew) for Decky Loader and its plugin template. This is an independent project, not an official MicYou, Decky Loader or Valve product.

The original Decky Mobile Mic wrapper is [MIT-licensed](LICENSE). Dependencies and other third-party work retain their own licenses; see [Third-party notices](THIRD_PARTY_NOTICES.md).
