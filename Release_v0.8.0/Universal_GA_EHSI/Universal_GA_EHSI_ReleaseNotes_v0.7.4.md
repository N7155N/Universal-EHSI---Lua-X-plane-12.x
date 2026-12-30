# Universal GA EHSI v0.7.4 — Vertical Terrain & Weather Enhancement

- ARC VSD below compact horizontal chart; independent SETUP switch restores original ARC. Current track/true heading, ±0.25/0.5/1 NM conservative grid segment envelope. NAV disabled pending trustworthy route geometry. Grid maxima and incomplete-coverage hatching, auto altitude scale, level reference and 90-second TRK trend. This is a database profile, not a radar sensor or predicted clearance. Rectangular segment envelopes intentionally include extra cells.
- VSD shares existing buffered terrain grid and worker, preserves source selection and can operate below a WX plan view. No additional runtime or port, no new full-size backing surface. Existing WX/TERR map overlay exclusivity remains.
- 160 NM experimental MAX81; 320+ unavailable. Range/source/altitude/read failures differentiated. Existing max-grid geometry remains geographically anchored, no data writes.
- Datum remains unverified. Read-only local evidence utility gathers DB metadata, optional installed bridge lines and independent point residuals; no automatic approval or geoid conversion.
- Weather default opacity 85%; night display filter; existing source intensities, acquisition, scan freshness and colour thresholds unchanged.
- Existing typography tokens, bridge, telemetry protocol, traffic, native/hybrid source allocation and database files unchanged. Existing saved mode preference is reused intentionally.
- No actual simulator/Windows validation. Verify display at minimum supported size, live flight, coverage, 160 NM runtime performance and altitude references before any wider release.
