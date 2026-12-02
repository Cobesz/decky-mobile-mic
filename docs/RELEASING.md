# Releases

Publish the wrapper source, an installable ZIP and a Decky Store submission as separate decisions. Passing CI does not authorize distribution of an upstream binary, and a GitHub release does not confer Decky Store approval.

## Maintainer checklist

1. Review the intended public repository surface: source, commit authors, history, branches, tags, issues, pull requests, releases and Actions logs. Do not copy private pilot records or logs into a public release.
2. Confirm wrapper and third-party rights before tagging. For any ZIP containing upstream code, confirm the applicable notices and source obligations for the exact distributed bytes. If that cannot be established, do not upload the binary ZIP.
3. Bump `package.json` using Semantic Versioning and use a matching `vMAJOR.MINOR.PATCH` tag, with `-alpha.N` or `-beta.N` for pre-releases. Build from the reviewed clean commit with frozen dependencies. Do not reuse a version or replace a published ZIP in place.
4. Check the packaged manifest, root directory, executable mode, explicit file list and provenance. Record the ZIP's SHA-256 separately and verify it after downloading the exact candidate. Keep `micyou-decky` as the ZIP root unless an explicit compatibility migration is planned.
5. Test the exact final package on the platforms claimed. Record installation, process lifecycle, phone connection and audible audio separately. Verify settings preservation during an upgrade and that stopping the server terminates its listener. Do not retain raw audio or personal network details in public evidence.
6. Confirm a private vulnerability reporting channel works and the user guide has no private URLs. After explicit publication approval, verify anonymous access to the release and checksum before adding direct download links. Keep store instructions out of the installation guide until the listing exists.

## Release note template

**Decky Mobile Mic, experimental preview**

- Start and stop MicYou's existing microphone server from Game Mode. Connect using the MicYou app over native Wi-Fi or open the Web client with the displayed HTTPS QR code.
- Server process and client connection are shown separately. Native history is stored locally; browser status is aggregate.
- Use only a trusted LAN. Do not expose the microphone server to the internet. This wrapper adds no transport authentication or encryption; Web HTTPS and microphone permission are handled by MicYou and the browser.
- Include the exact tested OS/Decky/phone combinations, the package checksum and any unverified paths. Do not infer native audio, iOS compatibility or game support from a connected indicator.
- Do not advertise a downloadable ZIP or Decky Store availability until it is independently verified.
