# Optional public-source recovery

Set `CONTEXT_DEV_API_KEY` in this repository's Actions secrets. Only the collection
step reads it. Removing the secret disables recovery. No changes to the scheduler,
database, browser application or publication credentials are required.

Playwright remains first for county meeting listings and media. The first recent
listing must parse to meeting rows. Upcoming meetings can legitimately be empty.
PDF recovery runs only after browser retries fail or the browser is unavailable.
Only grayco.org and www.grayco.org qualify. The Cloudflare scheduler still dispatches
the same workflow. Facebook and budget workflows are unchanged.

The automatic path requests rendered HTML or original bytes only. It logs recovery
to stderr. Incomplete, empty, challenged, oversized or unexpectedly redirected
responses are rejected. Normal parsers and archive checks still apply.
The default ceiling is 10 fallback operations per Python process (set
`CONTEXT_DEV_MAX_FALLBACKS` on the job to change it), each with up to three attempts.
This limits operations, not total credits. Defaults are US, six-hour maximum cache
age, 60 seconds per attempt, 1s and 2s retry delays and standard retention.
Use only public source URLs without credentials or sensitive query parameters.

Run offline from the repository root with `python -I tests/test_context_scrape.py`.

## Server client

`context_scrape.scrape(url, {"html": True, "markdown": True}, maxAgeMs=0)`
posts to https://api.context.dev/v1/web/scrape with native urllib. Pass REST
parameters in camelCase. All nine formats can be selected independently.
Inspect isPartial and each output's requested, success and data before consuming
it. A successful empty list differs from a missing output. The automatic collector
rejects partial captures. Other callers can retain individual successful fields.

Use parseParams={"rules": ...} for custom CSS or {"type": "prebuilt", "parser":
"google-maps"} for Maps places/search. For google-maps-reviews put sort and limit
directly in parseParams (oldest means earliest first, limit 1–1000, default 100).
records(result) reads parsed.type and parsed.data and selects the collection
when applicable. The original envelope retains G2 product metadata and all other
fields. Provider-specific URL checks and star filtering are handled by Context.
See [the endpoint reference](https://docs.context.dev/api-reference/web-scraping/scrape)
for supported parser URLs and profile restrictions.

For JSON use jsonParams with an object schema and optional instructions. Prefer
nullable or optional properties. For highlights use highlightsParams with query
and optional maxCharacters (4000 default). For product use productParams with
dedupeImages (false by default). Check product.data.isProductPage before reading
the nullable product. JSON extraction adds 4 credits, returned highlights add 1,
and product adds 1. None are enabled automatically.
