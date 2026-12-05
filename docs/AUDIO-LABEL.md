# Virtual microphone display name

Decky starts the official, unchanged MicYou v2.2.3 CLI. Its PipeWire helper creates `MicYouVirtualSink` as a lingering adapter and uses `pw-loopback` to expose `MicYouVirtualMic` as an `Audio/Source`. The ALSA playback config and optional speaker-monitor loopback target the sink by name. MicYou also uses these technical names for existence checks, selection of the default source and cleanup. The wrapper deliberately retains both names and leaves MicYou's default-source handling alone.[1][2][3]

The Linux guardian gives only its child tree a private `pw-loopback` forwarder. It matches the pinned virtual-mic invocation exactly and sets three display properties on the source to **Decky Mobile Mic**: `node.description`, `node.nick` and `media.name`. It leaves `node.name`, the capture arguments and the sink untouched. The forwarder `exec`s the original `pw-loopback` resolved on the inherited host `PATH`, preserving its PID, and passes nonmatching arguments through, including the optional speaker-monitor loopback.[4][5]

Native `stream.rules` can change properties, but a general client rule could affect other processes; using a private `PIPEWIRE_CONFIG_DIR` would replace normal config lookup. `PIPEWIRE_PROPS` applies to the capture stream too. The Decky forwarder avoids both: no config override, metadata writes to live nodes, extra audio node, or new cleanup sweep. Its private directory is removed by the guardian after the group exits. If the shim cannot be prepared or the helper argv no longer matches, labeling falls back to upstream behavior. The guardian skips the shim on a `noexec` mount; Decky's normal dependency path independently rejects a `noexec` runtime before starting the CLI. Missing required host tools on the inherited `PATH` likewise fail dependency preflight; the shim does not supply a bundled replacement. Review this contract for every native pin update.[6][7][8]

This changes properties only when our process creates the source; it does not reuse or relabel an existing source. The upstream CLI itself runs name-based cleanup at startup, so the two technical names are not safe to share with a concurrent standalone MicYou instance. This patch does not change that upstream behavior.[1]

The direct-install ZIP already includes `plugin/server_guardian.py`. No new package entry, executable ZIP member, Decky entrypoint change, or native artifact is needed.

## Isolated verification

Run `DECKY_ISOLATED_PIPEWIRE_TEST=1 dbus-run-session -- python3 -B -m unittest -v tests.test_audio_label` in a disposable non-root Linux container with `python3`, PipeWire and its tools, WirePlumber, `pipewire-pulse`, `pactl`, and `dbus-run-session`. Use `--network none`, no host audio devices/sockets, and executable private test scratch. On amd64, also set `DECKY_PINNED_MICYOU_APPIMAGE=/input.AppImage` to a read-only mount of the official locked AppImage and allow at least 320 MiB of private scratch. The exact-CLI test substitutes only the offline copy for the HTTP transfer: the production dependency manager verifies the AppImage and allowlisted payload, extracts it, and runs native preflight.

The exact CLI in both Wi-Fi and Web modes passed checks for display properties, matching PipeWire/Pulse node ID, helper ownership, one source, a link from the internal sink, the selected default, and normal cleanup (helper, source, sink and shim gone; previous unrelated default restored). The synthetic CLI additionally covers backend SIGKILL with both responsive and unresponsive children. A forced stop can leave MicYou's upstream lingering sink; the wrapper does not add a by-name sweep. These tests do not cover a SIGKILL of the guardian itself or real capture/playback.

### Which label does a consumer see?

Observed with the exact AppImage CLI in both modes on PipeWire 1.6.8 and WirePlumber 0.5.17:

| Field | Upstream CLI | Previous description-only shim | Current shim |
| --- | --- | --- | --- |
| PipeWire `node.name`; Pulse source `Name` | `MicYouVirtualMic` | `MicYouVirtualMic` | `MicYouVirtualMic` |
| PipeWire `node.description`; Pulse `Description` and `device.description` | `MicYouVirtualMic` | `Decky Mobile Mic` | `Decky Mobile Mic` |
| PipeWire/Pulse `node.nick` | absent | absent | `Decky Mobile Mic` |
| PipeWire/Pulse `media.name` | `MicYouVirtualMic output` | `Decky Mobile Mic output` | `Decky Mobile Mic` |

`wpctl inspect` and `pw-dump` showed the native properties. Plain `wpctl status` and `wpctl status -n` showed the technical name even with all three labels set; `wpctl status -k` and `pactl list sources`'s `Description` showed the branded name. Native `device.description` is absent on this loopback source, which has no backing PipeWire `device.id`. The Pulse server already exposes `device.description` from the node description. Explicitly adding `device.description` to the native stream in a trial added a node property, not a Device object, and did not improve those observed labels, so the shim does not inject it. The host ALSA PCM hint API listed generic PipeWire/default entries, not the virtual source; these hints were unchanged in the trial. MicYou's bundled ALSA configuration is for playing to the internal sink, not naming the capture device for Steam.[3]

**Steam Settings → Audio → Voice → Input Device remains unverified on hardware.** This is a compatibility change for clients that read nickname or media name, not a change to the routing key. If Steam reads the Pulse source `Name` or PipeWire `node.name`, the picker will still say `MicYouVirtualMic`. A follow-up device check can compare `wpctl inspect <source-id>` and the `Name`/`Description` from `pactl list sources` with Steam's picker, while the plugin is running. If those properties are correct and Steam still uses the technical name, changing it would conflict with upstream name-based selection and cleanup; do not address that with a duplicate source or global rename.[1]

## Sources

[1] https://github.com/MicYou-Dev/MicYou/blob/4bd5d9f31baf4eba2c66fcfc8036304069dcf1de/tauri-app/crates/micyou-core/src/platform/pipewire.rs
[2] https://github.com/MicYou-Dev/MicYou/blob/4bd5d9f31baf4eba2c66fcfc8036304069dcf1de/tauri-app/crates/micyou-audio/src/engine.rs
[3] https://github.com/MicYou-Dev/MicYou/blob/4bd5d9f31baf4eba2c66fcfc8036304069dcf1de/tauri-app/src-tauri/resources/alsa/micyou-pipewire.conf
[4] https://docs.pipewire.org/page_man_pw-loopback_1.html
[5] https://docs.pipewire.org/page_man_pipewire-props_7.html
[6] https://docs.pipewire.org/page_man_pipewire-client_conf_5.html
[7] https://github.com/PipeWire/pipewire/blob/1.6.8/src/pipewire/conf.c
[8] https://github.com/PipeWire/pipewire/blob/1.6.8/src/pipewire/stream.c
