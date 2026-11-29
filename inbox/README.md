# Inbox for agendas and other meeting files

Drop a file here to attach it to the matching meeting.

1. Save the file into `inbox/incoming/` using one of the filename patterns below.
2. Optionally add a sidecar `*.meta.json` with the same stem.
3. Run `python scripts/update_site.py` (or the individual scripts it wraps).

The script copies the file into `docs/YYYY/YYYY-MM-DD/`, extracts text, and records its SHA-256 in `data/meetings.json`. If it replaces an existing file, the old one is archived first as `agenda-v1.pdf`, `agenda-v2.pdf`, and so on. Originals move to `inbox/processed/`, which is not published.

Only put documents here that are meant to be public.

## Filename patterns

The meeting date can come from the filename, a sidecar, or the document text itself (for example `DATE: Monday, November 16, 2026` on an agenda). Filename and sidecar win if they are present:

- `2026-11-16-agenda.pdf`
- `2026-11-16-agenda.docx` (converted to PDF with LibreOffice; the Word file and its author details are not published)
- `20261116-agenda.pdf`, `20261116agenda.pdf`, `AGENDA-2026-11-16.pdf`
- `2026-11-16-minutes.pdf`, `2026-11-16-packet.pdf`
- `agenda.pdf` with a sidecar, or with the date printed in the PDF if it uniquely matches a known meeting

Sidecar example, `agenda.meta.json` (next to `agenda.pdf` or `agenda.docx`):

```json
{
  "date": "2026-11-16",
  "type": "agenda",
  "body": "bocc",
  "source_url": "https://www.grayco.org/..."
}
```

`date` may also be written as `meeting_date`. `type` may also be written as `doc_type` or `document_type` (`agenda`, `minutes`, or `packet`). `body` is `bocc` or `pz`. A `source_url` is recorded only if it is on grayco.org. Any other field (including email sender or subject) is ignored and is never published.
