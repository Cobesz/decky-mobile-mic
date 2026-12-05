# Backlog

Deferred, non-blocking findings from the independent alpha.6 review. They are recorded here so they are not lost; none is implemented for alpha.7 unless noted.

| ID | Item | Why deferred |
| --- | --- | --- |
| F-07 | Add an independent upstream signature or transparency-log check for the downloaded MicYou AppImage. The current SHA-256 anchor is inside the same ZIP. | Upstream publishes a digest, not a detached signature. A second trust root needs an upstream or external release decision. |
| F-08 | Remove the runtime lock file and an empty runtime directory during uninstall; document retained history separately. | Cosmetic cleanup; Decky owns part of the directory lifecycle. |
| F-09 | Raise or make configurable the 3 s start and 4 s stop windows. | Needs measured cold-start times on SteamOS and Bazzite before choosing values. |
| F-10 | Restore the original default input automatically after a hard CLI kill. | MicYou owns the saved value; a wrapper restore has its own race and default-device risks. |
| F-11 | Show the Web certificate fingerprint in Decky so a self-signed certificate can be compared. | Useful, but adds UI and certificate plumbing outside the release scope. |
| F-12 | Add Decky Store metadata and a `publish.image`. | The project ships as a developer ZIP, not a Store submission. |
| F-13 | Make the difference between development machines and a hardware-accepted artifact explicit in release notes. | Addressed in the alpha.7 release notes and hardware checklist; revisit for each release. |
| F-14 | Add a CycloneDX/SPDX SBOM and build attestation for the wrapper ZIP. | CI now uploads provenance and checksums; a full SBOM/attestation is a later supply-chain improvement. |
| F-15 | Recheck settings-directory ownership, set `mode=0o700` on first history creation, and pin the pnpm tarball integrity in CI. | Small hardening items; the current permissions and read-only CI already limit exposure. |
| F-16 | Keep a pidfd or an equivalent identity handle for the CLI during startup so recovery still works if the `/proc/<pid>/stat` start time cannot be read. | Recovery is currently disabled when the startup identity read fails. The server remains controlled and visible, but a later guardian crash cannot be scoped safely. |
| AUDIO-01 | Make the MicYou PipeWire **technical** name configurable upstream so Steam’s picker can show a chosen identifier. | Research branch has a PoC, but no hardware Steam proof, no reproducible audio parity, and GPL distribution obligations. Keep alpha.6’s official dependency and friendly labels. |
| CI-01 | Publish a reusable, non-maintainer-verifiable artifact attestation service for private drafts. | A private GitHub draft is not a credential-free distribution channel. The public release process uses CI artifacts and a verified checksum. |

## Notes

- Alpha.6 remains the proven rollback baseline. Its release draft and assets are not modified.
- The MicYou dependency remains the official v2.2.3 AppImage. No fork, patch, or native payload is shipped.
- The research-only `research/micyou-configurable-audio-name` branch is not merged.
