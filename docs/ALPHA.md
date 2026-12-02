# Experimental alpha: assemble your own Decky ZIP

**The download is a wrapper kit, not a Decky installation ZIP.** It contains the wrapper frontend and its rebuild sources, but no MicYou executable or AppImage. The ZIP made from it is for your own installation, not for redistribution. A kit marked `PRIVATE PREVIEW` is not a public release.

## Build and install your personal copy

1. Extract the kit and open a terminal in `decky-mobile-mic-alpha-kit`. Use a normal user account, not `root` or `sudo`. You need Python 3 and `unsquashfs` (the `squashfs-tools` package on most Linux systems; `squashfs` on macOS with Homebrew). If the tools aren't available on your Deck, do the assembly on a separate Linux or Mac workstation and transfer only the finished ZIP. Don't modify SteamOS's read-only system installation for this.
2. Download the pinned **official MicYou AppImage directly from MicYou**, then assemble it locally:

   ```sh
   curl --fail --location --proto '=https' --proto-redir '=https' \
     --output MicYou-Linux-2.2.3.AppImage \
     https://github.com/MicYou-Dev/MicYou/releases/download/v2.2.3/MicYou-Linux-2.2.3.AppImage
   python3 scripts/assemble-alpha.py --appimage MicYou-Linux-2.2.3.AppImage \
     --output decky-mobile-mic-local-alpha.zip
   ```

   Assembly checks the AppImage's locked size and SHA-256, extracts five exact allowlisted files using `unsquashfs`, then verifies each file again. It does not execute MicYou, download anything itself, or write into Decky's plugin directory. Never run the AppImage to perform this assembly. Decky's backend does not fetch or extract any external payload.
3. On the Deck, use **Decky → Settings → Developer → Install Plugin from ZIP File** (enable Developer Mode first) and select `decky-mobile-mic-local-alpha.zip`, not the original kit. Use a trusted LAN; see [USER-GUIDE.md](../USER-GUIDE.md).

The pinned executable is Linux x86-64 and references `GLIBC_2.43`; the assembly workstation need not run it, but the target must supply the required library ABI. A successful assembly does not establish that it runs on your SteamOS/Bazzite build, that a phone connects, or that audio is audible. A running official desktop AppImage alone does not establish Decky-child compatibility.

## Source and relinking the frontend

The bundle incorporates `@decky/api` 1.1.3, under the [GNU LGPL 2.1](../licenses/decky-api-LGPL-2.1.txt). The kit ships its complete pinned tracked source and build files in `vendor/decky-api/`. npm's `gitHead` for that exact package is `d1b7f16070777a0ada939cbacd3606eeba0574f5`, the `loader-api` `v1.1.3` tag; the kit builder verifies that the installed npm TypeScript sources and the JavaScript cited in the sourcemap match the corresponding inputs. The kit includes the wrapper source, lockfile, build config, sourcemap and [notices](../THIRD_PARTY_NOTICES.md). You may modify the combined frontend for your own use and reverse engineer it to debug those modifications, without restriction from this project; the library itself remains licensed under the LGPL.

To rebuild with a modified Decky API, use Node.js and pnpm `10.34.9` (the tool version used by CI). Start in a freshly extracted kit, install the locked wrapper dependencies with `pnpm install --frozen-lockfile --ignore-scripts`, and edit `vendor/decky-api/src/`. Then run:

```sh
pnpm --dir vendor/decky-api install --frozen-lockfile --ignore-scripts
pnpm --dir vendor/decky-api exec tsc --project tsconfig.json --types react,react-router
# Replace only the kit's npm symlink; do not write into pnpm's shared store.
test -L node_modules/@decky/api && unlink node_modules/@decky/api && \
  ln -s ../../vendor/decky-api node_modules/@decky/api
pnpm build
python3 scripts/assemble-alpha.py --appimage MicYou-Linux-2.2.3.AppImage \
  --output decky-mobile-mic-local-relinked.zip
```

The install ZIP uses your rebuilt `dist/index.js`; the AppImage verification remains unchanged. `KIT-SOURCE.json` describes the original kit and is not a checksum claim for any locally modified files.

## Maintainer gates (not a publication authorization)

- Confirm copyright and permission for the original wrapper; add its tracked license and confirm inherited notices. The wrapper and separately executed upstream program are treated as separate components; don't depend on the MicYou Plugin Exception for permission to convey the CLI.
- Build the distributable **kit only**, from the frozen alpha tag. Build in a reviewed checkout with the same Node/pnpm versions as CI, a Decky `loader-api` checkout pinned at `v1.1.3`, and the MicYou checkout at `v2.2.3` (used only to copy its exact license text):

  ```sh
  python3 scripts/package-alpha-kit.py --decky-api-source /path/to/loader-api \
    --micyou-source /path/to/MicYou --output /existing/output/decky-mobile-mic-alpha-kit.zip
  ```

  `--private-preview` is for local review before those release gates. Verify the kit hash and inventory, test relinking and local assembly using the exact official AppImage, and test installation and audio separately on the named target before advertising compatibility. Never upload the assembled ZIP, AppImage, or existing developer ZIP as the alpha kit.
- A **bundled CLI ZIP** remains a separate decision under [GPLv3 §6](https://www.gnu.org/licenses/gpl-3.0.html#section6). The upstream [tagged source](https://github.com/MicYou-Dev/MicYou/tree/4bd5d9f31baf4eba2c66fcfc8036304069dcf1de) has a locked Cargo workspace and the [sidecar build recipe](https://github.com/MicYou-Dev/MicYou/blob/4bd5d9f31baf4eba2c66fcfc8036304069dcf1de/tauri-app/prepare-sidecars.js), not all model production inputs. [The upstream merge](https://github.com/MicYou-Dev/MicYou/pull/366) identifies the external `libmicyou` model toolchain. At [the inspected `libmicyou` commit](https://github.com/OrientCOMPASS/libmicyou/tree/0b2ba8859de17c1ec19a53b6d14a4db1e4939063), the `aec7.mcy` and `purevox6.mcy` Git blobs match the release tree, and the original ONNX files and compiler are present. That repo has no detected repo-wide license; do not mirror the compiler without documented rights, verify generation and model provenance, and obtain any missing permissions. The embedded `alpine.min.js` is byte-identical to npm `alpinejs@3.14.8/dist/cdn.min.js` ([corresponding source tag](https://github.com/alpinejs/alpine/tree/e85716dd46d205937b414b97b9a39c06c96ca8)); include its upstream MIT notice and audit transitive embedded components. A model file match or release tag is not full Corresponding Source or notice coverage. Request the exact release build environment, generation recipe/license and component notices from upstream, or make and separately clear a reproducible licensed source build. Until then, prefer local assembly.
