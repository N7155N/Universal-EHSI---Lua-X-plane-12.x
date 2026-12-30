UNIVERSAL GA EHSI v0.7.8 — TOLISS FMGS + OPERA WEATHER
====================================================
1. Extract into a NEW directory. Close earlier EHSI versions (HTTP 8768 / UDP 49103).
2. Start X-Plane LAB or LIVE with your existing EHSI Lua bridge.
3. Double-click Start_EHSI_v0.7.8.cmd in the extracted root.
   No installer or new Lua script is required. Existing mode and desktop preferences retained.
4. ToLiss A320: FMS should appear automatically after aircraft detection.
   NAV/HDG indication follows the verified FMA mapping. Waypoint and distance replace OBS/DME.
5. OPERA: open SETUP > Weather source and select OPERA (real world) in Hybrid mode.
   Close SETUP and press WX. Existing v0.7.7 saved MeteoGate key is used automatically
   from Windows Credential Manager. If needed, reopen v0.7.7 Research Lab to save key.
   Alternate: provide METEOGATE_API_KEY in your environment before launch (not in command URL).
   The existing v0.7.7 research runtime is reused without changes. If absent, run
   Universal_GA_EHSI\Setup_OPERA_Runtime.cmd once and restart EHSI.
   Native mode excludes OPERA. Default WX source is X-Plane each launch. No automatic fallback.
   To change data mode use Choose_Data_Mode.cmd.
6. OPERA shows REAL weather, not aircraft radar or X-Plane's simulated weather.
   30 s online checks (not a 30 s new observation guarantee), 5-320 NM, coverage limits,
   observation timestamp and age, stale over 15 min or retained after acquisition failure.
   Unknown coverage = grey hatch; undetect/known dry = transparent.
   CONV disabled in OPERA (can't infer convection from DBZH). Native CONV unchanged.
7. VSD, terrain, datum warning, typography, resize, all existing databases and bridge untouched.
   500x521 nominal window floor retained. Terrain datum remains unverified.
8. Tested against replay of the three live A320 captures, mock API/HTTP, fake Canvas/DOM,
   projection fixture and baseline tests. New integrated live Windows test still outstanding.
   No real-world navigation use. Rollback: close this and start unchanged v0.7.6 or lab v0.7.7.

Optional: Start_EHSI_v0.7.8.cmd --traffic-port 8086 (also controls FMGS Web API port).
Optional: side-by-side installer; normally unnecessary.
