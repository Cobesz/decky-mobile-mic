This patch fixes setup on systems that were wrongly rejected for having glibc older than 2.43 even though the bundled MicYou v2.3.0 runtime only needs glibc 2.35.

## What's changed

- Lower the preflight floor to glibc 2.35, matching the pinned MicYou v2.3.0 Linux runtime.
- Keep the existing loader, library, PipeWire, ALSA and private audio-route verification.
- Refresh frontend build typings.

Download the plugin ZIP from **Assets**, not **Source code (zip)**, and install it through **Decky Loader** in Game Mode. **MicYou app** and **Phone browser** connections are unchanged.
