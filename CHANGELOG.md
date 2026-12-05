# Changelog

## v0.1.0-alpha.7

- Add a compact trusted-local-network warning below Start. It does not block or add a confirmation step. Documentation now states explicitly that neither mode authenticates phones and that Wi-Fi audio is unencrypted.
- Recover from an unexpected guardian exit. The CLI receives `SIGINT` through a parent-death signal, the backend owns the CLI output pipe so cleanup output survives, and the backend reaps only the recorded CLI session with start-time and `pidfd` checks. Status becomes an error and Start works again.
- Add the corrected compatibility matrix. The glibc 2.43 floor maps to SteamOS 3.9+ and Fedora/Bazzite 44+, not Fedora 45. Expected compatibility is separated from the Linux container tests and from hardware that has not been tested.
- Make the release ZIP tag-bound in CI. A `v*` tag must match `package.json` and the checked-out commit; CI builds the ZIP, records the tag in `SOURCE.json`, and uploads the ZIP with `SHA256SUMS` and `CI-PROVENANCE.json`.
- Add guardian lifecycle, compatibility, hardware acceptance and backlog documentation, and include the relevant documents in the ZIP.

## v0.1.0-alpha.6

- Set the virtual microphone’s description, nickname and media label to **Decky Mobile Mic**. Apps that display only the technical identifier will still show `MicYouVirtualMic`; routing is unchanged.

## v0.1.0-alpha.5

- Start either connection mode directly after choosing it. The network safety guidance remains in the docs; server binding and client access are unchanged.

## v0.1.0-alpha.4

- Start Web mode to get a QR code and manual HTTPS address automatically, without picking from a list of network addresses.
- Show a prominent connection status in both modes. **Connected** confirms a phone connection, not that the receiving app can hear it.

## v0.1.0-alpha.3

- Restore the Web QR code when a verified address is available. If more than one address is verified, choose the one on the phone’s network. The HTTPS address stays available for manual entry.
- Show **Decky Mobile Mic** as the virtual microphone’s display name where supported. The internal `MicYouVirtualMic` name and MicYou’s audio routing are unchanged.

## v0.1.0-alpha.2

- Private test build with automatic MicYou setup, Wi-Fi and browser modes, per-session history opt-in, and server cleanup on Decky backend exit.