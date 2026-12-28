UNIVERSAL GA EHSI v0.7.3 — NATIVE / HYBRID SOURCE SELECTION
==========================================================
Based on the supplied v0.7.2 package. Extract to a NEW directory.
Close the previous EHSI first: same loopback HTTP 8768 and UDP 49103.
Run Start_EHSI_v0.7.3.cmd. First launch opens the data mode selector.
Choice saved separately at %LOCALAPPDATA%\UniversalGAEHSI_v073\data_mode.json.
To change it, close EHSI and run Choose_Data_Mode.cmd (or --choose-data-mode).
No X-Plane bridge, telemetry, databases, importers or existing EHSI files changed.
The previous WebView desktop runtime/profile and typography engine are reused.

Native: no external database access or terrain runtime requirement. Existing
native airport symbols; optional native radio chart data requires permission
confirmation. Live HSI/CDI etc continue on the existing telemetry regardless
of chart licence checkbox. Native basemap, airspace and terrain are explicitly
unavailable pending implementation; neutral background is labelled BASEMAP N/A.
There is no substitute external data in Native.

Hybrid: existing Natural Earth / indexed GeoData, OpenAIP airspace/VRP +
military airport enrichment, Sonny terrain worker and native airport symbols.
Native radio chart layer remains opt-in where permitted. If external data are
missing, availability is reported without silently using another provider.
Native terrain fallback, native airspace fallback, new native vector layers,
obstacle display and additional airport/navaid supplementation are still pending.
See FROZEN_DATA_SOURCE_ALLOCATION_v1.0.md for intended vs operational sources.
The existing terrain proximity display is unchanged, provisional, no alerts.

PowerShell:
  & .\Start_EHSI_v0.7.3.cmd
  & .\Start_EHSI_v0.7.3.cmd --choose-data-mode
  & .\Start_EHSI_v0.7.3.cmd --demo --browser --data-mode native
  & .\Start_EHSI_v0.7.3.cmd --demo --browser --data-mode hybrid
Explicit --data-mode overrides for one launch only. Add --allow-native-radio
only if licence permits that independent display. No change to simulator GPS.
Optional side-by-side installer: Install_Universal_GA_EHSI_v0.7.3.cmd.
Refuses to overwrite existing destination; default K:\Downloads\Universal_GA_EHSI_v0.7.3_Installed.

No new LAB/terrain endurance or display tests were performed per instruction.
Source/JS syntax and mode isolation reviewed; see SYNTHETIC_TEST_RESULTS.txt.
For rollback simply close v0.7.3 and start your unchanged v0.7.2.
Simulation only; not for real-world navigation.
