# Decky Mobile Mic

**Turn your phone into a microphone for your Steam Machine.**

Playing from the couch with a controller and speakers, but no microphone for voice
chat? Use the phone you already have instead of buying a USB microphone or gaming
headset.

Decky Mobile Mic handles first-time setup automatically and lets you start and stop
the server from Decky Loader in Game Mode. Connect through **MicYou app** or
**Phone browser**.

Built with Steam Machine couch setups in mind. Compatible Bazzite and Steam Deck
setups can use it too.

## Highlights

- Use your phone’s microphone in games, voice chat, and other apps.
- Connect with the **MicYou app** or **Phone browser**.
- Scan a QR code or open the displayed address for the browser connection.
- Automatic first setup downloads and verifies the required runtime.
- See connection status and stop the server without leaving Game Mode.
- Save connection history locally only when you choose to.

## Screenshots

![Decky Mobile Mic with a phone connected through Phone browser](docs/images/phone-browser.png)

| MicYou app connected | Ready to start |
| --- | --- |
| ![MicYou app connection with host and port](docs/images/micyou-app.png) | ![Connection choices and Start server action](docs/images/ready.png) |

Screenshots use synthetic demo data and documentation-only addresses.

## Install

You need [Decky Loader](https://github.com/SteamDeckHomebrew/decky-loader) first.

1. Download the plugin ZIP under **Assets** from the
   [latest official release](https://github.com/Cobesz/decky-mobile-mic/releases/latest).
   Choose the plugin ZIP, not **Source code (zip)**, and keep it unextracted.
2. In Decky settings, enable **General → Developer mode**.
3. Open **Developer**, then select **Browse** beside **Install Plugin from ZIP File**
   and choose the ZIP.
4. Open **Decky Mobile Mic** while connected to the internet. Wait for automatic
   setup to reach **Ready** before starting the server.

This is a ZIP installation, not a Decky Store listing. No separate host-side MicYou
installation is needed. See the [user guide](docs/user-guide.md) for
[system requirements](docs/compatibility.md), updates, removal, and troubleshooting.

## Connect and talk

Put your phone and gaming system on the same **trusted local network**.

1. Choose a connection method and use the Start action.
2. Connect your phone:

   | Connection method | On your phone |
   | --- | --- |
   | **MicYou app** | Open [MicYou](https://github.com/MicYou-Dev/MicYou) and discover the server, or enter the host and port shown in Decky. |
   | **Phone browser** | Scan the QR code or open the displayed HTTPS address. Read the [certificate guidance](docs/user-guide.md#phone-browser-and-permissions) first. |

3. Allow microphone access, then select **Decky Mobile Mic** or **MicYouVirtualMic**
   as the input in your game or voice app. Use that app’s input test to check sound.
4. Stop the server in Decky when finished.

**Connected** confirms a phone connection, not that audio is reaching your game.

## Privacy and safety

Use only a trusted local network: connections are not authenticated, and native
MicYou app audio is unencrypted. Do not expose the server to the internet.
The browser connection uses a self-signed HTTPS certificate. Connection history
is off by default. See the [privacy and safety guide](docs/user-guide.md#privacy-and-safety)
for permissions, local storage, and upstream audio handling.

## Support and contributions

Use [GitHub Issues](https://github.com/Cobesz/decky-mobile-mic/issues) for bugs and
suggestions. Include OS, Decky and plugin versions, and the connection method;
leave out private network details and recordings. See [Contributing](CONTRIBUTING.md)
for development, and the [security policy](SECURITY.md) for private vulnerability reporting.

## AI assistance

Decky Mobile Mic was developed with **substantial AI assistance** using
[OpenCode](https://opencode.ai/) and Hermes Agent for implementation, tests,
documentation, and reviews. The maintainer sets the direction, reviews changes,
and remains responsible for release decisions.
AI assistance is not a quality guarantee; independent reviews and contributions are welcome.

## Credits and license

[MicYou](https://github.com/MicYou-Dev/MicYou) provides the phone clients, browser
client, microphone streaming, and audio integration.
[SteamDeckHomebrew](https://github.com/SteamDeckHomebrew) provides Decky Loader,
its API, and the plugin template.

This is an independent project, not an official product of Valve, MicYou, or
SteamDeckHomebrew. The original wrapper is [MIT-licensed](LICENSE); dependencies
retain their own licenses. See [Third-party notices](THIRD_PARTY_NOTICES.md).
