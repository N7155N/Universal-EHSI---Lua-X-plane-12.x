# v0.7.6 — Native Weather Harmonisation (test build)

Baseline: GitHub v0.7.5-compact-display, commit 5950b278d0def377a3d0c3ffd698cce231eb6a72.
All 26 baseline payload hashes matched the manifest retrieved from that commit.

## WX
X-Plane 12.4 internal map-inspired colours from supplied screenshots, not the
onboard WXR palette. The nine bands below are **provisional display bins**, not
verified native thresholds, dBZ, rain rate, or aviation hazard levels. Official
RADR documentation describes a top-down precipitation ratio, not a map palette:
https://developer.x-plane.com/article/weather-radar-data/
The aircraft radar SDK is a different interface:
https://developer.x-plane.com/article/weather-radar-for-x-plane-12-3-1/

| RADR ratio p | RGB |
|---|---|
| 0 (observed) | transparent |
| 0 < p < 0.1 | #bce4ed |
| 0.1–<0.2 | #00e5ff |
| 0.2–<0.3 | #6495ed |
| 0.3–<0.4 | #1000f5 |
| 0.4–<0.5 | #00ed00 |
| 0.5–<0.6 | #55a500 |
| 0.6–<0.7 | #347c00 |
| 0.7–<0.8 | #fff000 |
| 0.8–1.0 | #ffcc00 |

Bins are applied after existing coherent-scan reconstruction and smoothing;
no new interpolation or acquisition. No colour blending between bins; nearest
texture sampling; existing opacity (85% default) and night brightness filter
remain. Nonzero trace weather is visible. Dry remains transparent, unobserved
grey/hatch independent of opacity. New cache key excludes v0.7.5 images.
The SETUP weather legend explicitly identifies the provisional classification.

## CONV
Existing independent CONV button and small outlined amber CONV? symbols,
with no additional raster fill. Requires WX layer. Existing RADR heuristic
unchanged; no actual thunderstorm or lightning classification. Symbols are
withheld once their own source age reaches 85 s or WX is stale.

## Stale investigation
RADR snapshot packet age >10 s, missing data, sparse/extent-rejected candidate,
20 s timeout, or unrelated telemetry loss can leave the last raster retained.
Samples older than 85 s are excluded at reconstruction; retained frame expiry
uses oldest included sample + 120 s, not last HTTP poll. Cached images are
always marked stale (the pre-existing conservative age floor is retained).
These are possible causes, not a diagnosis of the screenshot. Setup now
retains the last candidate outcome despite status refreshes, distinguishes
cache/telemetry/expired samples, shows packet age and candidate band counts,
and avoids spreading a very large point array into Math.min/Math.max.
Packet age and band counts are candidate diagnostics, not necessarily the
retained displayed image. Acquisition, coverage guards, startup scan rates,
30 s nominal regional refresh and existing shorter retry interval unchanged.

## LAB verification before calibration
1. Close earlier EHSI; launch v0.7.6. Enable WX; use MAP, North up, same range
   and centre as X-Plane's map. Set opacity 100% temporarily for comparison.
2. Take matched screenshots while simulator conditions are stable. In SETUP
   record packet age, candidate coverage/outcome, raw max, oldest age and
   band counts. Compare only observed fresh cells, not unknown/stale areas.
3. For exact numeric band calibration, obtain paired spatially matched RADR
   samples and native map colour classification across multiple precipitation
   settings; aggregate screenshots and raw maxima alone are insufficient.
4. Toggle CONV separately; no change to WX raster. Verify no symbol after
   expiry and retained WX visibly marked stale. Record repeated rejections.
5. Compare day/night; test ARC/VSD, compact resize, both geographical modes.
   Do not change bridge or data allocation. Native terrain remains unavailable,
   Hybrid datum remains unverified. No alerts or real-world navigation.

Static/fixture tests only; Windows/WebView, live X-Plane and native ramp
calibration pending. MIT licence unchanged.
