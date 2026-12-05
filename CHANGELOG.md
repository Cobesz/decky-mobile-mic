# Changelog

## v0.1.0-alpha.6

- Set the virtual microphone’s description, nickname and media label to **Decky Mobile Mic**. Apps that display only the technical identifier will still show `MicYouVirtualMic`; routing is unchanged.

## v0.1.0-alpha.5

- Start either connection mode directly after choosing it. The network safety guidance remains in the docs; server binding and client access are unchanged.

## v0.1.0-alpha.4

- Start Web mode to get a QR code and manual HTTPS address automatically, without picking from a list of network addresses.
- Show a prominent connection status in both modes. **Connected** confirms a phone connection, not that the receiving app can hear it.

## v0.1.0-alpha.3

- Restore the Web QR code when a verified address is available. If more than one address is verified, choose the one on the phone’s network. The HTTPS address stays available for manual entry.
- Show **Decky Mobile Mic** as the virtual microphone’s display name where supported. The internal `MicYouVirtualMic` name and MicYou’s audio routing are unchanged.

## v0.1.0-alpha.2

- Private test build with automatic MicYou setup, Wi-Fi and browser modes, per-session history opt-in, and server cleanup on Decky backend exit.