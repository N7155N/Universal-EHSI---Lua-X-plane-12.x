# Repository audit — 30 December 2026

- Public repository, default branch main at `806013b90f8783752c218f33a493036c1506770a`; beta at `3001f31fd1ff7929a492eed200664104f082385c` is seven commits ahead, zero behind.
- Eight original branches; every one is an ancestor of the beta. No tags or releases found in GitHub refs/release listing.
- Beta tree: 197 tracked files, 104 unique blob SHAs, including 52 files inside Release_v0.8.0. The root README and launchers on beta refer to v0.7.6 while the beta is under Release_v0.8.0. v0.7.8, v0.7.9 and research lab are cumulative historical copies.
- Verified all 41 manifest-listed inner payload files by decoding GitHub blob bytes, computing SHA-256 and comparing byte counts. All passed. The manifest itself is not self-hashed. The proposal leaves all 52 candidate files unchanged.
- Scanned all 104 unique blob contents in the beta tree for common literal credential signatures, including private-key headers and common API token patterns; no matches. No raw database, terrain archives or executable files were identified in that tree. This is not a full secret-history, software composition or licence audit; older-only blobs and unusual secret patterns may be missed.
- Batch launchers and installer use paths relative to their own directory. Local desktop, OPERA and terrain runtime paths, simulator defaults and installer target paths remain development-specific. No candidate file is relocated or rewritten; Windows/live and clean-machine packaging require testing.
- Root and beta MIT licence text present; third-party data and software obligations remain open.
- Setup Manager repository exists separately; reported size zero at audit. No files, branches or versions are changed there.
- The proposed cleanup removes historical duplicate working-tree files and stale root launchers; their originals remain reachable via immutable [historical commits](HISTORY.md). Preserve original branch refs pending separate approval. No runtime testing has been performed for this housekeeping proposal.
