# Changelog

## v0.1.7 — Phone Browser QR Code

- Keep the Phone browser QR available when the server has a verified local IPv4
  address but route information is unavailable or malformed.
- Open Phone browser in English from both the QR code and the displayed link.

## v0.1.6 — Phone Browser Language

- Update the verified MicYou runtime to v2.3.0.
- Open Phone browser in the first supported browser language on a new visit,
  with English as the fallback. Manual language choices are remembered.
- Support `?lang=en` and `?lang=zh` as per-link overrides without changing
  the saved preference.

## v0.1.5 — Fail-Closed Audio Routing

- Route MicYou playback only to its private PipeWire virtual microphone.
- Keep audio silent and stop the server if the private route cannot be verified,
  instead of falling back to speakers.
- Preserve the host's saved audio configuration and settings.

## v0.1.4 — DeckyHub Recognition

- Include the repository identity in the installed package so DeckyHub can recognize
  the plugin and check for updates.
- Keep audio, setup, settings, and both connection methods unchanged.

## v0.1.3 — Simpler Server Controls

- Use **Start server** for both MicYou app and Phone browser.
- Remove the Diagnostics button and panel; keep the main connection-status indicator.

## v0.1.2 — Bazzite Setup Fix & UI Improvements

- Fixed automatic setup on affected Bazzite/Btrfs systems.
- Simplified connection labels to **MicYou app** and **Phone browser**.
- Refreshed installation, connection, and developer documentation with clearer
  privacy guidance and a simpler product presentation.

## v0.1.1 — Bazzite/Btrfs setup fix

- Fix runtime provisioning validation on affected Bazzite/Btrfs systems by listing
  through a fresh no-follow directory handle with matching inode identity.
- Preserve the strict layout allowlist and file hash verification.

## v0.1.0 — Initial public release

- Turn a phone into a microphone controlled from Decky Loader in Game Mode.
- Connect with the official MicYou app over Wi-Fi or use Phone browser / Web mode.
- Display a Web QR code and local address automatically, with live connection status.
- Download and verify the official MicYou runtime automatically on first use.
- Start and stop the microphone server, with supervised cleanup and crash recovery.
- Offer optional local connection history, disabled by default for each session.
- Include buildable sources, dependency notices, checksums and CI provenance.
