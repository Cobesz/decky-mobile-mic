# User guide

Decky Mobile Mic lets you use your phone as a microphone in Game Mode through MicYou. This plugin is experimental.

## Install

1. Get `decky-mobile-mic-v0.1.0-alpha.7.zip` and check its SHA-256 against the checksum provided with the build. Do not use GitHub’s automatically generated source ZIP.
2. In Decky settings, enable Developer Mode. Go to **Developer → Install Plugin from ZIP File** and select the ZIP as-is.
3. While online, open **Decky Mobile Mic**. The plugin downloads and verifies the official MicYou `v2.2.3` AppImage (about 132 MB) and prepares what it needs. Wait for setup to show that MicYou is ready. The plugin does not ask you to use a terminal, install system packages, or download MicYou separately.

The host needs x86-64 Linux, glibc 2.43 or newer, and a working user PipeWire session with the ALSA PipeWire modules and tools. **Ready** means setup and these runtime checks passed; it does not prove that the server, phone, or audio works. SteamOS 3.9 or newer and Bazzite/Fedora 44 or newer are expected to meet the floor; older releases do not. See [compatibility and tested platforms](docs/COMPATIBILITY.md) for the difference between expected and actually tested systems. This build has not yet been verified on SteamOS or Bazzite hardware.

## Use your phone as a microphone

1. With both devices on the same local network, choose **MicYou app / Wi-Fi** or **Phone browser / Web** in Decky, then choose **Start**.
2. **MicYou app / Wi-Fi:** Open MicYou on your phone and look for the server, or enter the host and port if Decky shows them. **Phone browser / Web:** Scan the QR code once it appears, or enter the HTTPS address below it. Decky picks a local IPv4 address automatically. The QR code opens the page; it isn’t a pairing secret. Web uses a self-signed certificate. Check that the address belongs to your host; if your browser blocks it or you can’t verify the address, don’t bypass the warning. Allow microphone access only for the page you meant to open.
3. When Decky shows **Connected**, select **Decky Mobile Mic** in the receiving app and use its input test. Some apps may show the technical name `MicYouVirtualMic` instead. **Connected** confirms the phone connection, not that the app can hear you.
4. Choose **Stop server** when you’re done. If you used Web mode, close its tab and remove any saved microphone permission you no longer want.

### Network safety

Use only a trusted local network. Decky chooses one address to show in the Web QR, but this does not limit where MicYou listens. MicYou can listen on multiple interfaces and advertise on the local network. Neither mode authenticates phones: anyone who can reach the service could send audio. **MicYou app / Wi-Fi** audio is unencrypted. Do not use guest or public networks, open firewall ports for internet access, or forward the server’s port. Start only when needed and stop when finished.

### Client history

**Save client history for this session** is off by default. If enabled, Decky Mobile Mic keeps up to 128 most recently seen entries locally, including connection times. App entries can also show the phone’s IP address, platform and any alias you add. Web entries are grouped together rather than saved per phone. **Clear client history** removes existing entries but does not turn off saving for an active session. To stop saving, stop the server and leave saving off when you start it again. The plugin does not record audio.

## Troubleshooting and rollback

- **Setup didn’t finish:** Check that you’re online and use **Retry MicYou setup** if it appears. The plugin can’t use an unavailable or changed upstream download. Don’t substitute an unofficial copy or bypass verification.
- **The server won’t start:** If Decky reports an incompatible library, don’t replace system libraries to work around it. See the [alpha build details](docs/ALPHA.md) for requirements.
- **The phone won’t connect:** Check the selected mode and make sure both devices are on the same trusted network. In Web mode, the QR needs an eligible IPv4 address on a wired or wireless connection; IPv6-only and virtual interfaces are not selected. If wired and wireless connections lead to different networks, put your phone on the same network as the host’s preferred connection. In Wi-Fi mode, try server discovery. Don’t open internet-facing ports to work around this.
- **Connected, but no sound:** Check the phone’s microphone permission and the receiving app’s selected input. MicYou can change the default input; if an abrupt shutdown leaves it changed, restore it in the system’s sound settings.

### Upgrade or roll back with a ZIP

1. Stop the server and back up the Decky settings for `micyou-decky` somewhere private. They may contain saved client history.
2. Uninstall the current plugin in Decky. Don’t install a replacement ZIP over it.
3. Install the replacement ZIP and open the plugin while online. Uninstall can remove the MicYou cache, so don’t count on an offline rollback. Check that Decky lists one **Decky Mobile Mic** entry and confirm whether your settings and history are still present. Keep the backup until you’ve checked.

This ZIP upgrade and rollback process hasn’t been verified on the target hardware.

### Remove the plugin

Stop the server, clear client history if you don’t want to keep it, and uninstall in Decky. What happens to retained plugin data depends on Decky Loader. Remove any saved browser microphone permission you no longer want. Uninstalling won’t undo any audio or firewall settings you changed yourself.
