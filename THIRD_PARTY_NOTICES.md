# Third-party notices and release gate

The repository and beta payload include Frank Pannier's MIT licence (2026). Root and payload licence files are present. The MIT licence does not grant redistribution or API rights to third-party materials.

| Component | Handling |
|---|---|
| X-Plane / simulator-native and licensed navdata | User-supplied, eligible local use only; no raw navdata or simulator binaries included. |
| OpenAIP | Independently acquired data; verify applicable API, attribution and redistribution terms before packaging. |
| Natural Earth / GeoData | Independently acquired; record exact edition, provenance and attribution. |
| Sonny terrain | Independently acquired; record exact edition, provenance, datum and applicable licence/attribution. |
| EUMETNET OPERA / MeteoGate | Optional service; verify entitlement and permitted use; never ship keys or data caches. |
| NOAA SIGMET | Optional public feed; verify attribution and applicable source/service terms. |
| FlyWithLua, Python, WebView2, pywebview, numpy, Pillow, h5py, pyproj, keyring | Separate dependencies/runtimes. Record exact resolved versions, transitive licences and notices before bundling any component. |

No third-party redistribution rights are certified by this audit. Before publication, verify official terms for the exact data/provider versions and archive notices; do not distribute stock, purchased or restricted navdata, data caches, credentials, or external binaries without permission.

Report suspected credentials privately to the maintainer; never include keys, licence files containing credentials, private paths or raw licensed databases in issues. A heuristic scan is not a security guarantee.
