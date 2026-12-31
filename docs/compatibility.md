# System requirements

Decky Mobile Mic uses the official **MicYou v2.3.0** Linux runtime, pinned in
[the runtime lock](../upstream/artifact-lock.json). The host must provide:

- Linux **x86-64**, glibc **2.35 or newer**, and `/lib64/ld-linux-x86-64.so.2`.
- Decky Loader with ZIP installation, backend Python **3.11+**, and `/usr/bin/python3`.
- A working PipeWire session accessible to the unprivileged Decky user, with
  PulseAudio compatibility (`pipewire-pulse`) and `pactl` for saving/restoring
  the default input, ALSA PipeWire PCM/control modules, and the `pw-cli` and
  `pw-loopback` tools. MicYou can also use `wpctl` to select the default input.
- `libasound.so.2`, `libgcc_s.so.1`, `libm.so.6`, and `libc.so.6`.
- A privately writable, executable Decky runtime directory and procfs.
- Internet access for the official runtime download during first setup.
- A trusted local network shared with the phone; the displayed browser QR address
  requires an eligible local IPv4 connection.

MicYou v2.3.0 is built for a glibc 2.35 runtime baseline (Ubuntu 22.04), and the
preflight enforces that matching floor while still verifying the actual CLI loader
diagnostics. The AppImage does not remove its CLI’s system-library requirements.
The installed libraries and user audio session matter, not just the distribution
name. Meeting these requirements is not a blanket support claim for every SteamOS,
Bazzite, or other Linux installation.

Automatic setup checks the host and verifies runtime files before showing **Ready**.
It does not install system packages or replace libraries. Do not bypass verification
or modify system libraries to work around an error; update the OS or Decky Loader
when required. Ready does not confirm that your game is receiving audio.

See the [user guide](user-guide.md#troubleshooting) for setup help and
[development notes](development.md#official-runtime-and-preflight) for the dependency
security model.
