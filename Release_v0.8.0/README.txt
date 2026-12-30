UNIVERSAL GA EHSI v0.8.0 — COMMUNITY BETA 1
========================================
1. Extract into a NEW folder, close earlier EHSI (HTTP 8768 / UDP 49103).
2. Start X-Plane with the existing EHSI Lua bridge. Double-click Start_EHSI_v0.8.0.cmd.
   No reinstall of simulator files, databases or bridge required.
3. Hybrid mode: SETUP > Weather source > OPERA, close SETUP, press WX.
   Existing v0.7.9 OPERA preference retained; choice remembered for Hybrid sessions.
   Native geographical mode keeps native WX and disallows all external weather.
   Existing v0.7.7 research or Opera078 runtime and saved key reused untouched.
4. Press CONV independently of WX (Hybrid mode only, default OFF).
   NOAA real-world published thunderstorm SIGMET polygons, including US CONV.
   No extra key. Amber dashed outlines, subtle fill; labels contain OBS/FCST,
   hazard and published vertical limits in feet (? = unknown). SETUP lists local
   candidate details, validity UTC and movement where supplied.
   SIGMET 0 NEAR means no matching polygon bounding box near the displayed map,
   NOT that the airspace is free of thunderstorms. SIGMET unavailable, partial,
   stale distinguished. On failure/expiry withheld; no invented symbols.
5. ARC and HSI always use Heading Up; orientation controls lock to HDG.
   MAP restores its previous Heading/North/Track Up selection, including after restart.
   ARC mode VSD: adaptive scale ordinarily starts at 0 ft; actual negative terrain,
   aircraft altitude or projected trend may extend below zero. At 30,000 ft with
   low terrain the scale is 0–40,000 ft. Immediate expand, shrink after 8 s.
   Datum warning remains; no terrain clearance alerts.
6. Existing ToLiss FMGS identification and waypoint readouts retained.
   Airbus course/CDI/heading bug and Zibo not added (unverified).
7. Optional runtime setup only if existing OPERA runtime absent:
   Universal_GA_EHSI\Setup_OPERA_Runtime.cmd (unchanged from 0.7.8).
   No new dependencies for NOAA. Internet required for external weather.
8. Read BETA_ACCEPTANCE.md and BETA_TESTER_GUIDE.md before reporting issues.
   Simulator use only.
   Rollback by closing and running v0.7.9 unchanged.
