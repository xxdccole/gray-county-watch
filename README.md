# Gray County Watch

A public archive of [Gray County, Kansas](https://www.grayco.org/) Board of County Commissioners agendas and minutes, with extracted text, plain-language summaries, a combined Commission and Planning & Zoning schedule, and calendar feeds.

**Site:** https://xxdccole.github.io/gray-county-watch/

This site is unofficial. The county's copy on [grayco.org/meetings](https://www.grayco.org/meetings) is the official record.

## What's here

- Official minutes PDFs from January 2018 through the latest posted meeting, at `docs/YYYY/YYYY-MM-DD/minutes.pdf` (and `agenda.pdf` when there is one)
- Extracted text under `text/`, and draft summaries under `summaries/`
- Meeting pages, an index you can search and filter, and an Atom feed (newest held meeting first)
- A [schedule page](schedule/) and subscribable calendars: [BOCC](calendars/bocc.ics), [Planning & Zoning](calendars/pz.ics), [combined](calendars/all.ics)
- A [topic index](topics/) and [resolutions index](resolutions/) generated from the official minutes text, pinned at the top of the meetings list. The meetings list shows held meetings only; upcoming dates stay on the schedule page.

Event times are in `America/Chicago`. Event UIDs are stable, and changes bump `SEQUENCE` instead of creating duplicates.

## Planning & Zoning dates are tentative

The county publishes a rule (second Wednesday of the month, 6:00 p.m.) rather than dated meetings. Upcoming dates are generated from that rule in `data/site-config.json` and marked **Tentative** on the pages and `STATUS:TENTATIVE` in the calendars until a county posting confirms them. Generated dates that pass without confirmation are not published. Cancellations are posted by the county or can be confirmed with Sean Wendel, Planning and Zoning Administrator, 620-855-0329.

```bash
python scripts/refresh_pz.py                        # after changing the rule in site-config.json
python scripts/refresh_pz.py --confirm 2026-12-09 --source https://www.grayco.org/...
```


## Social and branding

Official social links and a Related list live in `data/site-config.json` (`socials` and `related`). Official links get a `rel=me` tag. Related pages appear in the footer and on the About page only; to rename one, change its `label` in the config. Add X or Instagram later by appending a `socials` entry with a URL.

Public contact is `graycountywatch@protonmail.com`. The Gray County Watch Facebook page is https://www.facebook.com/profile.php?id=61594586913880

Logo, cover, default Open Graph image, and selected Facebook graphics are committed under `img/`. Rebuild them from the private source assets with `python scripts/prepare_images.py` (those originals are not in this repo).

## Adding documents

Put a file in `inbox/incoming/` (naming is described in [inbox/README.md](inbox/README.md)), then run the one-shot updater (or the individual scripts it wraps):

```bash
python -m venv .venv
.venv/Scripts/activate          # Windows; on Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt

python scripts/update_site.py
# same as: ingest_inbox.py, refresh_pz.py, summarize.py, build.py, check_site.py
```

Then commit and push. `pdftotext` (poppler) is required. LibreOffice is needed only for Word files.

A GitHub Actions schedule (`.github/workflows/daily.yml`, 12:10 a.m. CST / 1:10 a.m. CDT) rebuilds from **committed data only** so that once a meeting date has passed, it rolls off the schedule page and `check_site.py` stays green. It commits only when files change. It does not contact grayco.org, and `scripts/scrape.py` is not part of the update process. You can still start the same workflow by hand.

## How the build stays honest

- The build is deterministic: rebuilding unchanged data changes no files. `data/build-state.json` remembers when each calendar event and feed entry last really changed.
- `data/build-manifest.json` hashes every input and every generated file. `check_site.py` fails if they disagree, or if the last build did not finish.
- Calendars are written with CRLF on every platform, and `.gitattributes` stops git from converting them.
- Summaries record the SHA-256 of the documents they were written from. An edited summary is kept as `DATE-vN.md` before it is regenerated.

Run the tests (no network needed) with `pip install pytest` and `python -m pytest tests`.

## Sources

- Upcoming meetings: https://www.grayco.org/meetings
- Recent / archive: https://www.grayco.org/meetings/recent
- Planning & Zoning rule: https://www.grayco.org/planning-zoning
- Clerk (agenda list): Ashley Rogers, Gray County Clerk / Election Officer, `arogers@grayco.org`, published on the county's [Elections page](https://www.grayco.org/county-clerk/page/elections)

Calendar subscribe URLs: `https://xxdccole.github.io/gray-county-watch/calendars/` + `bocc.ics`, `pz.ics` or `all.ics`. In Google Calendar: Settings → Add calendar → From URL. Apple Calendar and Outlook can use the `webcal://` equivalents.
