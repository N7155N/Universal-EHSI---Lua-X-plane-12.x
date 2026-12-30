# Universal GA EHSI v0.7.7 — Research Lab
**Standalone diagnostic prototype; no change to v0.7.6 or Lua.** Not an operational instrument; simulation research only. Two independent tabs: external radar and X-Plane FMS dataref discovery.

## Start (Windows)
1. Extract to a fresh directory (e.g. K:\Downloads\Universal_GA_EHSI_v0.7.7).
2. Double-click `Start_EHSI_v0.7.7.cmd`. Approve the first-run creation of an isolated Python venv. Python 3.12 x64 with Tcl/Tk is recommended (3.12 tested); Internet required for dependency installation. No administrator access. Existing desktop runtime is not reused or changed.
3. Enter optional MeteoGate key in the masked field. Anonymous access also works (verified). Click **Remember locally** only if desired (Windows Credential Manager); **Load saved key** retrieves it. **Forget key** removes it. Alternatively use the session-only field or METEOGATE_API_KEY environment variable. Never put a key in the repository or report.
4. Click **Fetch latest**, then choose 5–320 NM, coordinates, or click within the radar circle to recenter. **Cached** loads a previously validated file without Internet; **Open ODIM** imports a local supported composite. No external base map or geography overlays in this diagnostic viewer. Aircraft position can be read from Web API independently.
5. Enable **Auto check (30 s)** only if desired. New observations normally arrive every five minutes, with publication delay; unchanged timestamps reuse cached data. Stale >15 minutes, missing data hatched, undetect separately distinguished. The actual observation clock is not the download clock. Local files are labelled as local; retained cache on failures is labelled.
6. Export WX diagnostics for comparison.

## FMS inspection
Start X-Plane 12 LAB and load an aircraft. Keep the default local Web API port 8086 (or enter your specified port). No plugin or Lua installation. The inspector uses GET only, enumerates registered references with pagination, and captures values from selected rows. Native standard navigation candidates plus entire AirbusFBW/ and laminar/B738/ namespaces are included; not every custom reference is navigation-related.
- ToLiss / AirbusFBW: filter AirbusFBW/ then search FMA, LAT, NAV, FMGS, waypoint etc.
- Zibo: filter laminar/B738/ then search LNAV, FMS, FMC, VORLOC etc.
- Native: filter sim/cockpit2/ or gpss, hsi, gps etc.
- Select relevant rows (Ctrl/Shift; at most 120 per capture). Label actual cockpit state, e.g. NAV ACTIVE, HDG SELECTED, LOC ARMED, LOC CAPTURED, APP NAV, LNAV ACTIVE, VOR/LOC ACTIVE, DISCONTINUITY, FD/AP OFF. Capture again after each cockpit state change. Select relevant identifiers and distance/deviation fields as well as mode fields. Do not assume a numeric value represents a specific mode without cockpit corroboration. Re-discover after aircraft or simulator restart; custom namespaces may remain registered even after changing aircraft. Snapshots include per-reference timestamps, errors, raw data types, and decoded text where applicable. For export the JSON includes inventory and snapshots; CSV contains individual observations. No arbitrary custom enums validated; no FMS path drawing or integration.
- To identify captain versus first officer sources, repeat captures with contrasting on-side settings. Keep GA EHSI behaviour unchanged.

## Source and licensing
- OPERA ORD documentation: https://eumetnet.github.io/openradardata-documentation/2-ORD-API-discovering-and-accessing-data/
- OPERA data access: https://www.eumetnet.eu/data-access/ (CC BY 4.0; metadata governs data).
- MeteoGate keys: https://devportal.meteogate.eu/ — header only, only to api.meteogate.eu; public S3 download without key.
- CIRRUS: https://www.eumetnet.eu/wp-content/uploads/2024/06/OPERA5_Report_Cirrus-vs-Odyssey_Ed-2.0.pdf
- ODIM spec: https://eumetnet.eu/wp-content/uploads/2021/07/ODIM_H5_v2.4.pdf
- X-Plane Web API: https://developer.x-plane.com/article/x-plane-web-api/
Original code MIT. Radar data credited to EUMETNET OPERA / Meteo France, CC BY 4.0 https://creativecommons.org/licenses/by/4.0/. Modified projection and display palette; not endorsed by data providers. Raw radar files not distributed in package. Live test result is a dated measurement, not a forecast.
ODIM HDF5 is the verified automatic path; GeoTIFF/COG is deferred (not needed for the ~3 MB composite). Strict scope: OPERA composite MAX/DBZH, verify CRS/corners/dimensions, scale raw values, check timestamp; nearest-neighbour resampling into a local azimuthal-equidistant north-up range circle. Nine illustrative dBZ display bins (not native X-Plane threshold mapping, operational hazard colours, or rain-rate conversion). No convection inference, external WX/FMS integration, or writes to X-Plane.

## Runtime and rollback
Cache and venv under %LOCALAPPDATA%\UniversalGAEHSI\Research077. Six recent downloaded files retained; other EHSI directories untouched. Close lab and keep using v0.7.6. The lab does not bind EHSI UDP/HTTP ports. Remove this extracted folder to uninstall the program, optionally forget the key and remove Research077 to delete its own runtime/cache. No EXE bundled; launcher + reproducible pinned dependencies supplied.

## Validation
`Start_EHSI_v0.7.7.cmd --self-test` runs fixture tests once installed. See VALIDATION.md and LIVE_TEST_METRICS.json.
