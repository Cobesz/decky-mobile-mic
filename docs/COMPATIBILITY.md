# Compatibility and tested platforms

This page separates the hard technical floor, expected compatibility and evidence. It does not claim hardware validation that has not happened.

## Technical minimum

- Linux x86-64 with the dynamic loader at `/lib64/ld-linux-x86-64.so.2`.
- glibc **2.43 or newer**. The pinned MicYou v2.2.3 CLI references `atan2f@GLIBC_2.43` and `log10f@GLIBC_2.43`; an older loader fails even though `--list` may exit successfully.
- Decky Loader with the plugin developer ZIP installation flow.
- A working user PipeWire session plus the ALSA PipeWire PCM/control modules and the `pw-cli` and `pw-loopback` tools. MicYou’s virtual source and sink are PipeWire objects; ALSA output is routed through its supplied `micyou-pipewire.conf`.
- `/usr/bin/python3` for the guardian process and Decky’s Python 3.11 or newer for the backend.
- The Linux system libraries the CLI imports: `libasound.so.2`, `libgcc_s.so.1`, `libm.so.6` and `libc.so.6`. The plugin checks the loader and the audio tools before it publishes **Ready**.

## Expected compatibility

These are derived from the glibc floor and the platforms’ package versions. They are not hands-on results for this artifact.

| Platform | Expected support | Reason |
| --- | --- | --- |
| SteamOS 3.9 and newer | Yes | Valve’s x86-64 package index has glibc 2.43 in `core-3.9`; newer channels are newer. |
| SteamOS 3.8 and older | No | glibc 2.41 or older. Setup stops with a non-retryable compatibility error. |
| Bazzite / Fedora 44 and newer | Yes | Fedora 44 ships glibc 2.43; Fedora 45 ships 2.44. |
| Bazzite / Fedora 43 and older | No | glibc 2.42 or older. |
| Another distribution | Only if it meets the technical minimum | The plugin does not detect a distro name. |

The audit’s F-05 summary mentioned Fedora 45 as if it were the first supported release. That is inconsistent with Fedora’s package catalog: **Fedora 44 already ships glibc 2.43**. The corrected floor is Fedora/Bazzite 44 or newer. This document records the correction; it does not change the runtime check, which tests the actual loader rather than a distro name.

## Automated evidence

- The exact official v2.2.3 AppImage, its extracted CLI and its five allowlisted output files were hash-checked against `upstream/artifact-lock.json`.
- The CLI ran in non-root, network-disabled Linux x86-64 containers. A glibc 2.39 container reported the missing `GLIBC_2.43` symbol; glibc 2.44 containers loaded it. A container run proves ELF loading and the synthetic protocol, not SteamOS or Bazzite audio.
- Isolated PipeWire/PulseAudio sessions verified source creation, the visible label, routing, stop, backend failure, guardian failure and cleanup. They had no `/dev/snd` and no physical audio device.
- The package tests verify the ZIP layout, per-file hashes and provenance. A manual local tag build exercised the same packager path; no automated test installs the ZIP into Decky. No physical Steam Machine or Bazzite desktop has run alpha.7 at the time of writing.

## Hardware evidence to record

On each test machine, record:

```sh
cat /etc/os-release
uname -m
ldd --version | head -1
```

Also record the Decky Loader version and the plugin version shown in Decky. Put the results in the acceptance table in [HARDWARE-ACCEPTANCE.md](HARDWARE-ACCEPTANCE.md).

## Sources

1. Valve SteamOS x86-64 package mirror: <https://steamdeck-packages.steamos.cloud/archlinux-mirror>
2. Fedora glibc package catalog: <https://packages.fedoraproject.org/pkgs/glibc/glibc>
3. Fedora 44 package listing: <https://packages.fedoraproject.org/pkgs/glibc/glibc/fedora-44-updates.html>
4. Pinned MicYou source and ELF inspection: [RUNTIME-PREFLIGHT.md](RUNTIME-PREFLIGHT.md)
