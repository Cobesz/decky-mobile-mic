# Hardware acceptance: alpha.7

Use this checklist on the exact `v0.1.0-alpha.7` ZIP from the private release draft. Record the machine and versions before testing. Do not use a development checkout as the installed artifact.

## Record the environment

Run on each machine and paste the output into the table below:

```sh
cat /etc/os-release
uname -m
ldd --version | head -1
```

Also record the Decky Loader version shown in Decky (or its About page) and the plugin version shown in the Decky Mobile Mic panel.

| Machine | OS / channel | Kernel / arch | glibc | Decky Loader | Plugin | Tester / date |
| --- | --- | --- | --- | --- | --- | --- |
| Steam Machine | | | | | v0.1.0-alpha.7 | |
| Bazzite desktop | | | | | v0.1.0-alpha.7 | |

## Install and upgrade

1. Stop any running microphone server. In Decky, uninstall alpha.6. Do not install over it.
2. Install `decky-mobile-mic-v0.1.0-alpha.7.zip` with **Developer → Install Plugin from ZIP File**. Keep the ZIP unextracted.
3. Confirm Decky lists one **Decky Mobile Mic** entry and no duplicate plugin entry.
4. If you had saved client history, confirm whether it survived. Decky may remove plugin settings on uninstall; record the result rather than assuming it.
5. Open the plugin while online and wait for setup to reach **Ready**. Record the phases you see. A first install downloads the official MicYou AppImage; an upgrade may reuse the verified cache.

Result: ☐ pass ☐ fail ☐ not run. Notes:

## Wi-Fi mode

1. Choose **MicYou app / Wi-Fi** and press **Start**.
2. Confirm the status starts yellow (**Waiting for connection**), not green.
3. Connect the MicYou app on the phone to the same LAN. Confirm the status turns green and says **Connected**.
4. In Steam **Settings → Audio → Voice → Input Device**, confirm `MicYouVirtualMic` is selectable (the alpha.6 baseline; alpha.7 does not rename the technical device). Use the input test and speak. Repeat in Discord.
5. Disconnect the phone. Confirm the status returns to grey **Disconnected**.
6. Reconnect. Confirm green returns.
7. Press **Stop server**. Confirm the listener closes and the status is grey.

Result: ☐ pass ☐ fail ☐ not run. Notes:

## Phone browser / Web mode

1. Choose **Phone browser / Web** and press **Start**.
2. Confirm the QR code appears without choosing an address. Confirm the HTTPS URL below it is the host’s LAN IPv4 address.
3. Scan the QR with the phone and open the page. Confirm the connection status turns green **Connected**.
4. Allow microphone access and speak. Confirm audio in Steam’s input test and in Discord.
5. Enter the HTTPS URL manually in a new phone browser tab. Confirm it opens the same page.
6. Disconnect the phone or close the tab. Confirm the status returns to grey.
7. Reconnect. Confirm green returns.
8. Stop the server. Confirm the QR disappears and the status is grey.
9. If the Deck has both Ethernet and Wi-Fi on different networks, note which address Decky selected. The plugin cannot know which LAN the phone is on; use the same LAN as the selected address.

Result: ☐ pass ☐ fail ☐ not run. Notes:

## Stop, reload and reboot

1. With the server running and a phone connected, press **Stop server**. Confirm no client remains, the status is grey, and the virtual input disappears in Steam’s audio settings.
2. Start again, then reload Decky (or reload/disable and enable the plugin). Confirm the panel shows the actual state after reload, not a stale green state. If the server was running, confirm whether it restarted or stopped and record the behavior.
3. Restart the machine with the server stopped. Open the plugin. Confirm setup and status are accurate and Start works.
4. Start the server, reboot without stopping, then open the plugin. Confirm there is no orphan listener and that Start works. If a stale virtual input appears, record it.

Result: ☐ pass ☐ fail ☐ not run. Notes:

## Guardian failure and recovery

This deliberately simulates a guardian crash. Do it only while testing; it stops the microphone server.

1. Start the server and connect the phone.
2. In a terminal on the same machine, find the guardian and the CLI:
   ```sh
   pgrep -af 'server_guardian.py'
   pgrep -af 'micyou-cli|pw-loopback'
   ```
3. Kill only the guardian process with `kill -9 <guardian-pid>`.
4. Within a few seconds, confirm:
   ```sh
   pgrep -af 'micyou-cli|pw-loopback'
   ss -ltn
   ```
   There must be no plugin-owned `micyou-cli` or MicYou `pw-loopback`, and the previously used port must be closed. An unrelated `pw-loopback` source you created yourself must remain.
5. In Decky, confirm the status is red **Connection error** (or a clear error) and not green.
6. Press **Start** again. Confirm the server starts on the freed port and the phone can reconnect.
7. If MicYou’s graceful cleanup ran, confirm the previous input was restored. If not, restore it manually and record the result.

Result: ☐ pass ☐ fail ☐ not run. Notes:

## Cleanup, original input and uninstall

1. After a normal **Stop**, confirm `MicYouVirtualMic` is gone from PipeWire/Pulse and from Steam’s input list. Confirm the system’s previous default input is restored.
2. Confirm no `.audio-label-*` directory remains in the plugin runtime cache.
3. Uninstall **Decky Mobile Mic** in Decky. Confirm no plugin process or listener remains. Some settings or history may remain depending on Decky; record what is left.
4. Confirm no global PipeWire/WirePlumber configuration was added by the plugin.

Result: ☐ pass ☐ fail ☐ not run. Notes:

## Acceptance

| Item | Steam Machine | Bazzite |
| --- | --- | --- |
| Install / upgrade from alpha.6 | | |
| Automatic setup / Ready | | |
| Wi-Fi connection and audio | | |
| Web QR, manual URL and audio | | |
| Status transitions and reconnect | | |
| Stop / Decky reload / reboot | | |
| Guardian crash recovery | | |
| Cleanup and original input | | |
| Uninstall | | |

Overall: ☐ GO for publication ☐ NO-GO. Remaining blockers:
