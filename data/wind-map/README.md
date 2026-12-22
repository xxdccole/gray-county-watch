# Kansas wind and solar map data (`gcw-ks-wind-v1`, `gcw-ks-solar-v1`) [R3 claude-opus-5-5 2026-12-22]

Page: `projects/wind-map.html` (Leaflet 1.9.4 vendored in `js/vendor/leaflet`, Esri World Imagery tiles).

| File | What |
|---|---|
| `sources/uswtdb-ks-turbines.csv` | Kansas turbines from the U.S. Wind Turbine Database (USGS) |
| `sources/faa-ks-wind.csv` | Kansas rows of the FAA wind turbine study file (FWS-hosted monthly workbook) |
| `sources/SOURCES.json` | Source URLs and the as-of date used for expiry status |
| `ks-wind.geojson` | Open data: one point per structure with project, kind, status, FAA study number, height, grouping rule; `projects` lists each group |
| `sources/uspvdb-ks.geojson` | Kansas solar array outlines from the USGS Large-Scale Solar PV Database |
| `ks-solar.geojson` / `ks-solar.js` | Solar and storage layer (`window.KS_SOLAR`): USPVDB outlines, EIA-860M plants not in USPVDB, county permit records (Thresher Solar, Boot Hill), SPP requests at their grid connection point; built by `scripts/solar_map.py` |
| `ks-assets.geojson` / `ks-assets.js` | Grain Belt Express Phase 1 HVDC main line (traced from the DOE final EIS overview map by `scripts/trace_gbe_hvdc.py`, about +/- 1 km), Grain Belt Express Meade-Dodge City AC collector routes (KCC current, Sept 2024, 660 ft allowance), county permit areas, EIA plants of every fuel, KCC line siting ends, SPP grid connection requests of every fuel at their connection point; built by `scripts/asset_map.py` |
| `ks-context.geojson` / `ks-context.js` | Context overlays, not projects: HIFLD transmission 115 kV and up, OSM substations, FAA airports (private-use by identifier only), military training routes, special use airspace, KU Kansas Energy Transition Atlas county wind/solar rules with GCW notes (`sources/county-rules-gcw.json`), Tallgrass Heartland area, lesser prairie-chicken range, USGS whooping crane corridor; fetched by `scripts/fetch_context_layers.py`, built by `scripts/context_map.py` |
| `ks-wind.js` | Compact copy the page loads (`window.KS_WIND`; `pts` = `[lon, lat, project index, kind, status, ASN, height ft, detail, grouping]`) |

Refresh: `python scripts/fetch_wind_sources.py --faa-url <new month's zip>` then `python scripts/wind_map.py` `python scripts/solar_map.py` and `python scripts/asset_map.py` (also run by `scripts/update_site.py`). Grouping rules are in the header of `scripts/wind_map.py`.

Status codes: `op` operating (USGS), `bf` built per FAA but not yet in USGS, `ap` FAA no-hazard and unexpired, not built, `ex` FAA determination expired and not recorded as built, `pr` FAA study under way.

Page model: every record names its project; the page groups records by a normalised project name (drops LLC, Inc, Farm, Project, a trailing "Wind") so EIA, FAA, USGS and county records for one project share a layer. Each project has sublayers (turbines by status, met towers, outline, array outline, permit land, routes, grid request, plant location).
