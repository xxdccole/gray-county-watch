# Inbox for agendas and other meeting files

Drop a file here to attach it to the matching meeting.

1. Save the file into `inbox/incoming/` using one of the filename patterns below.
2. Optionally add a sidecar `*.meta.json` with the same stem.
3. Run `ingest_inbox.py`, `summarize.py`, `build.py` and `check_site.py` from `scripts/`.

The script copies the file into `docs/YYYY/YYYY-MM-DD/`, extracts text, and records its SHA-256 in `data/meetings.json`. If it replaces an existing file, the old one is archived first as `agenda-v1.pdf`, `agenda-v2.pdf`, and so on. Originals move to `inbox/processed/`, which is not published.

Only put documents here that are meant to be public.

## Filename patterns

The meeting date must be in the filename (or in a sidecar):

- `2026-11-16-agenda.pdf`
- `2026-11-16-agenda.docx` (converted to PDF with LibreOffice; the Word file and its author details are not published)
- `20261116-agenda.pdf`, `20261116agenda.pdf`, `AGENDA-2026-11-16.pdf`
- `2026-11-16-minutes.pdf`, `2026-11-16-packet.pdf`

Sidecar example, `2026-11-16-agenda.meta.json`:

```json
{
  "date": "2026-11-16",
  "type": "agenda",
  "body": "bocc",
  "source_url": "https://www.grayco.org/..."
}
```

`body` is `bocc` or `pz`. A `source_url` is recorded only if it is on grayco.org. Any other field is ignored.
