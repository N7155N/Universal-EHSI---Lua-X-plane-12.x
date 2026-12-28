# Universal GA EHSI — X-Plane 12

External, read-only electronic horizontal situation indicator for flight simulation. The current development baseline is **v0.7.3**, based on v0.7.2 with Native / Hybrid source-mode selection.

## Current status

- First-launch Native / Hybrid mode selection and strict provider isolation.
- Native: eligible X-Plane airport and radio chart symbols, plus live instrument telemetry; no external geographical database access. Native basemap, airspace and terrain providers are **not yet implemented**.
- Hybrid: existing Natural Earth / GeoData, OpenAIP and Sonny Terrain providers, with eligible native symbols and live telemetry.
- Frozen typography and terrain worker retained. No simulator writes or terrain alerts.
- Minimal isolated tests and inherited synthetic renderer checks passed; Windows/WebView and live simulator validation remain outstanding.

## Getting started

Download/clone the repository into a new folder, close any previous EHSI instance (HTTP 8768 / UDP 49103), and run `Start_EHSI_v0.7.3.cmd`. Use `Choose_Data_Mode.cmd` to reopen the selector. See [README.txt](README.txt) for the supplied Windows workflow, local data dependencies and rollback. The LAB drive defaults are configurable where supported; the supplied Hybrid terrain runtime and database paths must match your local setup.

## Architecture and maintenance

- [Frozen data-source allocation v1.0](Universal_GA_EHSI/FROZEN_DATA_SOURCE_ALLOCATION_v1.0.md)
- [v0.7.3 release notes](Universal_GA_EHSI/Universal_GA_EHSI_ReleaseNotes_v0.7.3.md)
- [Frozen typography scope](Universal_GA_EHSI/FROZEN_TYPOGRAPHY_SCOPE_v0.7.2.md)
- [Validation status](SYNTHETIC_TEST_RESULTS.txt)
- [Payload manifest](Universal_GA_EHSI/Universal_GA_EHSI_Manifest_v0.7.3.json)

Maintain source in this repository. Future development should use branches and reviewable commits, preserving the frozen baselines. Update manifests and release notes when packaging. Do not commit local database contents, scenery, native/commercial navigation records, simulator assets, credentials or machine-specific inspection reports.

**Simulation only — not for real-world navigation.** Native chart data is subject to applicable licences; the source-mode choice does not grant data reuse rights. No third-party data is distributed with this source.
