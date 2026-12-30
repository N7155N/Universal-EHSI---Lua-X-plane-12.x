UNIVERSAL GA EHSI v0.7.6 — NATIVE WEATHER HARMONISATION TEST BUILD
====================================================================
Extract into a NEW directory. Close v0.7.5 first (HTTP 8768 / UDP 49103).
Double-click Start_EHSI_v0.7.6.cmd. Existing data-mode preference, simulator
bridge, local databases, ports and desktop runtime remain unchanged.

RESIZE: drag any outer edge or corner of the frameless desktop instrument.
The host's former ~800-pixel drag floor is now 500 x 521 nominal logical
pixels, scaled for monitor DPI. Canvas readability floor is 400 CSS pixels;
compact typography below 640 CSS pixels reduces optional label density and
font floors without suppressing core status or datum warnings. Original
full-size font floors remain. Actual Windows DPI/edge dragging needs LAB
confirmation; framed mode may need extra space for its title bar.
If the explicit readability gate appears, enlarge the instrument slightly.

ARC: VSD enabled by default. SETUP > Vertical situation display:
toggle, select TRK or HDG, corridor half-width. Slightly larger ARC,
clearer VSD text, horizontal grid lines, continuous step-filled terrain,
and clipped course graphics above the VSD. Terrain maxima and unknown
coverage unchanged. VSD independent of WX/TERR horizontal map toggle.

WX: nine discrete X-Plane map-style colour bands; PROVISIONAL linear RADR
ratio thresholds, not calibrated to the native map. 85% opacity adjustable.
CONV? independent outline symbols only; expired or stale symbols withheld.
SETUP shows last candidate outcome, packet age and provisional band counts.
Unobserved cells get a distinct grey hatch independently of WX opacity.
Outside the retained raster and no-scan conditions are grey. Observed dry
cells remain transparent. WX PARTIAL SCAN / WX NO SCAN / WX STALE are
explicit. Old weather texture cache is not read; live acquisition, scan
geometry, interpolation, age and coverage acceptance unchanged. See v0.7.6 release notes for
provisional thresholds, stale investigation and LAB calibration checklist.

Hybrid uses Sonny terrain, up to experimental 160 NM; Native terrain still
unavailable. Datum remains UNVERIFIED; no terrain alerts. See local
Terrain_Datum_Validation_v0.7.4.md for evidence collection.

Synthetic tests passed; no actual Windows/WebView, actual X-Plane or local
database validation. See SYNTHETIC_TEST_RESULTS.txt. Simulation only.
Rollback: close this build and run the unchanged v0.7.5.
