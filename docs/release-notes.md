# v0.1.1 — Bazzite/Btrfs Setup Fix

This patch fixes runtime provisioning validation on affected Bazzite/Btrfs systems.
A directory handle opened before files were copied could return an empty first
listing, causing setup to reject the correct runtime layout. Validation now lists
through a fresh no-follow directory handle with matching inode identity, retaining
the strict file allowlist and SHA-256 checks. The official MicYou runtime is unchanged.

Isolated Bazzite installation and re-verification passed; unexpected files and
same-size hash corruption were rejected. This proves setup, not phone connection
or audible audio. The new ZIP still needs [hardware acceptance](compatibility.md#acceptance-of-the-exact-011-zip).
The maintainer’s successful v0.1.0 Steam Machine test is not a Steam Deck test or
acceptance of v0.1.1. The existing v0.1.0 release remains unchanged and retrievable.

## Install or update

When available, choose `decky-mobile-mic-v0.1.1.zip` under **Assets**, not
**Source code (zip)**. Use Decky’s ZIP installer; follow the
[user guide](user-guide.md#update-or-roll-back) for updates and rollback.
Open online and wait for Ready before starting. MicYou app / Wi-Fi, Phone browser /
Web, QR, Start/Stop and optional history behavior are unchanged.

## Safety and credits

Use only trusted local networks. Neither mode authenticates phones, and app/Wi-Fi
audio is unencrypted. Web uses a self-signed certificate; HTTPS is not pairing.
Connected does not prove audible audio. Existing [cleanup limits](development.md#process-lifetime-and-limits)
and [system requirements](compatibility.md#technical-requirements) still apply.

MicYou provides the official clients and audio engine; SteamDeckHomebrew provides
Decky Loader and its API/template. This independent wrapper is MIT-licensed;
third-party work retains its own [licenses](../THIRD_PARTY_NOTICES.md).
See the [AI transparency statement](../README.md#development-and-ai-transparency).
