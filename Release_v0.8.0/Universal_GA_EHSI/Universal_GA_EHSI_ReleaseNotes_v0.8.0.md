# v0.8.0 — Community Beta 1
Base: v0.7.9 (49b32330b568f135dd9473dd8ca5334ad7efcf7e).
- ARC is a forward heading-relative sector; North/Track Up are not available there.
- HSI retains Heading Up. Both bezel and SETUP orientation controls are locked and show HDG in these modes.
- MAP retains Heading, North and Track Up (existing fallback if track unavailable). MAP preference persists in the existing housing settings and is never overwritten by the ARC/HSI lock.
- Every existing layer uses the same effective camera rotation. VSD still defaults to ground track and retains the optional true-heading setting.
- OPERA saved source preference key unchanged, as are the weather acquisition, SIGMET, terrain, ToLiss adapter, telemetry bridge interface, ports, native/hybrid allocation and typography.
- Static and fixture tests, including simulated restart; Windows/X-Plane live acceptance outstanding. Simulator only.
