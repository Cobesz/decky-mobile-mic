# v0.1.0 — Initial Public Release

Turn your phone into a microphone for your Steam Deck, with controls in Decky’s
Game Mode menu. Download → Install → Connect → Talk.

## Highlights

- MicYou app / Wi-Fi and Phone browser / Web modes.
- Automatic runtime setup and a Web QR code without manual address selection.
- Clear connection status, Start/Stop controls, and optional local history.

## Install and connect

Download `decky-mobile-mic-v0.1.0.zip` under **Assets**, not **Source code (zip)**.
With Decky Loader installed, enable **General → Developer mode** in Decky settings,
then open **Developer** and select **Browse** beside **Install Plugin from ZIP File**. Open the plugin online and
wait for Ready. Choose a mode, press Start, and connect the app or scan the Web QR.
Select **Decky Mobile Mic** or **MicYouVirtualMic** in your receiving app and test
its input. Choose Stop server when finished. See the [user guide](user-guide.md).

## Platforms and limits

The maintainer manually tested the reference functionality and UX on a Steam Machine
and a Bazzite desktop. Exact software versions were not supplied; that acceptance
is not a test of this new ZIP. SteamOS 3.9+ or a recent compatible Bazzite release
is expected. Older systems may not run the pinned runtime. See
[compatibility](compatibility.md) for technical requirements and evidence limits.

Use only trusted local networks. Neither mode authenticates phones, and app/Wi-Fi
audio is unencrypted. Web uses a self-signed certificate; HTTPS is not pairing.
Connected does not prove audible audio. A hard crash can require restoring your
original input, and cleanup has documented [limits](development.md#process-lifetime-and-limits).

## Support and credits

For connection problems, see [troubleshooting](user-guide.md#troubleshooting) or
[Issues](https://github.com/Cobesz/decky-mobile-mic/issues). Use the
[security policy](../SECURITY.md) for vulnerabilities. Do not share sensitive logs.

Thanks to MicYou for the clients and audio engine and SteamDeckHomebrew for Decky
Loader and its API/template. This is an independent project. The wrapper is MIT;
third-party work retains its own [licenses](../THIRD_PARTY_NOTICES.md).
