# Universal GA EHSI v0.7.2 — Resolution-Independent Typography (TEST)
Merged candidate from v0.7.1. Frozen v0.6.9 and terrain v0.7.1 remain independently recoverable.
- DPI-aware Canvas backing and existing 1920x2000 logical projection. Native-sized font surfaces and bounded allocation; resizes invalidate display backing only.
- Central semantic token registry, minimum CSS font sizes, mixed-style nav label runs, metric-aware collision and explicit text state. Separate stable/volatile metric LRU caches.
- Protected status boxes and explicit unsupported-size/fit gate. No new terrain elevation or airport frequency data.
- Separate 15-minute typography performance recorder; existing 10-second recording additionally reports typography and callback metrics.
- Existing WX/TERR mutual exclusion, read-only telemetry, database paths/ports, terrain grid and band calculations unchanged; terrain alerts disabled; vertical datum UNVERIFIED.
- Native host default now 800x835, provisional minimum 780x815 host units; actual 640 CSS display floor governs. Dedicated candidate profile and preferences; original versions not overwritten. The native minimum still needs Windows verification.
- Python syntax, JavaScript syntax, synthetic mock Canvas/DOM renderer tests and terrain synthetic grid tests passed in development. Browser executable unavailable on development host; actual WebView font fit/DPI, simulator endurance, production raster tests and performance remain to be measured on user's Windows installation. Not for real-world navigation.
