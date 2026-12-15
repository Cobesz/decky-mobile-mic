This update prevents microphone audio from being played through your Steam Machine speakers when MicYou cannot establish its private virtual microphone route. If the route cannot be created or verified, the server stops and reports an error instead of using a system playback device.

## What's changed

- Keep the MicYou app and Phone browser audio output on the private PipeWire microphone route.
- Fail closed on missing, stale, or unsafe output routes; no system default device or user audio settings are changed.
- Verify the PipeWire links to the virtual microphone before reporting the server ready.

## Install or update

Download the plugin ZIP from **Assets**, not **Source code (zip)**, and install it
through Decky Loader. See the [user guide](user-guide.md) for installation and troubleshooting.

Use only trusted local networks; read the [privacy and safety guide](user-guide.md#privacy-and-safety).
Report problems on [GitHub](https://github.com/Cobesz/decky-mobile-mic/issues).
