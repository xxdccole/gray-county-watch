# Shared public-source intake pilot (GCW / GRRR)

**Status: draft; isolated pilot deployment owner-reported; no live access claim.** This is the proposed single collection path for KDOT publications that neither existing project refreshes. It is isolated from the existing county minutes, Facebook, budget monitor and GRRR crash pipeline. It does not publish to either site, infer county-maintained mileage, allocate expenditures, or ingest Ashley's intake or other nonpublic content. GRRR issue #50 remains deferred. Coordinate source IDs with GRRR's public source catalog PR #49 before publishing any approved data.

## Source inventory and boundary

| Source | Official URL / identification | Intended use |
| --- | --- | --- |
| Local Projects index | [KDOT Local Projects](https://www.ksdot.gov/about/our-organization/divisions/engineering-and-design/local-projects) | Discover annual county engineer report links; format validation only |
| 2024 county engineer report | [2024 report](https://www.ksdot.gov/home/showpublisheddocument/1603/638991559088170000) | Preserve source; independently confirm report year, Gray County row, ownership and mileage scope |
| Mileage & Travel index | [KDOT Mileage and Travel Data](https://www.ksdot.gov/about/our-organization/divisions/planning-and-development/traffic-data-reports/mileage-and-travel-in-kansas) | Discover annual agency releases |
| 2024 rural non-state mileage report | [KDOT rural road report](https://www.ksdot.gov/home/showpublisheddocument/9318/638944295972930000) | Preserve mileage evidence, not automatically a maintenance denominator |

Indexed KDOT evidence identifies 1,187.622 miles of non-state rural non-corporate road in Gray County in 2024, versus 1,320.264 miles of all roads from KDOT's [total mileage report](https://www.ksdot.gov/home/showpublisheddocument/9286/638944294389570000). The numbers have different universes and neither proves county-maintained jurisdiction by itself. Reconcile with the county road inventory and county engineer report before deriving cost/mile. The PDF rows were available in indexed public search results; this does not establish live fetch authorization or availability. KDOT landing pages previously could not be retrieved through the web tool. Do not try alternate providers, browser impersonation, proxy rotation or credentials to circumvent access denial.

Existing pipelines remain authoritative: GCW budget monitor and county meetings, GRRR weekly crash workflow for KDOT accident features. No duplicate collection from those sources. Context.dev is not required or integrated; consider it only for explicitly permitted extraction if needed. Do not transmit payroll, benefits, private records, API secrets, or county intake attachments to the Worker or Context.dev.

## Operation

- Scheduled Worker (no HTTP handler/route); proposed weekly Monday 15:00 UTC. Explicitly disabled in the checked-in config pending smoke test. Weekly is an initial cadence for annual reports, not a source freshness promise. The scheduled handler is dormant by default until the reviewed configuration explicitly sets KDOT_ACCESS_APPROVED = "true". Synthetic-only smoke mode takes priority and never fetches KDOT.
- Exact public HTTPS URLs pre-reviewed in `sources.mjs`; no redirects, logins, dynamic fetches, or externally supplied URLs. At most two attempts per URL on network/selected upstream errors, respecting short Retry-After; no repeated fetches on 401/403/429/451. Access denial, redirects, HTML validation failure or explicit rate-limit Retry-After create an operator hold across runs. Other host-wide failures pause the remainder of that run. A hold is not a workaround request; obtain KDOT's approval/supported endpoint before removing it.
- Size bounded to at most 16 MiB per document; check PDF MIME/header/EOF or HTML MIME/expected markers; no untrusted HTML is rendered. This is format validation, **not** proof of correct report title, year, jurisdiction, row or totals. Candidate report links are recorded from expected same-origin document paths with a year in their label, never automatically fetched. Candidate detection may miss alternate link formats, nested/dynamic content or unlabeled years; manually review and add exact URLs.
- Private R2: `sha256/<hash>` stores one copy of validated payload bytes, `runs/<runId>/<sourceId>.json` is per-run evidence, `latest/<sourceId>.json` is last attempt plus last known good, `holds/<host>.json` records persistent host holds. Retain version history; no deletion or lifecycle expiration in this pilot. Conditional ETag/Last-Modified only when the previous content-addressed blob exists. Failed retrieval preserves the last good record, not necessarily a currently available/current-year source. Check object existence and SHA-256 before downstream processing. Skipped attempts have `networkAttempted: false`.
- `PUBLIC_SOURCE_HEALTHCHECK_URL` is an independent private Healthchecks ping URL, never published or committed. Success only after all source fetches/checks and R2 writes succeed, otherwise a failure signal; a missed scheduled run alerts via the Healthchecks grace window. Stage monitoring should include storage/format failure and host holds.
- Single weekly run only; do not concurrently trigger the same bucket during pilot. A sudden platform failure can leave partial per-source status or unreferenced immutable blobs. A failed run or missing heartbeat is not successful ingestion. No downstream publication until a separate acceptance gate. The archive is private even though the source artifacts are public.

## Gate 1 — offline / CI

```sh
node --test cloudflare/public-source-intake/intake.test.mjs cloudflare/public-source-intake/deploy-pilot-local.test.mjs cloudflare/public-source-intake/pilot-smoke.test.mjs
```

Mocked fetch and bucket tests cover request bounds, conditional fetches, source allowlist, 403/429, persistent holds, redirects, retry-after, invalid bodies, max size, dedupe, prior record retention, storage failure, discovery boundaries and Healthchecks. No live KDOT access is demonstrated by these tests.

## Gate 2 — authorized Cloudflare deployment smoke

Do not enable the production schedule until all checks pass. Requires an authorized Cloudflare operator/account, private R2 and Healthchecks monitor. Use existing GCW Cloudflare account; no new provider or account. No secret in Git or chat.

1. Check KDOT's access policy and any restrictions on automated acquisition; where access is denied, ask the KDOT Local Projects and Traffic Data Reports teams for the preferred stable public API, static download feed, bulk data export or approved mechanism. Do not retry through an alternative proxy. Confirm exact endpoint and authorization before release of a hold.
2. From a checkout with a pinned/reviewed Wrangler version, run `npx wrangler deploy --dry-run --config cloudflare/public-source-intake/wrangler.toml` and inspect the bundle, bindings and absence of public routes.
3. The existing isolated pilot can first be verified using the synthetic-only edge test in DEPLOY-PILOT.md. For a new pilot, create a private R2 bucket and separate pilot Worker name/config, set its bucket binding and `PUBLIC_SOURCE_HEALTHCHECK_URL` secret. Do not enable R2 public access. Test the scheduled event locally with a mock/fake source and local R2 first; confirm both failure and success pings. Configure the pilot with a temporary scheduled trigger and remove it immediately after one observed deployed scheduled event. Verify actual Cloudflare-edge source responses (not merely local browser or local Wrangler dev network), R2 objects, status and Healthchecks. Stop on access denial and maintain the hold. A deployed Worker is not evidence of access by itself.
4. Verify each PDF manually against official title/report year/content, including Gray County row, mileage scope, fiscal-year vs calendar-year and county ownership data. Archive the independently checked SHA-256 and source definition in GRRR's review record. Verify both index bodies and candidates. Confirm archive object bytes/hash and change/unchanged behavior on a later authorized run. Confirm notifications on denied/unavailable sources, and absence of HTTP routes or public buckets.
5. Only after verified successful live source availability, privacy, storage and alerting, provision production private R2 and dedicated check (weekly Monday 15:00 UTC, grace 1 hour). Uncomment the weekly cron trigger, deploy and verify its first run. Remove the pilot schedule. Do not modify the existing GCW worker or GRRR scheduled crash pipeline.

A persistent hold is operator-managed: retain the original `runs/` evidence and remove only `holds/www.ksdot.gov.json` after documenting KDOT-approved access and reviewing updated exact source URLs. Re-test with a single authorized scheduled event; if denied, leave held.

## Gate 3 — reviewed publication (future)

The worker does not publish or calculate costs. A read-only R2 consumer (e.g. a scoped CI credential for that private bucket) should validate the raw SHA-256, PDF title/year, expected county row and data schema, true maintained mileage scope and freshness. Publish only reviewed derived metadata/records with provenance to GRRR and GCW, not raw HTML or other documents by default. The reviewed source catalog must select the same canonical artifact for both sites and display stale/missing status until reviewed. CI must reject unexpected row count/units, year mismatch and all-roads replacement of maintained road mileage. No segment spending allocation, no duplication of existing collection jobs, no private records.

## Current limitations

Mocked tests are not live acquisition or Cloudflare runtime integration. Report format validation is deliberately minimal; data extraction, semantic checks, verified publication, live run monitoring and automatic approval of new source URLs are not implemented here. A blocked KDOT host stays held for human-approved resolution. Production is explicitly disabled until Gate 2. The existing GCW jobs are untouched.

