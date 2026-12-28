UNIVERSAL GA EHSI v0.7.4 — VERTICAL TERRAIN & WEATHER TEST BUILD
================================================================
Extract into a NEW directory. Close v0.7.3 first (HTTP 8768 / UDP 49103).
Double-click Start_EHSI_v0.7.4.cmd. Existing data-mode choice is retained;
Choose_Data_Mode.cmd reopens the selector. Existing simulator bridge, local
databases, ports and desktop runtime remain unchanged.

ARC: VSD is enabled by default. SETUP > Vertical situation display: toggle
VSD, select TRK (default) or HDG, and corridor half-width (0.5 NM default).
NAV profile disabled because reliable route geometry is not implemented.
The VSD uses existing Sonny max-grid terrain in Hybrid and is independent
of the WX / TERR map overlay toggle. The ARC returns to its original geometry
when VSD is disabled. Native mode has no terrain provider yet.
Terrain/altitude datum remains UNVERIFIED; no terrain alerts or clearance
claims. A cyan trend is a 90-second constant VS/GS extrapolation in live TRK
only; dotted level reference is not guidance. Unknown profile bins hatched.
160 NM added experimentally (MAX81), ranges above 160 remain unavailable.
Weather opacity defaults to 85% (SETUP adjustable), night presentation dimmed;
same weather acquisition, thresholds, interpolation and age/coverage rules.

Datum audit: in Universal_GA_EHSI run Terrain_Datum_Check.cmd. See
Terrain_Datum_Validation_v0.7.4.md for optional bridge and reference points.
The audit never changes simulator data or certifies vertical datum.

Simulation only. Static, synthetic JS and in-memory terrain tests performed;
actual local source checks, GeoTIFF fixture in this environment, Windows /
WebView and X-Plane operation remain outstanding. See SYNTHETIC_TEST_RESULTS.
Rollback: close this build and start the unchanged v0.7.3.
