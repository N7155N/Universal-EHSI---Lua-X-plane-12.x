# Universal GA EHSI — frozen data source allocation v1.0 (28 December 2026)
Two first-launch operating modes, Native and Hybrid. One projection, one renderer, existing logical layers and typography. Native must not access any external geographical database. Hybrid uses source-specific primary and eligible fallback providers. No duplicate display, no substitution of unknown coverage with clear terrain. Licence eligibility is required for native chart use.

| Category | Primary | Supplementary/fallback | v0.7.3 implementation status |
|---|---|---|---|
| Airport / heliport / runway | X-Plane | OpenAIP | Existing airport symbol/longest runway representation; OpenAIP military classification enrichment in Hybrid only; general facility fallback not implemented |
| Taxiway / apron | X-Plane | None | Not a rendered layer in supplied baseline |
| Radio navaids / LOC / ILS | X-Plane | OpenAIP | Existing native overlay; explicit permission required; OpenAIP fallback not implemented |
| IFR waypoints / airways / procedures | X-Plane | None | Not decoded/rendered in supplied baseline; live guidance remains telemetry |
| VFR reporting points | OpenAIP | None | Existing Hybrid overlay; unavailable in Native |
| Airspace / restricted / danger | OpenAIP | X-Plane | Existing Hybrid overlay; native fallback not implemented |
| Obstacles | OpenAIP | None | Not rendered by supplied baseline |
| Coastline / land / water / roads / rail / settlements / boundaries | Natural Earth | None | Existing Hybrid GeoData / Natural Earth; Native neutral basemap; native vector renderer not implemented |
| Terrain | Sonny | X-Plane | Existing Hybrid Sonny worker and MAX pyramids; native DSF fallback not enabled, because storage orientation/datum not verified |
| Wx / traffic | X-Plane telemetry | None | Existing unchanged |

Native data availability cannot be inferred from file presence. This adaptation implements the choice and enforces mode boundaries; it does not claim the unimplemented providers are operational. Native terrain and native cartographic geometry are explicitly unavailable; Native mode continues to show eligible airport/radio symbols and live instruments against neutral background. No hidden external fallbacks. Hybrid preserves existing layers when available. Existing local data licences must permit use; the checkbox does not grant rights.
