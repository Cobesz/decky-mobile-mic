# Releases

The release ZIP is built by CI from a reviewed tag. Do not upload a locally built ZIP as the release artifact. Local packaging is for development verification only.

## CI release pipeline

1. Update `package.json` and the release notes.
2. Commit the reviewed changes and merge them to `main`.
3. Create the lightweight `v0.1.0-alpha.7` tag on the exact release commit and push the tag.
4. The `CI` workflow checks that the tag equals `v` plus `package.json` and that the tag points at the checked-out commit.
5. CI builds and verifies the ZIP, writes `SHA256SUMS` and `CI-PROVENANCE.json`, and uploads the ZIP with both files as the `decky-mobile-mic-v0.1.0-alpha.7` artifact.
6. Download that CI artifact. Verify its `SHA256SUMS` and `CI-PROVENANCE.json`, and check that `SOURCE.json` contains the tag, wrapper commit and artifact lock.
7. Upload only those validated bytes to the private GitHub release draft.

## Build the ZIP locally for verification

Use a clean checkout at the reviewed commit, Node.js `24.23.0`, pnpm `10.34.9` and Python 3. Have local Git checkouts of Decky `loader-api` with the `v1.1.3` tag and MicYou with the locked `v2.2.3` tag. The MicYou checkout supplies only the license text; the packager doesn’t download the AppImage.

From the wrapper checkout, with the upstream checkouts next to it:

```sh
python3 scripts/package-plugin.py --source-commit "$(git rev-parse HEAD)" \
  --decky-api-source ../loader-api --micyou-source ../MicYou \
  --output ../decky-mobile-mic-v0.1.0-alpha.7.zip
```

The packager installs locked frontend dependencies and builds from the committed sources. It does not create a tag or publish anything. A local ZIP is for checking the contents; the release artifact must come from CI. For another version, update `package.json` first and match the ZIP filename and release tag to it. Don’t replace a published ZIP in place.

## Before publishing

- Check that the ZIP has one `micyou-decky` root and that its files match `SOURCE.json`. It should include the [notices](../THIRD_PARTY_NOTICES.md) and everything needed to [rebuild and relink the frontend](ALPHA.md#source-and-relinking-the-frontend), but no MicYou AppImage, executable or extracted files. Verify the relink instructions against the ZIP and record its SHA-256.
- Test the exact final ZIP on the devices you plan to name. Check first-time setup online, a second launch with the cache, stopping the server, and what happens to settings and runtime files when upgrading or uninstalling. Say separately what worked: installation, server startup, phone connection and audible input. Report untested modes or platforms as untested.
- Keep private logs, network details and recordings out of release notes. Once repository visibility is approved and the repository is public, enable GitHub private vulnerability reporting and verify that **Report a vulnerability** opens its private submission form from a non-maintainer account. Keep the release in draft until this works. Once the release is published, check the download and its SHA-256 as a reader before linking to it.

Release notes should name the ZIP and its checksum, explain that setup needs an internet connection and downloads MicYou automatically, and link to the [user guide](../USER-GUIDE.md). Include the actual OS, Decky Loader and phone/browser combinations tested.

## Native MicYou files

Don’t upload the upstream AppImage, the extracted CLI or its resources as part of this release. Any future distribution of those files needs a separate review of rights, notices and Corresponding Source under [GPLv3 §6](https://www.gnu.org/licenses/gpl-3.0.html#section6). Check the exact upstream license and exception as well as the embedded Web code and model/toolchain terms. The [pinned MicYou source](https://github.com/MicYou-Dev/MicYou/tree/4bd5d9f31baf4eba2c66fcfc8036304069dcf1de) alone does not establish complete source or notice coverage for the native payload.
