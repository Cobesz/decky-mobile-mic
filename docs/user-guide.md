# User guide

Use your phone for voice chat on a Steam Machine couch setup without a separate
microphone or gaming headset. Decky Mobile Mic controls MicYou from Decky Loader in
Game Mode; these instructions also apply to compatible Bazzite and Steam Deck
setups. For a short walkthrough, see the [README](../README.md#install).

## First setup

Download the plugin ZIP under **Assets** from the
[latest official release](https://github.com/Cobesz/decky-mobile-mic/releases/latest),
not **Source code (zip)**. Keep it unextracted. In Decky settings, enable
**General → Developer mode**, then open **Developer** and select **Browse** beside
**Install Plugin from ZIP File**. This is a ZIP installation, not a Decky Store listing.

Open the plugin while online. Automatic setup downloads about 132 MB from the
official MicYou release and verifies the download and required files. No separate
MicYou installation is needed on your gaming system. Wait for **Ready** before
using the Start action. Ready means preparation and system checks passed, not that
audio has been tested. Check the [system requirements](compatibility.md) if setup fails.

## Connect your phone

1. Put your phone and gaming system on the same trusted local network.
2. Choose a connection method and use the Start action:
   - **MicYou app**: open MicYou on your phone and discover the server, or enter
     the host and port shown in Decky.
   - **Phone browser**: scan the QR code or open the displayed HTTPS address.
     Read the [certificate guidance](#phone-browser-and-permissions) first.
3. Grant microphone permission only to the client you meant to use.
4. Select **Decky Mobile Mic** or **MicYouVirtualMic** as the input in your game,
   Steam voice settings, Discord, or another receiving app. Test the input there.
5. Stop the server in Decky when finished.

These names refer to the connection methods; button wording may vary between
releases. The app connection uses MicYou’s native local-network transport; the
browser connection uses its web client.

Status is grey when disconnected, yellow while waiting, green when a client is
connected, and red on a connection error. **Connected does not confirm audible
input.**
MicYou can change the system’s default input while running. After stopping,
check your preferred input if it has not been restored.

### Phone browser and permissions

The QR code is an address shortcut, not a pairing secret. It appears after the
server starts and opens the phone page in English (`?lang=en`) without changing
your saved language preference. The displayed HTTPS address works the same way. The plugin selects an
eligible local IPv4 address automatically. With Ethernet and Wi-Fi on different
networks, that address may not be on the phone’s network. Put both devices on
the network matching the displayed address.

MicYou uses a self-signed HTTPS certificate. A browser warning can be expected,
but it cannot prove that the page belongs to your gaming system. Compare the entire address
with the one in Decky. Do not proceed if it differs, is unexpected, or you cannot
verify it. Never install a system-wide trust certificate or disable browser security
to make this work. If the browser cannot safely open the page and grant microphone
permission, use the MicYou app instead.

Close the tab and remove saved microphone permission when you no longer need it.
See [privacy and safety](#privacy-and-safety) for the network and storage implications.

## Privacy and safety

### Network access and permissions

- Use only a **trusted local network**, never public or guest Wi-Fi. Neither
  connection method authenticates clients: anyone who can reach the server could
  connect or send audio.
- **Native MicYou app audio is unencrypted.** Browser traffic uses HTTPS/WSS with
  a self-signed certificate. This encrypts that traffic but is not verified phone
  pairing and does not make the service safe on an untrusted network.
- Do not port-forward or expose the service to the internet. Showing one QR address
  does not restrict listening or discovery to that interface; MicYou can listen
  and advertise on other local interfaces.
- The plugin does not change your firewall or require you to weaken it. Stop the
  server when not in use and revoke browser microphone permissions when finished.

### Audio handling and local storage

The wrapper controls server lifetime and connection status. It does not implement
audio recording or store audio recordings. Audio capture and streaming are handled
by the MicYou phone/browser client and server, then by the receiving application.
MicYou clients or other applications may provide their own recording features;
review their settings and stored recordings separately. The wrapper does not
disable those features or remove files they create. Browser extensions and receiving
apps are outside its privacy controls.

Upstream echo cancellation can use computer speaker output as a reference.
Do not assume that microphone audio is the only audio MicYou can process.

The downloaded runtime is kept in Decky’s plugin runtime directory. MicYou can
also keep configuration in the Decky user’s configuration directory
(`$XDG_CONFIG_HOME/micyou` or `~/.config/micyou`), including cached browser
certificates and private keys. That configuration is separate from the plugin’s
optional history. Keep it private; do not attach it or settings backups to reports.
Clearing history does not remove upstream configuration, recordings, or permissions.

### Optional client history

**Save client history for this session** is off by default. When enabled, the
plugin stores up to 128 recent entries in `micyou-client-history.json` in Decky’s
local plugin settings directory. Entries can contain first/last connection times,
client type/platform, local IP address, and an alias you add. Browser connections
are grouped, not saved as separate identifiable phones. Live status is separate
from saved history and is available without enabling storage.

**Clear client history** removes saved entries, but does not stop saving during
an active session. To stop saving, stop the server, then leave the option off on
the next start. Do not publish history files, active QR codes, local addresses,
recordings, private keys, or unredacted logs.

For suspected vulnerabilities, use the [security policy](../SECURITY.md) to arrange
private reporting rather than posting details in an issue.

## Troubleshooting

| Problem | What to check |
| --- | --- |
| Setup fails | Check internet access and use **Retry MicYou setup** if offered. Use the latest official plugin ZIP for setup fixes. Never substitute an unofficial runtime, bypass verification, or manually repair the cache. |
| An incompatible system/library error | Check [system requirements](compatibility.md). Do not replace system libraries or modify a read-only OS to work around it. |
| No browser QR or IPv4 address | Use an active wired or wireless connection. IPv6-only, container, VPN, and other virtual interfaces are not selected for the QR. |
| Phone cannot connect | Match the connection method and local network. Try app discovery. Do not open internet-facing ports to work around this. |
| Connected, but no sound | Check phone microphone permission, receiving-app input, and that app’s input test. Connected only confirms a client. |
| Server stops with an audio-route error | The server could not verify its private PipeWire microphone route, so it stopped rather than playing microphone audio through the speakers. Check that the PipeWire user session is available, then retry. Do not select a general playback device as the microphone output. |
| Default microphone stays changed after a crash | Stop the server, then restore the original input in the system/app sound settings. |
| Server error after guardian failure | Wait for cleanup, then try the Start action. If cleanup is reported incomplete, reload Decky before retrying. |

A hard crash during startup may leave a virtual audio sink until the next setup.
Simultaneous backend and guardian failure can also prevent complete cleanup. See
[process lifetime and limits](development.md#process-lifetime-and-limits) for details.
Do not run a standalone MicYou server concurrently with the plugin: their internal
audio-device names can collide.

## Updates and removal

### Update or roll back

1. Stop the server and keep a private backup of any Decky plugin settings you need.
2. Download the replacement plugin ZIP from the official release’s **Assets**.
   For rollback, choose the intended earlier release rather than the latest link.
3. Uninstall the current plugin in Decky before installing the replacement ZIP.
4. Install the ZIP, then open the plugin online and wait for **Ready**.
5. Check that Decky lists one **Decky Mobile Mic** entry, verify any retained history,
   and test input in the receiving app.

Decky can retain settings separately from plugin files, but retention is not
guaranteed across versions. Uninstall can remove the downloaded runtime, so do not
assume offline rollback will work.

### Uninstall

Stop the server, clear history if unwanted, then uninstall in Decky. Remove browser
microphone permissions you no longer want. Uninstall does not undo sound or firewall
settings you changed yourself, or necessarily remove separately stored MicYou
configuration and recordings. For help, [report a bug](https://github.com/Cobesz/decky-mobile-mic/issues)
with versions and connection method, but no private network details or recordings.
