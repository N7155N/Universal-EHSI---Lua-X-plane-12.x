# v0.7.3 — source-mode integration
- First launch dark Native / Hybrid selector; stored user preference isolated from existing v0.7.2 profile.
- Data mode and actual layer availability shown in Setup, performance report metadata.
- Native does not instantiate external geography, OpenAIP or Sonny worker. Unavailable basemap is neutral and marked BASEMAP N/A. Unsupported AIR/VRP/TERR disabled.
- Hybrid preserves existing data adapters, native airport deduplication and OpenAIP military classification; handles missing external datasets without silent substitutions.
- Explicit native radio chart permission checkbox; live guidance remains untouched. No broader redistribution or reuse rights implied.
- Frozen allocation documented, not all target providers implemented. Native cartography/terrain/airspace and external airport/navaid fallback, obstacles, surface features, IFR chart procedures remain unfinished.
- No changes to telemetry, weather acquisition, traffic, terrain worker, typography tokens or native desktop host. Existing ports and alert prohibition remain.
