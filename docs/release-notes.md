This release restores the previous glibc 2.43 host requirement for Decky Mobile Mic. The bundled MicYou v2.3.0 runtime is unchanged.

## What's changed

- Restore the glibc 2.43 preflight floor and matching user-facing diagnostic.
- Revert the unrelated glibc 2.35 adjustment from v0.1.9.
- Keep loader, runtime library, PipeWire, ALSA and private audio-route verification unchanged.

Use both **MicYou app** and **Phone browser** as before on trusted local networks. Download the plugin ZIP under **Assets** from the release, not **Source code (zip)**, and install it through **Decky Loader**.
