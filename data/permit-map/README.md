# Kansas permit map: data contract (gcw-permit-map-v1)

[R3 claude-opus-5-5 2026-12-20] Data by Claude. UI to be built separately (ChatGPT). The UI reads these files and never edits them.

## Files

| File | What it is |
|---|---|
| `permits.geojson` | One point per permit, decision, signed agreement or interconnection request. `metadata` holds counts, status and type labels, precision labels and attribution. |
| `routes.geojson` | Lines and areas for analysis segments (not pins): traced gen-tie and KCC routes, the KCC 660 ft allowance, CUP land and Ford County permit areas. Each feature states its `kind`, `segment_id`, `accuracy` and `source`. Optional layer, off by default. |
| `segments.json` | Analysis segments: each GCW project split into SITE, COL, TIE, POI, ROAD, WATER, MONEY. Each segment lists its worksheet codes, its GCW findings and its pins. |
| `sections.json` | The review framework's sections (S01–S20) and question codes, read from `projects/worksheet.js`. |
| `sources/` | Inputs. `eia860m-ks.csv` comes from EIA's monthly generator file, downloaded by hand (eia.gov refuses scripted downloads); refresh by saving the new month into Dropbox `energy projects` and re-running the extract. `uswtdb-ks-projects.csv` is refreshed by `python -B scripts/fetch_uswtdb.py` (network). Edit these, then run `python -B scripts/permit_map.py`. `ford-county-cup.geojson` is refreshed by `python -B scripts/fetch_ford_gis.py` (network). Never hand-edit the outputs. |

`scripts/update_site.py` rebuilds them; `tests/test_permit_map.py` fails if an output is stale or a row breaks a rule.

## Identifiers (stable; safe for links)

- Pin: `properties.id`, e.g. `ford-ZC2025-05`, `T-county`, `kcc-24-GBEE-790-STG`, `spp-GEN-2023-015`. Link form: `#pin/<id>`.
- Segment: `<project>.<segment>`, e.g. `T.TIE`. Pins without a GCW project carry the bare segment (`POI`). A line split into parts adds a part number: `X.TIE.1` (Meade–Dodge City), `X.TIE.2` (Bucklin–Dodge City), `X.TIE.3` (HVDC main line).
- Section: `S01`–`S20`; question codes such as `C13`, `E01`, `A02` (same codes as GCW findings, e.g. finding `T-C02`).
- Finding links: `../projects/#<finding id>`.

## Pin properties the UI must show

- Popup header: `title`, `status_label`, `status_date`, `authority`, `docket`.
- Project line: `project_name` and `segment_id`, or "No GCW project linked". Show `candidate_projects[].basis` as an unverified lead, never as a link.
- Location line: `location_label` and `location_basis`. **County and town pins (`location_precision: "county"` or `"town"`) must look different** (hollow marker or dashed ring) and say "county, exact site not mapped". `line_endpoint` pins mark one end of a line, not the generator.
- Evidence line: `evidence` and `as_of`.
- `sources[]` as links; `notes` as plain text. Text is data: render with `textContent`, never `innerHTML`.

## County fields

- `counties`: the Kansas counties the source names, as plain names (`["Ford"]`). It is empty when the source names no Kansas county, for example only a town. It is not worked out from the pin's position.
- `county_text`: the source's own wording when it differs from `counties` (for example `Beaumont SE Butler Cnty`), otherwise `null`.
- The SPP queue column is "Nearest Town or County". A bare name there that is also a Kansas county name (for example `Ellis` or `Harper`) is read as the county, although the source may mean the town. `county_text` is `null` for these rows.
- `sources/county-exceptions.csv` lists the pins whose point lies outside every county their source names, with the county the point lies in and the reason. A connection point can be in the next county. The test compares every pin that has a county and fails on a mismatch that is not listed. The monthly refresh runs the same test, so a new mismatch stops that refresh until the pin is checked against its source and then corrected or added to the list.

## What the tests do not show

The tests check that ids, dates, links and geometry are well formed and that the outputs match their input files. They do not open a link or compare a value with the original record.

## Layers and filters

- `layer`: `permit` (decision or signed agreement) on by default; `request` (study, pending, under review, not yet identified) off by default, toggle on.
- Filters: `status`, `type`, `project_id`, `segment`, county, `technology`, capacity range, section code.
- Many pins share a point (same substation or county). Cluster and spiderfy; never offset pins by guesswork.
- Colors by `status` (keep the GRRR traffic-map look: simple pins, cluster counts, side list that follows the map view). Provide a list view of the same filtered pins for phone and screen-reader users.

## Rules the UI must keep

1. No pin is moved, merged or linked to a project by the UI.
2. Show `metadata.as_of`, `metadata.spp_queue_as_of`, `metadata.wind_as_of` and `metadata.eia_month` on the map.
3. Show `metadata.attribution` on the map (OpenStreetMap ODbL; Census; SPP).
4. Base tiles: any tile service whose terms allow this use, with its attribution.
5. No analytics, no form, no request is sent from the map.

## What is not in the data yet

- Gen-tie routes outside Thresher. Kansas siting permits (K.S.A. 66-1,177 and 66-1,178) apply only to an electric public utility's lines of 230 kV or more and at least 5 miles. A merchant generator's tie line is usually permitted through the county permit and private easements, so its route sits in county exhibits, not a KCC docket. Thresher's four gen-tie legs (about 27 miles, Gray County to the Meade line) are traced from the applicant's June 2026 maps; accuracy is stated per feature.
- `metadata.unlocated_spp`: queue rows whose substation could not be matched; they are listed, not mapped.
