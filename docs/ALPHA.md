# Alpha build details

Install `decky-mobile-mic-v0.1.0-alpha.7.zip` directly in Decky. For installation, upgrades and using your phone, follow the [user guide](../USER-GUIDE.md). This alpha has not yet been verified on SteamOS or Bazzite hardware. See [compatibility and tested platforms](COMPATIBILITY.md) for the technical floor, expected distributions and the automated evidence.

## What the ZIP contains

The ZIP contains the plugin, compiled frontend and rebuild sources. It does not contain the MicYou executable or AppImage. On first setup, the plugin downloads the official MicYou `v2.2.3` AppImage directly from upstream and checks its size and SHA-256 against the [artifact lock](../upstream/artifact-lock.json). It runs the verified AppImage in extraction mode, checks each required file, and caches those files in Decky’s plugin runtime directory. Setup does not start the microphone server.

The host needs Linux x86-64, glibc 2.43 or newer, the system’s `/usr/bin/python3`, Decky’s Python 3.11 or newer, and a working PipeWire user session with the ALSA PipeWire modules and tools. Setup checks the native loader, audio modules and session without starting the server or changing audio settings. It does not install system packages. A working standalone MicYou AppImage does not establish that the extracted server will run under Decky.

## Source and relinking the frontend

The bundle incorporates `@decky/api` 1.1.3, under the [GNU LGPL 2.1](../licenses/decky-api-LGPL-2.1.txt). The ZIP ships its complete pinned tracked source and build files in `vendor/decky-api/`. npm's `gitHead` for that exact package is `d1b7f16070777a0ada939cbacd3606eeba0574f5`, the `loader-api` `v1.1.3` tag. The ZIP includes the wrapper source, lockfile, build config, sourcemap and [notices](../THIRD_PARTY_NOTICES.md). You may modify the combined frontend for your own use and reverse engineer it to debug those modifications without restriction from this project; the library itself remains licensed under the LGPL.

The following is optional developer tooling, not part of installation. Keep the original ZIP. On a build workstation with Node.js `24.23.0`, Python 3 and pnpm `10.34.9`, extract a fresh copy, enter its `micyou-decky` directory, install the locked wrapper dependencies with `pnpm install --frozen-lockfile --ignore-scripts`, and edit `vendor/decky-api/src/`. Then run (this assumes the original ZIP was kept two directories above the extracted root):

```sh
(
set -e
pnpm --dir vendor/decky-api install --frozen-lockfile --ignore-scripts
pnpm --dir vendor/decky-api exec tsc --project tsconfig.json --types react,react-router
# Replace only the extracted copy's npm symlink; do not write into pnpm's store.
test -L node_modules/@decky/api
unlink node_modules/@decky/api
ln -s ../../vendor/decky-api node_modules/@decky/api
pnpm build
python3 scripts/package-plugin.py --relink-from ../../decky-mobile-mic-v0.1.0-alpha.7.zip \
  --relinked-dist dist --output ../../decky-mobile-mic-local-relinked.zip
)
```

Adjust the original ZIP path and filename to match your copy. The local ZIP uses your rebuilt `dist/index.js` and sourcemap without changing the backend or runtime artifact lock. Its `SOURCE.json` marks it as locally relinked and checksums what it ships; its bundled source files remain those of the original ZIP, not the edits in your working copy. Keep your modified source separately. Do not present the modified build as an official release.
