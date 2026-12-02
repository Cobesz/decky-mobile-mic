# Releases

Publish the wrapper source, an installable ZIP and a Decky Store submission as separate decisions. Passing CI does not authorize distribution of an upstream binary, and a GitHub release does not confer Decky Store approval.

## Maintainer checklist

1. Review the intended public repository surface: source, commit authors, history, branches, tags, issues, pull requests, releases and Actions logs. Do not copy private pilot records or logs into a public release.
2. Confirm wrapper and third-party rights before tagging. The direct-install alpha ZIP ships wrapper/frontend code and source, not a native payload. Confirm the bundled notices, pinned LGPL library source and working relink route for the exact frontend. Do not upload a native payload under this release process.
3. Use a SemVer alpha version in `package.json`. Build locally from the approved clean commit with frozen dependencies using [`scripts/package-plugin.py`](ALPHA.md#maintainer-gates-not-a-publication-authorization). The packager needs no tag and does not write tags or releases. After separate approval, a public release uses a matching `vMAJOR.MINOR.PATCH-alpha.N` tag. Do not reuse a published version or replace a published ZIP in place.
4. Check the manifest, single `micyou-decky` root, explicit file inventory and `SOURCE.json` hashes. Confirm the ZIP has no MicYou executable, AppImage or extracted payload, and that the notices, pinned source and wrapper build inputs are present. Record the ZIP's SHA-256 separately and verify it after downloading the exact candidate. Keep the ZIP root stable unless an explicit compatibility migration is planned.
5. Test the exact final package on the platforms claimed. Verify online initial setup, verification failure behavior, ready-state reuse, and the pinned executable's `GLIBC_2.43` requirement on the named target. Record installation, runtime setup, process lifecycle, phone connection and audible audio separately. Verify settings preservation during upgrade, that stopping the server terminates its listener, and what uninstall does to runtime data. Do not retain raw audio or personal network details in public evidence.
6. Confirm a private vulnerability reporting channel works and the user guide has no private URLs. After explicit publication approval, verify anonymous access to the release and checksum before adding direct download links. Keep store instructions out of the installation guide until the listing exists.

## Release note template

**Decky Mobile Mic, experimental preview**

- Start and stop MicYou's existing microphone server from Game Mode. Connect using the MicYou app over native Wi-Fi or open the Web client with the displayed HTTPS QR code.
- Server process and client connection are shown separately. Native history is stored locally; browser status is aggregate.
- Install the approved ZIP directly in Decky. The ZIP does not contain MicYou. First use needs internet access to obtain the pinned official Linux AppImage `v2.2.3` directly from upstream and compatible Linux x86-64 system libraries. Report unsupported and untested targets explicitly.
- Use only a trusted LAN. Do not expose the microphone server to the internet. This wrapper adds no transport authentication or encryption; Web HTTPS and microphone permission are handled by MicYou and the browser.
- Include the exact tested OS/Decky/phone combinations, the package checksum and any unverified paths. Do not infer native audio, iOS compatibility or game support from a connected indicator.
- Do not advertise a downloadable ZIP or Decky Store availability until it is independently verified.

## Native payload: separate review required

The legacy kit, personal assembly and developer ZIP scripts are developer-only. Do not upload a locally assembled ZIP, the upstream AppImage or extracted native files as an alpha release. The project's switch to a native-free wrapper ZIP does not resolve source or notice coverage for separate binary redistribution.

A ZIP containing the upstream CLI remains a separate decision under [GPLv3 §6](https://www.gnu.org/licenses/gpl-3.0.html#section6). The [pinned source](https://github.com/MicYou-Dev/MicYou/tree/4bd5d9f31baf4eba2c66fcfc8036304069dcf1de) has a locked Cargo workspace and a [sidecar build recipe](https://github.com/MicYou-Dev/MicYou/blob/4bd5d9f31baf4eba2c66fcfc8036304069dcf1de/tauri-app/prepare-sidecars.js), not all model production inputs. [The upstream merge](https://github.com/MicYou-Dev/MicYou/pull/366) identifies an external `libmicyou` model toolchain. The [inspected `libmicyou` revision](https://github.com/OrientCOMPASS/libmicyou/tree/0b2ba8859de17c1ec19a53b6d14a4db1e4939063) has matching `aec7.mcy` and `purevox6.mcy` Git blobs plus original ONNX files and the compiler, but no detected repo-wide license. Do not mirror the compiler without documented rights. The embedded `alpine.min.js` matched npm `alpinejs@3.14.8/dist/cdn.min.js` ([corresponding source tag](https://github.com/alpinejs/alpine/tree/e85716dd46d205937b414b97b9a39c06c96ca8)); include its upstream MIT notice and audit transitive embedded components in any future native redistribution review. These matches do not establish full Corresponding Source or notice coverage. Request the exact build environment, generation recipe, licenses and notices, or separately clear a reproducible licensed source build before considering native distribution.
