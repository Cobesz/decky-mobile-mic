# Decky Mobile Mic

**Use your phone as a microphone, with controls right in Game Mode.** Decky Mobile Mic brings [MicYou](https://github.com/MicYou-Dev/MicYou) to Decky Loader. Connect with the MicYou app over Wi-Fi, or scan a QR code to use your phone’s browser instead.

> **Experimental alpha.** Built for SteamOS and Bazzite; see [Compatibility](#compatibility) for what’s been tested.

## What you can do

- Start and stop MicYou from the Decky menu and see when a phone connects.
- Connect with the MicYou app over Wi-Fi or use Web mode without installing a phone app.
- Let Decky prepare MicYou automatically on first use. No terminal or separate MicYou download on the gaming device.

## Install

1. In [GitHub Releases](https://github.com/Cobesz/decky-mobile-mic/releases), download `decky-mobile-mic-v0.1.0-alpha.2.zip` under **Assets**. Don’t use GitHub’s **Source code (zip)**.
2. In [Decky Loader](https://github.com/SteamDeckHomebrew/decky-loader), enable **Developer Mode**, then choose **Settings → Developer → Install Plugin from ZIP File**. Select the ZIP without extracting it.
3. Open **Decky Mobile Mic** while online. The plugin downloads and verifies the required MicYou files automatically. Wait until it’s ready before starting the microphone server.

Already have the plugin? See [updating and removing the plugin](USER-GUIDE.md) before installing another ZIP.

## Connect your phone

Put both devices on the same trusted local network. In Decky Mobile Mic, choose a mode and select **Start**:

| Mode | On your phone |
| --- | --- |
| **MicYou app / Wi-Fi** | Open the MicYou app and connect using the address and port shown in Decky. |
| **Phone browser / Web** | Scan the QR code or open the shown HTTPS address in your mobile browser. Allow microphone access if prompted. |

Select the MicYou virtual microphone in the receiving app if it appears, then use that app’s input test. A connection indicator alone doesn’t confirm that audio is reaching the app. Select **Stop** in Decky when you’re done. See the [user guide](USER-GUIDE.md) for troubleshooting.

## Compatibility

| Platform | What’s been tested |
| --- | --- |
| Bazzite | An earlier build installed and appeared in Decky on physical hardware. During development, an Android phone connected in both modes, and the maintainer heard Web-mode audio in Discord’s mic test. |
| SteamOS | Physical testing is pending. |

For this alpha, automatic setup was exercised on Linux in a container, not on a handheld. Installation and audio with this ZIP are still unverified on physical hardware. Audible audio in native Wi-Fi mode and in-game voice chat haven’t been confirmed. This alpha targets x86-64 Linux with Decky Loader and requires glibc 2.43 or newer.

## Privacy and network safety

Decky Mobile Mic doesn’t record audio. Connection history is off unless you opt in for that session. Saved history stays on the device and can include local IP addresses, aliases and timestamps; you can clear it in Decky.

Use both modes only on a trusted local network and never port-forward the service to the internet. Native Wi-Fi traffic is unencrypted, and neither mode verifies who is connecting. Web mode uses HTTPS; only open the address shown on your own device, and don’t bypass browser certificate warnings or trust an unexpected certificate.

## About this project

I built this as a personal project to make MicYou easier to use from Game Mode. AI tools helped substantially with implementation, research, tests, documentation and review. Separate AI agents reviewed changes; that’s not a human security audit. I set the direction, make the release decisions and am responsible for what ships. Automated tests and hands-on hardware checks cover different things, and the compatibility table reflects that.

## Contributing

Tried it on your setup? Feedback and bug reports are welcome in [GitHub Issues](https://github.com/Cobesz/decky-mobile-mic/issues). Include your OS, Decky version, and connection mode, but leave out local addresses, QR codes and connection history. For patches, see [Contributing](https://github.com/Cobesz/decky-mobile-mic/blob/main/CONTRIBUTING.md). For vulnerabilities, see [Security](https://github.com/Cobesz/decky-mobile-mic/blob/main/SECURITY.md).

## Credits and license

Thanks to the [MicYou team](https://github.com/MicYou-Dev/MicYou) for the phone clients, microphone streaming and audio integration this plugin relies on, and to [SteamDeckHomebrew](https://github.com/SteamDeckHomebrew) for Decky Loader and its plugin template. This is an independent project, not an official MicYou, Decky Loader or Valve product.

The original Decky Mobile Mic wrapper is [MIT-licensed](LICENSE). Dependencies and other third-party work retain their own licenses; see [Third-party notices](THIRD_PARTY_NOTICES.md).
