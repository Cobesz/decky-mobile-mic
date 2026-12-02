# User guide

Decky Mobile Mic controls MicYou's existing Linux microphone server in Game Mode. It is an experimental independent plugin, not a Decky Store listing. The alpha is a direct-install plugin ZIP; MicYou is set up separately by the plugin.

## Install an approved build

1. Get the approved alpha plugin ZIP and verify its SHA-256 against the published checksum. Do not select GitHub's generated source ZIP.
2. With Decky Loader installed, enable Developer Mode and select **Install Plugin from ZIP File**, then choose the alpha ZIP without extracting it.
3. Open **Decky Mobile Mic** while online. The plugin obtains the official MicYou Linux AppImage `v2.2.3` directly from upstream and checks the download before preparing MicYou locally. Wait until setup is ready before starting the server; no terminal is needed.

Use a Linux x86-64 system. If the pinned CLI's `GLIBC_2.43` requirement is not met, a successful plugin installation does not make MicYou runnable. Exact SteamOS and Bazzite compatibility is not yet verified. The ZIP root stays `micyou-decky`; do not rename the plugin folder or delete its settings when upgrading. See the [alpha guide](docs/ALPHA.md) for release and compatibility details.

## Use your phone as a microphone

1. Put the phone and host on the same trusted local network. Do not expose or forward the service to the internet.
2. Open **Decky Mobile Mic**, select a connection mode, and start the server only when needed.
3. For **MicYou app / Wi-Fi**, enter the shown host and port in the existing MicYou app. For **Phone browser / Web**, open the shown HTTPS URL or scan its QR code. Check that the address belongs to your host and follow your browser's certificate and microphone-permission rules. Do not disable browser protection or trust an unexpected certificate.
4. Select the MicYou virtual microphone in the receiving application if available. Use that application's input test: a running process or connected client does not prove that the app receives audio.
5. Stop the server once finished. If applicable, close the browser tab and revoke the site's saved microphone permission.

MicYou can listen on all network interfaces and advertise via mDNS. The native transport is unencrypted and neither mode verifies the user's phone. Web HTTPS does not authenticate clients, and the QR code is not a secret. Do not use this on shared, guest or public networks, or on a multihomed host unless the other interfaces are isolated by a firewall you control. The start warning is not a network security control. The wrapper does not record audio. New client history is saved only if opted in for that session. Native history can contain the peer IP address, platform label, alias and visit timestamps; Web history is aggregate. Clear it in Decky when no longer needed. Do not attach the history file, private addresses or audio recordings to public issues.

## Troubleshooting and rollback

- If initial setup cannot finish, check that the host is online and the pinned upstream release is available, then reopen the plugin and follow its status. An unavailable or changed upstream download cannot be used. Do not substitute an unofficial copy or bypass verification.
- If MicYou fails to start and the status reports a library incompatibility, the target may not satisfy the pinned CLI's requirements. Do not replace system libraries or disable SteamOS safeguards to work around it.
- If the phone cannot connect, check the selected mode and that both devices are on the same network. Client isolation can prevent access. Do not open internet-facing ports to work around it.
- If the client connects but you hear nothing, check microphone permission on the phone and input selection on the host. Disconnect and stop the server if you cannot determine where audio is routed.
- For an upgrade or rollback with a local ZIP, stop the server, keep a private backup of the `micyou-decky` settings, and uninstall the current plugin in Decky before installing the replacement. Do not install the new ZIP over the old plugin. After installation, confirm there is exactly one **Decky Mobile Mic** entry and check that any saved history is still available. Keep the backup private. If the replacement uses automatic setup, open it while online: uninstalling can clear the dependency cache, so offline rollback is not guaranteed.
- To remove the plugin, stop the server, clear client history if you no longer want to retain it, then use Decky's uninstall control. The dependency is prepared in Decky-managed plugin runtime storage; cleanup of retained plugin data depends on the loader. Revoke any saved browser microphone permission and delete the downloaded plugin ZIP if no longer needed. Uninstall does not undo changes you made to firewall or audio settings.

See the [README](README.md) for what has and has not been tested.
