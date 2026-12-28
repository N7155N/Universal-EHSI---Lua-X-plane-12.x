# Universal GA EHSI — X-Plane 12

External read-only EHSI for flight simulation. **v0.7.4 test build** adds an ARC VSD, independent of plan terrain and weather layers. Hybrid uses existing Sonny maxima, Native has no terrain provider yet. No simulator writes or terrain alerts. 

Run `Start_EHSI_v0.7.4.cmd` after extracting to a new folder and closing earlier EHSI. Select ARC; VSD enabled by default. SETUP controls VSD, direction, corridor and WX opacity. See [README.txt](README.txt), [release notes](Universal_GA_EHSI/Universal_GA_EHSI_ReleaseNotes_v0.7.4.md), [local datum audit](Universal_GA_EHSI/Terrain_Datum_Validation_v0.7.4.md) and [test results](SYNTHETIC_TEST_RESULTS.txt).

Existing data mode, source allocation, bridge, runtime and ports retained. The vertical datum is still unverified. Native terrain, Native fallback and NAV route profile remain unimplemented. 160 NM is experimental. No actual Windows or simulator testing yet.

Simulation only; not for real-world navigation. [MIT licence](LICENSE) applies to original code; third-party datasets retain their respective terms.
