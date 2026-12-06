# User guide

Decky Mobile Mic controls MicYou from Decky Loader in Game Mode. For the short
installation walkthrough, see the [README](../README.md#install).

## First setup

Download the installable `decky-mobile-mic-v0.1.1.zip` from the official release once available,
not **Source code (zip)**. In Decky settings, enable **General → Developer mode**,
then open **Developer** and select **Browse** beside **Install Plugin from ZIP File**.
Keep the ZIP unextracted.
This is a manual ZIP installation, not a Decky Store listing.

Open the plugin while online. It downloads about 132 MB from the official MicYou
release and verifies the download and required files. Let setup finish before
pressing Start. No separate MicYou installation is needed on the Deck.
**Ready** means preparation and system checks passed, not that audio has been tested.
For supported system requirements and current evidence, see [compatibility](compatibility.md).

## Connect your phone

1. Use the same trusted local network on your phone and Deck.
2. Choose **MicYou app / Wi-Fi** or **Phone browser / Web**, then press **Start**.
3. In the MicYou phone app, discover the server or enter the address and port
   shown in Decky. For Web mode, scan the QR code or enter the HTTPS address.
4. Grant microphone permission only to the client you meant to use.
5. Select **Decky Mobile Mic** or **MicYouVirtualMic** as the input in your game,
   Steam voice settings, Discord, or another receiving app. Test the input there.
6. Choose **Stop server** when finished.

Status is grey when disconnected, yellow while waiting, green when a client is
connected, and red on a connection error. **Connected is not an audio-quality or
input-test result.** Additional technical information is under **Diagnostics**.

### Web mode and browser permissions

The QR code is an address shortcut, not a pairing secret. Web mode selects one
eligible local IPv4 address automatically; no manual address selection is needed.
With Ethernet and Wi-Fi on different networks, the selected connection may not
be the phone’s network. Put both devices on the network matching that address.

MicYou uses a self-signed certificate. A browser warning can be expected, but it
cannot prove that the page belongs to your Deck. Compare the entire address with
the address displayed in Decky. Do not proceed if it differs, is unexpected, or you
cannot verify it. Never install a system-wide trust certificate or disable browser
security to make this work. If the browser cannot safely open the page and grant
microphone permission, use the MicYou app instead. HTTPS encrypts Web traffic;
it does not authenticate the phone or make the service safe on a public network.
MicYou may cache the certificate and private key locally in its configuration
directory. Keep that configuration private; do not attach it to bug reports.
Close the tab and remove saved microphone permission when you no longer need it.

## Privacy and safety

Neither connection mode authenticates clients. Anyone who can reach the server
could connect or send audio. **MicYou app / Wi-Fi audio is unencrypted.**
Use only a trusted local network, never public or guest Wi-Fi. Do not port-forward
or expose the service to the internet. Showing one QR address does not restrict
MicYou to that interface; it can listen and advertise on other local interfaces.
The plugin does not change your firewall or require you to weaken it.

The wrapper controls server lifetime and connection status; it does not implement
audio recording or store audio recordings. Audio capture and streaming are handled
by the MicYou phone/browser client and its server. This is not a blanket claim
about every upstream client feature, a browser extension, or the receiving app.
Check the privacy settings of the client and app you use. Upstream echo cancellation
can also use computer speaker output as a reference; no-computer-audio-capture is
not a claim this wrapper makes.

### Optional client history

**Save client history for this session** is off by default. When enabled, the
plugin stores up to 128 recent entries in Decky’s local plugin settings. Entries
can contain connection times, platform, local IP address, and an alias you add.
Browser connections are grouped, not saved as separate identifiable phones.

**Clear client history** removes saved entries, but does not stop saving during
an active session. To stop saving, stop the server, then leave the option off on
the next start. History is separate from the live Connected indicator.
Do not publish settings backups, history files, active QR codes, or unredacted logs.

## Troubleshooting

| Problem | What to check |
| --- | --- |
| Setup fails | Check internet access and use **Retry MicYou setup** if offered. Never substitute an unofficial download or bypass verification. |
| Layout mismatch during Bazzite/Btrfs setup on v0.1.0 | Version 0.1.1 corrects directory-handle validation. Follow the [update steps](#update-or-roll-back) when the patch is available; do not bypass verification or manually repair the cache. |
| An incompatible system/library error | Check [system requirements](compatibility.md#technical-requirements). Do not replace system libraries or modify a read-only OS to work around it. |
| No Web QR or IPv4 address | Use an active wired or wireless connection. IPv6-only, container, VPN and other virtual interfaces are not selected for the QR. |
| Phone cannot connect | Match the connection mode and local network. Try app discovery. Do not open internet-facing ports to work around this. |
| Connected, but no sound | Check phone microphone permission, receiving-app input, and that app’s input test. Connected only confirms a client. |
| Default microphone stays changed after a crash | Stop the server, then restore the original input in the system/app sound settings. |
| Server error after guardian failure | Wait for cleanup, then try Start. If cleanup is reported incomplete, reload Decky before retrying. |

A hard crash during startup may leave a virtual audio sink until the next setup.
Simultaneous backend and guardian failure is a separate recovery limit. See
[development notes](development.md#process-lifetime-and-limits) for the exact scope.
Do not run a standalone MicYou server concurrently with the plugin: their internal
audio-device names can collide.

## Updates and removal

### Update or roll back

1. Stop the server and keep a private backup of any Decky plugin settings you need.
2. Uninstall the current plugin in Decky before installing the replacement ZIP.
3. Install the new ZIP, then open the plugin online and allow setup to finish.
4. Check that Decky lists one **Decky Mobile Mic** entry, and verify any retained history.

Decky can retain settings separately from the plugin files. Uninstall can remove
the downloaded runtime, so do not assume offline rollback will work.
An uninstall/reinstall check retained the history file on Decky 3.3.1; this is not
a guarantee for all versions. Test the exact replacement ZIP before relying on it.

### Uninstall

Stop the server, clear history if unwanted, then uninstall in Decky. Remove browser
microphone permissions you no longer want. Uninstall does not undo sound or firewall
settings you changed yourself. For problems, [report a bug](https://github.com/Cobesz/decky-mobile-mic/issues)
with versions and mode, but no private network details or recordings.
