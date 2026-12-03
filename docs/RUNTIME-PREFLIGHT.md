# RUN-01: native runtime preflight

## Scope and evidence

The dependency manager verifies the selected generation, then runs the pinned CLI's ELF interpreter in `--list` mode. It never enters MicYou code during preflight. It checks the listing and diagnostics, not only exit status. It then verifies that ALSA can load the PipeWire PCM and control modules and resolve their entry points without opening them, checks `pw-cli` and `pw-loopback` with `--version`, and requests only `pw-cli info 0` from the Decky user's PipeWire session. Each subprocess has a two-second timeout. MicYou's Linux virtual-mic path uses those tools and supplies a config declaring both ALSA endpoints as `type pipewire`; changing the distribution format does not remove that requirement.[3][4]

`ensure()` must pass before the lifecycle publishes Ready. `verified_root()` rehashes and repeats preflight on Start; it cannot repair or download. A host/session failure leaves the already verified on-disk generation intact, so Retry does not download the same bytes again. Unsupported OS/architecture and glibc/loader incompatibility are non-retryable; missing or incompatible host components, an unreachable user session, and unreadable/rejected installations get distinct diagnostics. `plugin/main.py` imports the same loader and user runtime environment helpers for the real child. No server command, audio device, node creation, default change, package install, or host reconfiguration is part of the preflight. A successful query proves the remote Core responds, not that the session will allow node creation, that actual routing is correct, or that audio works.

## Artifact and host matrix

The official Linux release workflow bundles DEB, RPM and AppImage from one Tauri build. The following observations are from ELF inspection of individual CLI files, not from assumptions about `ubuntu-latest` or the outer AppImage launcher. Downloaded packages matched the GitHub release API's SHA-256 digests (release provenance, not an independent signature).[1][2]

| Asset inspected | Maximum referenced GLIBC version | Result |
| --- | --- | --- |
| v2.2.3 AppImage, SHA-256 `1a692f88ae21bed01cf8ddb2ce482c81cff921c17c2ca6125323a762538cd3f9` | 2.43 | The CLI references `atan2f@GLIBC_2.43` and `log10f@GLIBC_2.43`. ELF `PT_INTERP` is `/lib64/ld-linux-x86-64.so.2`; RUNPATH is `$ORIGIN/../lib`. |
| v2.2.3 DEB and RPM | 2.43 | Same CLI SHA-256 (`0bbf5215e2cab1bd9c52d2e94f570375e9ad3c292194efc36192219a210bcc82`); not the AppImage CLI hash. |
| v2.2.2, v2.2.1, v2.2.0 DEBs | 2.43 | None of the sampled prior releases lowers the floor. Not a guarantee about uninspected tags or assets. |

All inspected CLIs directly need `libasound.so.2`, `libgcc_s.so.1`, `libm.so.6`, `libc.so.6` and the loader. A non-root, network-disabled x86-64 Docker comparison of the real AppImage CLI showed Ubuntu 24.04/glibc 2.39 reporting `GLIBC_2.43 not found` **while `--list` exited zero**. Ubuntu 26.10/glibc 2.44 listed the libraries cleanly. In one 2.44 image with ALSA but without the PipeWire modules, the module probe failed; in a second image with the modules and tools it passed, but the real session probe failed without a daemon. The success/timeout/session-loss handling is covered by synthetic tests. No real MicYou server, PipeWire daemon or audio device was started for this check.

Valve's x86-64 package indices showed glibc 2.40 in `core-3.7`, 2.41 in `core-3.8` and `core-3.8.1x`, 2.43 in `core-3.9` and 2.44 in `core-3.10`.[5] Those are repository snapshots, not a declaration of what a device is running or which channel it should use. Bazzite's November 25, 2026 release identified itself as F45.[6] Fedora's catalog shows glibc 2.42/2.43/2.44 for Fedora 43/44/45 respectively, and lists both PipeWire ALSA modules for Fedora 44.[7][8] This identifies plausible builds, not the packages or the user session on a particular Deck/Bazzite machine.

## Handoff

- Keep the current native pin and fail closed. Same-tag DEB/RPM do not fix the ABI cutoff, and neither a renamed asset nor the full AppImage's extraction/launch behavior certifies the extracted CLI under Decky.[1][2]
- For a lower baseline, prefer an upstream CLI build with an explicit older glibc sysroot/build image and ELF version checks in release CI. Confirm the full transitive ELF set and validate the native ALSA/PipeWire route on both targets before changing the lock. The older base is a candidate, not an observed successful rebuild.
- An isolated userspace would need a matched loader, libc family and libraries, plus deliberate access to the Decky user's PipeWire socket, credentials and policy. A container proving ELF loading alone does not provide that. No host glibc copying/replacement, distro switch, package layering, alternative audio backend, or manual setup is part of this fix.[3][4]
- Next evidence: on a user-authorized SteamOS/Bazzite target, verify the Decky user's actual glibc, probe result and screen state without Start. Treat any later Wi‑Fi/Web/audio test as a separate user-approved step.

## Sources

[1] https://github.com/MicYou-Dev/MicYou/blob/4bd5d9f31baf4eba2c66fcfc8036304069dcf1de/.github/workflows/release.yml
[2] https://github.com/MicYou-Dev/MicYou/releases
[3] https://github.com/MicYou-Dev/MicYou/blob/4bd5d9f31baf4eba2c66fcfc8036304069dcf1de/tauri-app/crates/micyou-core/src/platform/pipewire.rs
[4] https://github.com/MicYou-Dev/MicYou/blob/4bd5d9f31baf4eba2c66fcfc8036304069dcf1de/tauri-app/src-tauri/resources/alsa/micyou-pipewire.conf
[5] https://steamdeck-packages.steamos.cloud/archlinux-mirror
[6] https://github.com/ublue-os/bazzite/releases/tag/45.20261125
[7] https://packages.fedoraproject.org/pkgs/glibc/glibc
[8] https://packages.fedoraproject.org/pkgs/pipewire/pipewire-alsa/fedora-44.html
