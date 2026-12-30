# Community Beta 1 — tester guide
## Installation and prerequisites
This portable package is an update to the existing EHSI ecosystem, not a complete clean-machine installer. Windows, X-Plane 12 and Python 3 are required. For live instruments, use the established EHSI FlyWithLua telemetry bridge (TelemetryBridge_AutoGate_v05_EHSI.lua), installed separately. No bridge is included or modified by this ZIP. The local HTTP server uses port 8768, bridge UDP uses 49103, and read-only X-Plane Web API uses 8086. Close any old EHSI instance.
- Extract ZIP to a new folder; launch Start_EHSI_v0.8.0.cmd. Existing DesktopRuntime is reused; if unavailable the app falls back to browser. Optional --setup-desktop installs the desktop host into an isolated runtime, requiring internet and Edge WebView2.
- The default X-Plane root is H:\X-Plane 12 LAB. Supply your own location via e.g. Start_EHSI_v0.8.0.cmd --xplane-root "C:\X-Plane 12". Choose Native or Hybrid on first launch; Choose_Data_Mode.cmd reopens selection.
- Native mode uses eligible local X-Plane data only, with neutral basemap and native DSF terrain unavailable. Hybrid requires separately prepared OpenAIP, Natural Earth / GeoData and Sonny local data; default paths reflect the development machine. Use --openaip, --gpkg, --geodata for alternative local files. The terrain runtime/data must be prepared separately. No third-party raw dataset or licensed navdata is bundled.
- OPERA real-world weather in Hybrid requires an existing/configured MeteoGate credential and optional OPERA runtime (Setup_OPERA_Runtime.cmd). NOAA thunderstorm SIGMET does not need a key. Both are real-world, not necessarily the same as simulator-generated weather. No real flight use.
- Offline rendering can be tested with Start_EHSI_v0.8.0.cmd --demo --data-mode native --browser.
## Feedback
Report the aircraft/version, X-Plane version, Windows version, Native/Hybrid, MAP/ARC/HSI, orientation, range, WX source, status, screenshot and reproducible sequence. Do not share API keys, credentials, private paths or raw licensed databases.
Known limits: incomplete native layers; terrain datum unverified, no clearance alerts; provisional WX display bands; some data unavailable or stale; ToLiss-specific verified readouts only, no claim of generic FMS course/CDI support; no Zibo-specific adapter. SIGMET polygons only for published thunderstorm advisories, not thunderstorm detection. See BETA_ACCEPTANCE.md.
## Rollback
Close beta and launch existing v0.7.9; simulator files unchanged. Existing shared housing and data preferences remain.
