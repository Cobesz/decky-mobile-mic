# Virtual microphone display name

Decky starts the official, unchanged MicYou v2.2.3 CLI. Its PipeWire helper creates `MicYouVirtualSink` as a lingering adapter and uses `pw-loopback` to expose `MicYouVirtualMic` as an `Audio/Source`. The ALSA playback config and optional speaker-monitor loopback target the sink by name. MicYou also uses these technical names for existence checks, selection of the default source and cleanup. The wrapper deliberately retains both names and leaves MicYou's default-source handling alone.[1][2][3]

The Linux guardian gives only its child tree a private `pw-loopback` forwarder. This forwarder matches the pinned virtual-mic invocation exactly, then changes **only** `node.description` to **Decky Mobile Mic** in the native `--playback-props` argument. PipeWire distinguishes the human-readable description from the node identifier used to link streams. The forwarder `exec`s the original `pw-loopback`, preserving its PID, and passes nonmatching arguments through, including the optional speaker-monitor loopback.[4][5]

Native `stream.rules` can change properties, but a general client rule could affect other processes; using a private `PIPEWIRE_CONFIG_DIR` would replace normal config lookup. `PIPEWIRE_PROPS` applies to the capture stream too. The Decky forwarder avoids both: no config override, metadata writes to live nodes, extra audio node, or new cleanup sweep. Its private directory is removed by the guardian after the group exits. If the forwarder cannot be prepared or the pinned invocation no longer matches, the CLI runs with the original label. Review this contract for every native pin update.[6][7][8]

The direct-install ZIP already includes `plugin/server_guardian.py`. No new package entry, executable ZIP member, Decky entrypoint change, or native artifact is needed.

## Isolated verification

Run `DECKY_ISOLATED_PIPEWIRE_TEST=1 dbus-run-session -- python3 -B -m unittest -v tests.test_audio_label` in a disposable non-root Linux container with `python3`, PipeWire and its tools, WirePlumber, `pipewire-pulse`, `pactl`, and `dbus-run-session`. Use no network or host bind mounts/devices and an executable private tmpfs for the checkout and test scratch. The test owns its PipeWire graph and uses a synthetic CLI with the pinned helper arguments.

The test checks the PipeWire and Pulse descriptions, matching node ID, owner PID, link from the internal sink, one branded source per run, and the unchanged unrelated source. It checks disappearance of the helper, temporary forwarder and branded source after normal stop, backend SIGKILL with a responsive CLI, and backend SIGKILL requiring forced CLI shutdown. This does not test the actual MicYou CLI, real audio/default-source restoration, SteamOS/Bazzite UI, or a SIGKILL of the guardian itself. On forced CLI termination, MicYou's upstream lingering sink may remain; the wrapper does not destroy nodes by name.

## Sources

[1] https://github.com/MicYou-Dev/MicYou/blob/4bd5d9f31baf4eba2c66fcfc8036304069dcf1de/tauri-app/crates/micyou-core/src/platform/pipewire.rs
[2] https://github.com/MicYou-Dev/MicYou/blob/4bd5d9f31baf4eba2c66fcfc8036304069dcf1de/tauri-app/crates/micyou-audio/src/engine.rs
[3] https://github.com/MicYou-Dev/MicYou/blob/4bd5d9f31baf4eba2c66fcfc8036304069dcf1de/tauri-app/src-tauri/resources/alsa/micyou-pipewire.conf
[4] https://docs.pipewire.org/page_man_pw-loopback_1.html
[5] https://docs.pipewire.org/page_man_pipewire-props_7.html
[6] https://docs.pipewire.org/page_man_pipewire-client_conf_5.html
[7] https://github.com/PipeWire/pipewire/blob/1.6.8/src/pipewire/conf.c
[8] https://github.com/PipeWire/pipewire/blob/1.6.8/src/pipewire/stream.c
