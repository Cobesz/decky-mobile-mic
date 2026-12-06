# Releasing Decky Mobile Mic

## Review and approval boundaries

Prepare documentation and packaging on a private PR. Do not merge until the
maintainer approves. Do not alter an existing tag, ZIP, checksum or provenance.
The tested reference stays immutable. Keep repository visibility private and
leave historical releases intact until their separate deletion approval.

The patch uses `0.1.1` in `package.json`, tag `v0.1.1`, release title
**Decky Mobile Mic v0.1.1 — Bazzite/Btrfs Setup Fix**, and asset
`decky-mobile-mic-v0.1.1.zip`. The release is **not** a prerelease.
The existing v0.1.0 tag, ZIP, checksums and provenance must remain unchanged
and retrievable; do not rename, replace or delete them for this patch.
Approval to fix setup does not authorize public visibility or publication.
Use [release notes](release-notes.md) as the draft text; when posting to GitHub,
replace relative documentation links with URLs at the exact release tag.

## CI-built release and provenance

1. Merge the approved PR to main. Check that the release tree matches the reviewed
   candidate and all required CI checks succeed on the resulting commit.
2. Create a **lightweight tag** `v0.1.1` on that exact commit, then push it.
   Do not substitute an annotated tag without revalidating the workflow semantics.
3. The tag CI checks tag == `v` + package version and HEAD == pushed commit,
   builds a fresh ZIP from the clean committed tree, and records the tag in `SOURCE.json`.
4. Download the CI artifact `decky-mobile-mic-v0.1.1`. It contains the ZIP,
   `SHA256SUMS`, and `CI-PROVENANCE.json`. Never rebuild locally for distribution.
5. Verify the SHA-256, byte size, provenance commit/ref/tag/run ID and every ZIP
   member against `SOURCE.json`. Inspect native-payload exclusion and doc/license links.
6. Create a **private draft** with `prerelease=false`, the approved notes and the
   CI-built ZIP as its only asset. Keep `SHA256SUMS` and `CI-PROVENANCE.json` in the
   CI artifact and private maintainer archive, not among end-user release assets.
   Download the uploaded ZIP again and compare its bytes.

`SOURCE.json` enumerates hashes of all other members, not itself. CI provenance
records the outer ZIP hash and size. These checks provide traceability, not an
independent signature, SBOM, build attestation or guarantee of a compromised runner.

## Local verification and relinking

Local ZIPs are only for tests or modified-library relinking, never official downloads.
Use a clean checkout, the [pinned tools](development.md#clean-checkout-checks), and
local source checkouts at Decky loader-api v1.1.3 and MicYou v2.2.3:

```sh
python3 scripts/package-plugin.py --source-commit "$(git rev-parse HEAD)" \
  --decky-api-source ../loader-api --micyou-source ../MicYou \
  --release-tag v0.1.1 --output ../decky-mobile-mic-local-verification.zip
```

The packager verifies pins and source notices, installs locked dependencies,
builds and checks the frontend, and refuses a dirty tree or existing output.
It fetches no AppImage and includes no native payload. For library changes, follow
[frontend relinking](development.md#sources-and-frontend-relinking).

## Exact ZIP smoke check

Record ZIP hash, OS, glibc, Decky Loader, plugin, phone/client and browser versions.
Do not reuse previous build acceptance as acceptance of this artifact.

- Install/upgrade through Decky; one plugin entry and expected history behavior.
- Open online; automatic setup reaches Ready without manual cache repair.
- Connect the MicYou app over Wi-Fi; waiting → Connected → disconnect → reconnect.
- Start Web mode; scan QR and test manual URL, permissions and certificate handling.
- Test audible input in Steam and Discord using the receiving app’s input test.
- Stop both modes; listener and own helpers disappear; original input is restored.

Extended reboot, reload, crash and uninstall checks remain separate
[hardware gates](compatibility.md#acceptance-of-the-exact-011-zip).
The maintainer’s successful v0.1.0 Steam Machine test and earlier reference-build
Bazzite desktop acceptance are separate from acceptance of the new ZIP. The isolated
Bazzite provisioning diagnostic did not start a server or test audible audio.

## Historical archive and deletion gate

Before removal, archive every historical release’s original assets, notes, metadata,
checksums, source/provenance and relevant CI evidence outside the public repository.
Preserve Git objects in a tested bundle and confirm the rollback references restore.
Record missing evidence. A branch in this repository is not a private archive.

The v0.1.0 release is excluded from historical deletion for this patch.
Only after the new draft is validated, rollback is verified and the maintainer
approves an **exact deletion list**, remove historical releases/drafts and approved
refs/artifacts. Read back the list after deletion. Do not delete main or the new
release, move tags, force-push, or rewrite history without separate authorization.
Internal files removed from the working tree remain in history and possibly PRs,
logs or caches. Sensitive historical content is a publication blocker until resolved.

## Publication gate

1. Confirm approved cleanup, exact-artifact acceptance, license/privacy checks,
   archive recovery, and approved historical-release deletion. Retain the private
   evidence ledger; do not publish internal reports or secret-bearing logs.
2. Confirm a private vulnerability contact path works before changing visibility.
   GitHub Private Vulnerability Reporting is available for public repositories;
   a private-repository 404 is not a working anonymous reporting channel.
3. After **separate visibility approval**, make the repository public and immediately
   enable [Private Vulnerability Reporting](https://docs.github.com/en/code-security/security-advisories/working-with-repository-security-advisories/configuring-private-vulnerability-reporting-for-a-repository).
4. Verify the private submission form with a non-maintainer account. If unavailable,
   record BLOCKED and stop; do not claim a successful test or publish the release.
5. With **separate release-publication approval**, publish the validated draft as
   the latest regular release. No old internal prereleases should remain visible.
6. Check anonymously: README/docs/images, source and tag, release download and hash,
   security-reporting path, and Releases/Tags overview. A `latest` link is valid
   only after a regular release exists. Link the fixed asset name for traceability.

Never infer publication permission from approval to prepare, merge, or test.
