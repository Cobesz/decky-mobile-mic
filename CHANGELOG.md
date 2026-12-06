# Changelog

## v0.1.1 — Bazzite/Btrfs setup fix

- Fix runtime provisioning validation on affected Bazzite/Btrfs systems by listing
  through a fresh no-follow directory handle with matching inode identity.
- Preserve the strict layout allowlist and file hash verification. Isolated Bazzite
  setup and re-verification passed; unexpected files and corrupted content were rejected.
- This diagnostic did not test audible audio; the new ZIP still requires
  [hardware acceptance](docs/compatibility.md#acceptance-of-the-exact-011-zip).

The existing v0.1.0 tag, ZIP, checksums and provenance remain unchanged and retrievable.

## v0.1.0 — Initial public release

- Turn a phone into a microphone controlled from Decky Loader in Game Mode.
- Connect with the official MicYou app over Wi-Fi or use Phone browser / Web mode.
- Display a Web QR code and local address automatically, with live connection status.
- Download and verify the official MicYou runtime automatically on first use.
- Start and stop the microphone server, with supervised cleanup and crash recovery.
- Offer optional local connection history, disabled by default for each session.
- Include buildable sources, dependency notices, checksums and CI provenance.

This release prepares the previously accepted functionality for a regular public
version. The exact 0.1.0 ZIP still needs release acceptance; see
[compatibility and evidence](docs/compatibility.md). Connections are not authenticated;
use only trusted local networks. App/Wi-Fi traffic is unencrypted.
