# Terrain datum evidence — v0.7.4

Status: **UNVERIFIED**. Neither HGT format nor horizontal EPSG:4326 proves the installed heights share the simulator's vertical reference. No automatic offset or alert is enabled.

References:
- Laminar Research, Moving the Plane: https://developer.x-plane.com/article/movingtheplane/ — simulator exposes calculated MSL elevation and AGL.
- Sonny source project: https://sonny.4lima.de/ — HGT model vertical resolution 1 m; verify exact downloaded country/version documentation, vertical datum and importer provenance locally. Do not infer EGM96 merely from HGT.

Run PowerShell from the payload directory:
```powershell
.\Terrain_Datum_Check.cmd --bridge "H:\X-Plane 12 LAB\Resources\plugins\FlyWithLua\Scripts\TelemetryBridge_AutoGate_v05_EHSI.lua"
```
Omit --bridge if absent. Optional `--points points.csv --out terrain_points.json` performs actual terrain point comparisons. CSV columns: lat,lon,reference_m,reference_source,reference_datum,sim_ground_m (optional). Obtain independently documented, collocated known ground elevation points, runway locations and mountain/valley points; record source edition and vertical datum, not arbitrary airport reference-point altitude. Simulator ground elevation should be measured from geometric elevation minus AGL at the same position, with verified metres and units. Compare actual terrain/bridge provenance and residuals, including sign, conversion, seams, high terrain and different source regions. Airport scenery can be flattened; do not infer a datum correction from such discrepancies. Audit opens SQLite and rasters read-only, writes a new explicit JSON report, and does not change any warning or database.

The existing bridge packet altitude is still treated as provisional MSL; the VSD uses it and grid elevations as a relative visual reference, with the warning visible. Local simulator and source verification are required before removing the warning.
