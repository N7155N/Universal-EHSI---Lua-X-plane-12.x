# Installation and data setup

The frozen candidate is portable and intended for Windows/X-Plane 12. It is not a complete new-user installer. Read the [original tester guide](../Release_v0.8.0/BETA_TESTER_GUIDE.md).

```powershell
cd .\Release_v0.8.0
.\Start_EHSI_v0.8.0.cmd --xplane-root "C:\X-Plane 12"
```

Substitute your own simulator path. The launcher's optional desktop setup needs internet and Edge WebView2. Browser-only demo: `Start_EHSI_v0.8.0.cmd --demo --data-mode native --browser`.

The default LAB location and developer drive paths are not universal. The optional installer accepts `--target` for an existing parent and a new target directory; its default is a developer-specific K: location. It stages the manifest-listed inner payload only (not the top-level guide). The optional self-test launcher expects a D: terrain runtime. Do not change these frozen scripts during housekeeping. Document overrides and validate a clean Windows setup before publication.

## Data and rollback

- Native: eligible local X-Plane data only, no external geographical databases or real-world weather; neutral basemap and native DSF terrain not implemented.
- Hybrid: prepare eligible OpenAIP, Natural Earth/GeoData and Sonny terrain independently. See tester guide for `--openaip`, `--gpkg`, `--geodata`; terrain runtime separately prepared. Never bundle downloaded third-party raw files.
- OPERA is optional; use local credentials and the existing OPERA runtime or the candidate's `Universal_GA_EHSI/Setup_OPERA_Runtime.cmd`. NOAA needs no key, but may be unavailable. Both are real-world feeds, not simulation truth.
- Close the beta and relaunch the previous working v0.7.9 installation. Existing shared housing/data preferences can persist; back them up before testing. No simulator-file reinstall is needed for an existing working bridge.

The [Setup & Data Manager](https://github.com/N7155N/Universal-GA-EHSI-Setup-Manager) follows its own version cycle; integration and provisioning are not yet validated.
