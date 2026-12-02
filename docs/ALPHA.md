# Experimental alpha: install the Decky ZIP

**The approved alpha ZIP installs directly in Decky.** It contains the plugin, compiled frontend and rebuild sources, but not the MicYou executable or AppImage. A local candidate build is not a public release.

## Install and start

Already installed? Follow the [upgrade and rollback instructions](../USER-GUIDE.md#troubleshooting-and-rollback) before installing another ZIP. Do not overlay a local ZIP on an existing install.

1. Get the approved alpha ZIP and check it against the separately published SHA-256. Do not select GitHub's generated source ZIP.
2. With Decky Loader installed, enable Developer Mode and select **Decky → Settings → Developer → Install Plugin from ZIP File**. Choose the alpha ZIP without extracting it.
3. Open **Decky Mobile Mic** while online. The plugin obtains the pinned official MicYou Linux AppImage `v2.2.3` directly from upstream, verifies it against the lock and prepares the dependency in its Decky runtime directory. When ready, choose a connection mode and start the server only when needed. Stop it when finished. No terminal, manual assembly or separate MicYou download is needed.

First setup downloads about 132 MB. Only after the full download matches its pinned size and SHA-256 does the plugin run the verified AppImage runtime in extraction mode, as the normal Decky plugin user. It never mounts the image, launches its desktop application, or starts the MicYou server during setup. It verifies all five extracted files separately and caches them in Decky's plugin runtime directory. No FUSE, `unsquashfs`, package manager, or system modification is needed; the installer uses the OS's existing `/usr/bin/python3` and Decky's Python 3.11 or newer.

The pinned executable needs Linux x86-64 and glibc 2.43 or newer. The exact automatic setup is not yet verified on SteamOS or Bazzite. Installation alone does not establish that the dependency runs, that a phone connects, or that audio is audible. A working standalone MicYou desktop AppImage also does not establish Decky-child compatibility. Initial setup requires upstream availability; an unavailable or changed artifact cannot be used. See the [user guide](../USER-GUIDE.md) for trusted-LAN use, troubleshooting and removal.

## Source and relinking the frontend

The bundle incorporates `@decky/api` 1.1.3, under the [GNU LGPL 2.1](../licenses/decky-api-LGPL-2.1.txt). The ZIP ships its complete pinned tracked source and build files in `vendor/decky-api/`. npm's `gitHead` for that exact package is `d1b7f16070777a0ada939cbacd3606eeba0574f5`, the `loader-api` `v1.1.3` tag. The packager compares the installed npm TypeScript sources with that source tree, and checks that the bundle's sourcemap identifies the installed API JavaScript. The ZIP includes the wrapper source, lockfile, build config, sourcemap and [notices](../THIRD_PARTY_NOTICES.md). You may modify the combined frontend for your own use and reverse engineer it to debug those modifications without restriction from this project; the library itself remains licensed under the LGPL.

The following is optional developer tooling, not part of installation. Keep the original ZIP. On a build workstation with Node.js, Python 3 and pnpm `10.34.9`, extract a fresh copy, enter its `micyou-decky` directory, install the locked wrapper dependencies with `pnpm install --frozen-lockfile --ignore-scripts`, and edit `vendor/decky-api/src/`. Then run (this assumes the original ZIP was kept two directories above the extracted root):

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
python3 scripts/package-plugin.py --relink-from ../../decky-mobile-mic-alpha.zip \
  --relinked-dist dist --output ../../decky-mobile-mic-local-relinked.zip
)
```

Adjust the original ZIP path and filename to match your copy. The local ZIP uses your rebuilt `dist/index.js` and sourcemap without changing the backend or runtime artifact lock. Its `SOURCE.json` marks it as locally relinked and checksums what it ships; its bundled source files remain those of the original ZIP, not the edits in your working copy. Keep your modified source separately. Do not present the modified build as an official candidate.

## Maintainer gates (not a publication authorization)

- Build from a reviewed clean alpha commit with frozen dependencies. Use local Git checkouts of Decky `loader-api` at `v1.1.3` and MicYou with its locked `v2.2.3` tag (the latter supplies only the exact license text):

  ```sh
  python3 scripts/package-plugin.py --source-commit "$APPROVED_COMMIT" \
    --decky-api-source ../loader-api --micyou-source ../MicYou \
    --output ../decky-mobile-mic-alpha.zip
  ```

  `APPROVED_COMMIT` is the full reviewed commit SHA at `HEAD`. No Git tag or remote release is created. Verify the archive inventory, SHA-256 and relink route, then test the exact ZIP and runtime dependency on the named target before advertising compatibility. The historical kit, personal assembly and developer ZIP scripts are developer-only; none of those outputs is the direct-install alpha deliverable.
- The alpha ZIP must not contain a MicYou executable, AppImage or extracted payload. This does not resolve source or notice requirements for separate binary redistribution. See [Releases](RELEASING.md) for the release gates and historical native-payload review.
