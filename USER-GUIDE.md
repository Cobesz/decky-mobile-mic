# User guide

Decky Mobile Mic lets you use your phone as a microphone in Game Mode through MicYou. This plugin is experimental.

## Install

1. Get `decky-mobile-mic-v0.1.0-alpha.3.zip` and check its SHA-256 against the checksum provided with the build. Do not use GitHub’s automatically generated source ZIP.
2. In Decky settings, enable Developer Mode. Go to **Developer → Install Plugin from ZIP File** and select the ZIP as-is.
3. While online, open **Decky Mobile Mic**. The plugin downloads and verifies the official MicYou `v2.2.3` AppImage (about 132 MB) and prepares what it needs. Wait for setup to show that MicYou is ready. The plugin does not ask you to use a terminal, install system packages, or download MicYou separately.

The host needs x86-64 Linux, glibc 2.43 or newer, and a working user PipeWire session with the ALSA PipeWire modules and tools. **Ready** means setup and these runtime checks passed; it does not prove that the server, phone, or audio works. This build has not yet been verified on SteamOS or Bazzite hardware.

## Use your phone as a microphone

Use only a trusted local network. MicYou can listen on multiple network interfaces, and anyone who can reach the server could send audio. Neither mode authenticates phones, and **MicYou app / Wi-Fi** audio is unencrypted. Don’t use a guest or public network, or forward the server’s port to the internet.

1. Connect the phone and host to the same trusted network. In the plugin, choose **MicYou app / Wi-Fi** or **Phone browser / Web**, confirm **I am on a trusted network**, and start the server.
2. **MicYou app / Wi-Fi:** Open MicYou on your phone and look for the server, or enter the host and port shown in Decky. **Phone browser / Web:** Open the HTTPS address shown in Decky or scan its QR code. If several addresses are listed, select the one on your phone’s network to show its QR code, or enter that address manually. The QR code opens the page; it isn’t a pairing secret. Web uses a self-signed certificate. Check that the address belongs to your host; if your browser blocks it or you can’t verify the address, don’t bypass the warning. Allow microphone access only for the page you meant to open.
3. In the receiving app, select **Decky Mobile Mic** and use the app’s input test. Some apps may show the technical name `MicYouVirtualMic` instead. A connected phone does not mean the app can hear you.
4. Choose **Stop server** when you’re done. If you used Web mode, close its tab and remove any saved microphone permission you no longer want.

### Client history

**Save client history for this session** is off by default. If enabled, Decky Mobile Mic keeps up to 128 most recently seen entries locally, including connection times. App entries can also show the phone’s IP address, platform and any alias you add. Web entries are grouped together rather than saved per phone. **Clear client history** removes existing entries but does not turn off saving for an active session. To stop saving, stop the server and leave saving off when you start it again. The plugin does not record audio.

## Troubleshooting and rollback

- **Setup didn’t finish:** Check that you’re online and use **Retry MicYou setup** if it appears. The plugin can’t use an unavailable or changed upstream download. Don’t substitute an unofficial copy or bypass verification.
- **The server won’t start:** If Decky reports an incompatible library, don’t replace system libraries to work around it. See the [alpha build details](docs/ALPHA.md) for requirements.
- **The phone won’t connect:** Check the selected mode and network. Decky hides the QR code when it cannot verify an address or needs you to pick between verified addresses. In Wi-Fi mode, try server discovery on the same trusted network. Don’t open internet-facing ports to work around this.
- **Connected, but no sound:** Check the phone’s microphone permission and the receiving app’s selected input. MicYou can change the default input; if an abrupt shutdown leaves it changed, restore it in the system’s sound settings.

### Upgrade or roll back with a ZIP

1. Stop the server and back up the Decky settings for `micyou-decky` somewhere private. They may contain saved client history.
2. Uninstall the current plugin in Decky. Don’t install a replacement ZIP over it.
3. Install the replacement ZIP and open the plugin while online. Uninstall can remove the MicYou cache, so don’t count on an offline rollback. Check that Decky lists one **Decky Mobile Mic** entry and confirm whether your settings and history are still present. Keep the backup until you’ve checked.

This ZIP upgrade and rollback process hasn’t been verified on the target hardware.

### Remove the plugin

Stop the server, clear client history if you don’t want to keep it, and uninstall in Decky. What happens to retained plugin data depends on Decky Loader. Remove any saved browser microphone permission you no longer want. Uninstalling won’t undo any audio or firewall settings you changed yourself.
