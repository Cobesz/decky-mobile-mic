# Compatibility and test evidence

## Technical requirements

The pinned runtime needs all of the following. Setup fails closed rather than
installing system packages or replacing libraries.

- Linux x86-64, with `/lib64/ld-linux-x86-64.so.2` and glibc **2.43 or newer**.
- Decky Loader with ZIP installation, backend Python 3.11+, and `/usr/bin/python3`.
- A working PipeWire session for the Decky user, ALSA PipeWire PCM/control modules,
  and the `pw-cli` and `pw-loopback` tools.
- `libasound.so.2`, `libgcc_s.so.1`, `libm.so.6`, and `libc.so.6`.
- An executable, privately writable Decky runtime directory and internet access
  for the official MicYou download on first setup.

The official MicYou v2.2.3 AppImage’s extracted CLI references
`atan2f@GLIBC_2.43` and `log10f@GLIBC_2.43`. Its requirements do not disappear
because it is distributed inside an AppImage. Preflight inspects loader diagnostics,
checks ALSA modules and tools, and queries the user session without starting audio.
A successful preflight is not a successful phone or audio test.

## Expected platforms, not acceptance claims

| Platform | Technical expectation | Qualification |
| --- | --- | --- |
| SteamOS 3.9+ on x86-64 | Candidate | Valve’s `core-3.9` package index contains glibc 2.43. Actual installed libraries and audio session still matter. |
| SteamOS 3.8 and older | Below the pinned CLI’s library floor | Do not replace system libraries to work around setup. |
| Fedora 44+ on x86-64 | Meets the glibc floor | Fedora 44 has glibc 2.43; Fedora 45 has 2.44. The first qualifying Fedora version is 44, not 45. |
| Bazzite based on those Fedora versions | Candidate; maintainer tested a Bazzite desktop | The base package version alone does not establish compatibility of every build or audio session. |
| Other Linux distributions | Unverified | Must meet every requirement above; no blanket support claim. |

## Evidence available before 0.1.0

| Check | Result and scope |
| --- | --- |
| Steam Machine | Maintainer reports manual acceptance of the reference functionality and UX. Exact OS, Decky, phone/browser and glibc versions for that acceptance were not supplied. This is not a test of the future 0.1.0 ZIP. |
| Bazzite desktop | Maintainer reports successful manual testing of the reference functionality. Exact software versions of that successful acceptance were not supplied. This is not a test of the future 0.1.0 ZIP. |
| Non-root Linux containers | Automated tests cover checksums, extraction, preflight, process ownership, status and synthetic clients. Isolated PipeWire checks have no physical sound device. These are not hardware acceptance. |
| ZIP packaging | Tests cover layout, sources, notices and provenance. Building a ZIP does not prove installation, connection or audible input. |

## Patch evidence and v0.1.0 status

The maintainer reports a successful v0.1.0 test on a **Steam Machine**, not a
Steam Deck. This does not establish acceptance of the new 0.1.1 ZIP.

A separate Bazzite 45/Btrfs diagnostic (Python 3.15.2, kernel
7.3.5-ogc3.1.fc45.x86_64, glibc 2.44, Decky 3.3.1) reproduced a v0.1.0
provisioning layout failure: a directory descriptor opened before population
returned an empty first listing despite the copied files being present. This
does not establish a general kernel bug or corrupt upstream download.

An isolated correction using a fresh no-follow directory handle with matching
inode identity passed full installation and installed-generation re-verification.
Unexpected files and same-size hash corruption were still rejected. The
diagnostic did not activate a replacement Decky plugin, start the native server,
connect a phone or test audible audio. It is setup evidence, not hardware
acceptance of the 0.1.1 ZIP. The v0.1.0 release remains unchanged and retrievable.

## Acceptance of the exact 0.1.1 ZIP

After the CI-built ZIP exists, record OS, architecture, glibc, Decky Loader, plugin
version, phone/client version and browser version. On each agreed target, check:

- Install/upgrade, one Decky entry, saved-history behavior, and automatic Ready.
- Wi-Fi and Web, QR/manual URL, waiting/Connected/disconnect/reconnect.
- Audible input separately in Steam and Discord, not just a Connected indicator.
- Stop, normal audio cleanup and restoration of the previous default input.
- Decky reload and reboot; no stale green status or orphan listener.
- Controlled guardian failure, cleanup, status and successful restart.
- Uninstall, retained settings and browser permissions.

These gates stay open until actually performed or explicitly rescoped by the
maintainer. The exact-ZIP [smoke checklist](releasing.md#exact-zip-smoke-check)
does not substitute for the extended hardware checks.

## Primary references

- [Valve SteamOS package mirror](https://steamdeck-packages.steamos.cloud/archlinux-mirror)
- [Fedora glibc catalog](https://packages.fedoraproject.org/pkgs/glibc/glibc/)
- [Fedora 44 glibc packages](https://packages.fedoraproject.org/pkgs/glibc/glibc/fedora-44-updates.html)
- [Pinned MicYou source](https://github.com/MicYou-Dev/MicYou/tree/4bd5d9f31baf4eba2c66fcfc8036304069dcf1de)
- [Runtime lock](../upstream/artifact-lock.json) and [preflight implementation](../plugin/dependency.py)
