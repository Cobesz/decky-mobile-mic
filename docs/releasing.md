# Releasing Decky Mobile Mic

## Prepare a release

Use a new package version and matching tag for each release. Never move an existing
tag or replace a release’s ZIP, checksums, or provenance. Keep previous releases
available for rollback. Preparation does not authorize merging, publishing, changing
repository visibility, or deleting releases; obtain maintainer approval for each action.

1. Update `package.json`, [the changelog](../CHANGELOG.md), and the short
   [release notes](release-notes.md). Keep general documentation version-independent.
2. Review dependency pins, required notices, package contents, and
   [privacy guidance](user-guide.md#privacy-and-safety).
3. Run the [clean-checkout checks](development.md#clean-checkout-checks).
4. Merge the approved changes and confirm required CI checks pass on the resulting
   commit before tagging it.

Derive all release identifiers from the reviewed package version, from the repository root:

```sh
version="$(python3 -c 'import json; print(json.load(open("package.json"))["version"])')"
release_tag="v${version}"
artifact_name="decky-mobile-mic-${release_tag}"
zip_name="${artifact_name}.zip"
```

Use a title such as **Decky Mobile Mic ${release_tag} — Short description**.
The notes body should not repeat the product/version title. When posting notes to
GitHub, replace relative documentation links with URLs at the exact release tag.

## Build and attach the official ZIP

1. Create a **lightweight tag** named by `$release_tag` on the exact approved commit
   and push it only with approval. Do not substitute an annotated tag without
   reviewing the workflow’s tag semantics.
2. Tag CI verifies that the tag matches `v` plus the package version and that HEAD
   matches the pushed commit. It builds from a clean committed tree, recording the
   release tag in `SOURCE.json`. The on-tag unit tests and the packaged browser
   E2E suite must both pass. The workflow uploads artifacts only after both
   Chromium and mobile WebKit report successful tests with no skips or retries.
3. Download the CI artifact named by `$artifact_name` from that successful tag
   run, not the similarly named branch-run artifact. It contains `$zip_name`,
   `SHA256SUMS`, and `CI-PROVENANCE.json`. Do not rebuild locally for distribution.
4. Verify the ZIP’s hash and size, provenance commit/ref/tag/run ID, and every member
   against `SOURCE.json`. Check the package allowlist, native-payload exclusion,
   license notices, and documentation links.
5. Create a draft release with the matching tag, approved title/notes, and explicit
   `prerelease=false` for a regular release. Attach the CI-built plugin ZIP as the
   only end-user asset; retain checksums and CI provenance in the maintainer archive.
6. Download the attached ZIP and compare its bytes with the CI artifact before
   approving publication.

`SOURCE.json` hashes every other member, not itself. CI provenance records the
outer ZIP hash and size. These checks provide traceability, not an independent
signature, SBOM, build attestation, or protection against a compromised runner.

## Release checks

Do not publish if the exact tag run failed, was cancelled, or did not test the ZIP
in both browsers. Green CI does not verify a real SteamOS/Bazzite audio session.
Use the exact candidate ZIP on the target device to check ZIP installation/update,
automatic setup to **Ready**, and both connection methods. Check QR/manual URL and browser permissions, audible
input in the receiving app, disconnect/reconnect, Stop, and restoration of the
previous input. Check reload/reboot behavior and any affected settings or history.
Keep private network details and recordings out of reports. Do not treat a connection
indicator as an audio test; see [cleanup limits](development.md#process-lifetime-and-limits).

Before publishing, confirm the approved draft and asset, working download and
[security-reporting path](../SECURITY.md), and maintainer authorization. Keep the
repository private unless a visibility change is explicitly approved. Do not expose
private reports or logs as release assets.

## Local verification and relinking

Local ZIPs are for verification or modified-library relinking, not official downloads.
Use a clean checkout, the [pinned tools](development.md#clean-checkout-checks), and
local source checkouts at Decky loader-api v1.1.3 and MicYou v2.3.0. From the
repository root, derive `release_tag` as above, then:

```sh
verification_zip="../decky-mobile-mic-${release_tag}-local-verification.zip"
python3 scripts/package-plugin.py --source-commit "$(git rev-parse HEAD)" \
  --decky-api-source ../loader-api --micyou-source ../MicYou \
  --release-tag "$release_tag" --output "$verification_zip"
```

The packager verifies source pins and notices, installs locked dependencies, builds
and checks the frontend, and refuses a dirty tree or existing output. It does not
fetch an AppImage or include a native payload. Preserve the committed-input and
archive-member allowlists in `scripts/package-plugin.py`; do not package a worktree
by recursively copying it. For library modifications, follow
[frontend relinking](development.md#sources-and-frontend-relinking).
