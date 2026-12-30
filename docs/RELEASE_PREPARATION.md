# Community Beta 1 — release preparation

**Not published.** Proposed tag: `v0.8.0-beta.1`. Freeze source: `3001f31fd1ff7929a492eed200664104f082385c`. Maintainer approval is required before merging, creating/deleting branch refs as part of cleanup, renaming, or publishing; do not publish until the live acceptance gates pass.

## Candidate package

Build from the reviewed commit after approval. Package the contents of **Release_v0.8.0 only**, keeping the top-level launchers, installer, guide, MIT licence, and inner manifest/payload together. Do not use the entire repository auto-generated source ZIP as the installer.

```powershell
# Run from the repository root, with Git installed.
git archive --format=zip --output=Universal_GA_EHSI_v0.8.0_Beta1.zip HEAD:Release_v0.8.0
Get-FileHash .\Universal_GA_EHSI_v0.8.0_Beta1.zip -Algorithm SHA256
```

Record the resulting actual SHA-256 in SHA256SUMS.txt and test an extracted copy; do not invent checksum values. Verify the inner manifest against the extracted bytes and ensure the archive contains exactly the approved payload. Use an explicit reviewed commit rather than HEAD in final publication automation. The repository .gitattributes disables text normalization; retain CRLF and hash integrity.

## Release notes draft

Universal GA EHSI v0.8.0 — Community Beta 1: ARC and HSI are always heading-up, while MAP remembers Heading/North/Track Up across mode changes and restarts. Existing terrain VSD, telemetry, OPERA preference, NOAA SIGMET and ToLiss readouts remain. This portable Windows candidate relies on separately installed telemetry bridge and independently supplied data. Simulation only.

## Approval checklist
- [x] All eight original branch heads and ancestry reviewed.
- [x] All 41 inner-manifest hashes and sizes independently verified against Git blobs at the frozen commit.
- [x] Candidate file inventory reviewed; no raw datasets, bridge, binaries or obvious credential literals found by the limited scan.
- [ ] Validate third-party terms and actual dependency resolution; prepare notices and attribution.
- [ ] Obtain redacted day/night screenshots and produce illustrated user manual PDF with setup instructions.
- [ ] Clean Windows install, WebView/browser, alternate paths, optional dependency installation, rollback and actual ZIP extraction test.
- [ ] Complete the [live acceptance checklist](../Release_v0.8.0/BETA_ACCEPTANCE.md), including 30-minute flight and source switching.
- [ ] Record raster fixture/online weather test results and any known limits.
- [ ] Confirm packaging, SHA256SUMS, and documentation; obtain maintainer approval.
- [ ] Merge using a **merge commit** (preserves milestones), verify main payload against frozen hashes; create and verify tags if approved.
- [ ] Publish labelled GitHub **pre-release** only after separate approval.

Planned assets: candidate ZIP, SHA256SUMS.txt, reviewed user manual PDF, installation/data setup guide, release notes. No release asset or tag has been published by this PR.
