# Changelog

## v0.1.10 — Restore glibc 2.43 requirement

- Restore the host setup check and diagnostics to glibc 2.43.
- Revert the unrelated glibc 2.35 floor change from v0.1.9.
- Keep loader diagnostics, runtime library, PipeWire, ALSA and private
  audio-route verification unchanged.

## v0.1.9 — Restore glibc 2.35 support

- Lower the host setup check from glibc 2.43 to 2.35, matching the pinned
  MicYou v2.3.0 runtime and its Ubuntu 22.04 baseline.
- Keep loader diagnostics, runtime library, PipeWire, ALSA and private
  audio-route verification unchanged.
- Refresh frontend build typings to `@decky/ui` 5.0.4.

## v0.1.8 — Dependency Updates and Security Hardening

- Update the bundled frontend and build dependencies, including `@decky/api`
  1.2.0, `react-icons` 5.7, `tslib` 2.9, TypeScript 7.1, Rollup 5.2 and React
  19.3 type definitions.
- Update the packaged browser test stack to Playwright 1.66 and React 19, with
  fixture support for API v3 and the React 19 browser module format.
- Avoid exponential regex backtracking in native loader diagnostics while
  keeping missing-library detection unchanged.
- Refresh CI action pins and group React browser test updates together in
  Dependabot; keep release scope guards and existing audio and connection
  behavior unchanged.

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
