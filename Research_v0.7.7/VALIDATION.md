# Validation — 30 December 2026
Linux Python 3.12 / numpy 2.3.5 / h5py 3.16.0 / pyproj 3.8.0 / Pillow 13.0.0.

- Python compilation PASS. Four automated unit/fixture tests PASS: real ODIM shape/gain/offset/corner checks; no coverage/dry/echo classification; provisional band boundaries; strict download URL, header isolation, cache reuse and retained cache failure; localhost mock X-Plane GET-only discovery and raw value capture/JSON/CSV.
- Live anonymous MeteoGate query + S3 download + actual OPERA CIRRUS HDF5 parse PASS. 08:05 UTC 2026-12-30, 4400×3800 at 1 km, 2,967,347 bytes. Total 5.54 s (query 2.30 s, download 2.69 s, decode 0.54 s), repeated unchanged metadata check 1.62 s, no re-download or decode. Local in-memory cache lookup 0.1 ms, not a cold disk decode measurement. London 80 NM reprojection 144 ms and 100% coverage; 5–320 NM ranges 143–160 ms (97.42% observed at 320 NM). First earlier measurement 7.03 s, 178 ms at 80 NM. These are the execution host's timings, not guaranteed Windows performance. Render time excludes Tk draw.
- No actual simulator access, no actual ToLiss/Zibo validation, no actual Windows GUI or Credential Manager test, no calibration against aircraft or X-Plane native colour legend. No real weather alignment guarantee with simulator. No GUI screen capture in the headless execution environment.
- Weather tests use public anonymous data; API key authentication not tested with the user's key.
- v0.7.6 unchanged; standalone branch carries only Research_v0.7.7 addition.
