# Universal GA EHSI — X-Plane 12

A portable, external, read-only Electronic Horizontal Situation Indicator for desktop flight simulation.

**v0.8.0 — Community Beta 1** · Frozen instrument candidate · Live acceptance pending · MIT code licence

> Simulation only. Not certified or suitable for real-world navigation, weather avoidance, or terrain clearance.

## Start here

- [Beta candidate and quick start](Release_v0.8.0/README.md)
- [New tester prerequisites, data and rollback](Release_v0.8.0/BETA_TESTER_GUIDE.md)
- [Release notes](Release_v0.8.0/Universal_GA_EHSI/Universal_GA_EHSI_ReleaseNotes_v0.8.0.md)
- [Acceptance checklist](Release_v0.8.0/BETA_ACCEPTANCE.md)
- [Setup & Data Manager — separate project](https://github.com/N7155N/Universal-GA-EHSI-Setup-Manager)

This is source for the candidate, not a published public beta or a complete clean-machine installer. Use the **Release_v0.8.0** directory only; historical source snapshots are preserved in Git history.

## Instrument

- MAP with Heading, North and Track Up; ARC and HSI fixed Heading Up, with MAP preference restored after switching or restarting.
- Native/Hybrid data modes, terrain profile (VSD), traffic, weather and day/night display.
- Existing GA navigation and aircraft-specific ToLiss FMS readouts; generic FMS course/CDI coverage is not claimed.
- Optional Hybrid OPERA precipitation and NOAA published thunderstorm SIGMET overlays. Real-world feeds may differ from simulator weather; no clearance or hazard alerts.

## Quick start (Windows)

1. Install Python 3 and X-Plane 12; for live telemetry, use the existing separately installed EHSI FlyWithLua bridge. No bridge ships in this candidate.
2. Keep an existing working installation intact. Extract the candidate into a **new** directory; close other EHSI instances.
3. From the candidate directory, run `Start_EHSI_v0.8.0.cmd`. If your simulator is elsewhere, pass `--xplane-root "C:\X-Plane 12"` using your actual path.
4. Choose a data mode. An existing desktop runtime can be reused; otherwise the browser fallback is available.
5. For offline evaluation, run `Start_EHSI_v0.8.0.cmd --demo --data-mode native --browser`.

Local HTTP 8768, telemetry UDP 49103, read-only X-Plane Web API 8086. See the [installation guide](docs/INSTALLATION.md) before using custom environments. Do not run multiple instances concurrently.

| Capability | Native | Hybrid |
|---|---|---|
| Eligible X-Plane airport/radio data, native weather, traffic | Yes | Yes |
| OpenAIP / Natural Earth local geographic layers | No | Where prepared and available |
| Sonny terrain / VSD terrain profile | Native DSF terrain unavailable | Where prepared and available |
| OPERA / NOAA SIGMET | No | Optional, network-dependent |

Unavailable layers are not proof of clear weather or terrain. See the [frozen allocation](Release_v0.8.0/Universal_GA_EHSI/FROZEN_DATA_SOURCE_ALLOCATION_v1.0.md) for boundaries and incomplete providers.

## Project status

The [recorded synthetic tests](Release_v0.8.0/SYNTHETIC_TEST_RESULTS.txt) pass core fixture checks; Windows/WebView, live simulator acceptance, raster terrain fixture and online feed verification are still pending. No public release should be published before acceptance and maintainer approval.

| Documentation | Purpose |
|---|---|
| [Changelog](CHANGELOG.md) | Milestone summaries |
| [Historical milestones](docs/HISTORY.md) | Immutable commit links and proposed tags |
| [Contributing](CONTRIBUTING.md) | Beta feedback and frozen scope |
| [Third-party notices](THIRD_PARTY_NOTICES.md) | Data, credentials and licence boundaries |
| [Release preparation](docs/RELEASE_PREPARATION.md) | Packaging, checklist and approval gates |
| [Repository audit](docs/REPOSITORY_AUDIT.md) | Ancestry, integrity and limitations |

The independently versioned Setup & Data Manager is intended to handle provisioning, data acquisition, API configuration and validation; its v0.1.0 Foundation Edition is not a published dependency of this beta.

[MIT licence](LICENSE) covers the project code and documentation, not third-party datasets or proprietary simulator assets.
