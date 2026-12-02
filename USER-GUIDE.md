# User guide

Decky Mobile Mic controls MicYou's existing Linux microphone server in Game Mode. It is an experimental independent plugin. There is no public plugin ZIP or official store listing. The alpha is distributed as a wrapper kit that you assemble locally.

## Install an approved build

Use a compatible Linux x86-64 system with Decky Loader. Check the wrapper kit's SHA-256 against its published checksum, then follow the [alpha assembly guide](docs/ALPHA.md). Enable Developer Mode and choose **Install Plugin from ZIP**, selecting the assembled ZIP, not the kit or GitHub source archive. The ZIP root stays `micyou-decky`; do not rename the plugin folder or delete its settings when upgrading.

## Use your phone as a microphone

1. Put the phone and host on the same trusted local network. Do not expose or forward the service to the internet.
2. Open **Decky Mobile Mic**, select a connection mode, and start the server only when needed.
3. For **MicYou app / Wi-Fi**, enter the shown host and port in the existing MicYou app. For **Phone browser / Web**, open the shown HTTPS URL or scan its QR code. Check that the address belongs to your host and follow your browser's certificate and microphone-permission rules. Do not disable browser protection or trust an unexpected certificate.
4. Select the MicYou virtual microphone in the receiving application if available. Use that application's input test: a running process or connected client does not prove that the app receives audio.
5. Stop the server once finished. If applicable, close the browser tab and revoke the site's saved microphone permission.

MicYou can listen on all network interfaces and advertise via mDNS. The native transport is unencrypted and neither mode verifies the user's phone. Web HTTPS does not authenticate clients, and the QR code is not a secret. Do not use this on shared, guest or public networks, or on a multihomed host unless the other interfaces are isolated by a firewall you control. The start warning is not a network security control. The wrapper does not record audio. New client history is saved only if opted in for that session. Native history can contain the peer IP address, platform label, alias and visit timestamps; Web history is aggregate. Clear it in Decky when no longer needed. Do not attach the history file, private addresses or audio recordings to public issues.

## Troubleshooting and rollback

- If the phone cannot connect, check the selected mode and that both devices are on the same network. Client isolation can prevent access. Do not open internet-facing ports to work around it.
- If the client connects but you hear nothing, check microphone permission on the phone and input selection on the host. Disconnect and stop the server if you cannot determine where audio is routed.
- If a new build fails, stop its server and reinstall a trusted previous build through Decky. Recheck that there is only one entry and preserve a private backup of the settings before any uninstall; uninstall behavior can vary by loader version. Do not share that backup.
- To remove the plugin, stop the server, clear client history if you no longer want to retain it, then use Decky's uninstall control. Revoke any saved browser microphone permission and delete the kit or local ZIP if no longer needed. Do not assume uninstall reverses changes you made to firewall or audio settings.

See the [README](README.md) for what has and has not been tested.
