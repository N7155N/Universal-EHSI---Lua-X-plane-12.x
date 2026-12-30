# v0.8.0 Community Beta 1 acceptance checklist
This is the candidate for public testing; simulator only. Public release/package publication needs the user's approval after the short live acceptance flight.
- [ ] Launch in LAB with v0.7.9 closed. No bridge changes or port collisions.
- [ ] GA aircraft NAV/GPS, ToLiss A320 FMS NAV and HDG, waypoint distance.
- [ ] Select OPERA, restart, verify preference persists; compare native mode excludes OPERA and NOAA.
- [ ] CONV on with WX off, then native WX and OPERA selected in Hybrid. Expect 0 near in areas with no matching advisories; verify status independently. Locate a known active TS/CONV polygon without implying real-world routing guidance.
- [ ] Confirm OBS/FCST, unknown altitude displayed ?, expiry, and loss of network status without old geometry appearing current.
- [ ] ARC VSD near sea level, moderate altitude and high cruise (~30,000 ft), scale ordinarily 0–40,000 ft at cruise, no fictitious -20,000 ft. Actual negative terrain and datum warning remain.
- [ ] Test compact resize, DAY/NIGHT, traffic, terrain and orientation. For MAP North Up and Track Up, select ARC and confirm actual heading-up rotation, locked HDG button and SETUP selector; return to MAP and confirm preference. Repeat via HSI and restart directly in ARC; VSD ground track may differ from heading.
- [ ] 30-minute flight, restart and source checks, no simulator performance degradation or crashes. Report screenshot, aircraft, range, source, data mode and sequence; no API keys in logs.
- [ ] Review documentation, data attribution, user feedback and rollback before publishing a labelled public beta.
