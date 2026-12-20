"""Publication checks for public project reviews, KORA history and browser-only tools."""
import json
from copy import deepcopy
from pathlib import Path
import sys

import pytest

SOURCE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SOURCE / "scripts"))
import project_records as reviews  # noqa: E402
from common import load_config  # noqa: E402


def dataset():
    return json.loads((SOURCE / "data/project-records.json").read_text(encoding="utf-8"))


def test_public_review_matches_data():
    d = dataset()
    reviews.verify(d)
    result = {}
    reviews.build_project_records(load_config(), result.__setitem__)
    html = result[SOURCE / reviews.PATH]
    assert html.strip() == (SOURCE / reviews.PATH).read_text(encoding="utf-8").strip()
    assert html.count('class="issue"') == len(d["issues"])
    assert html.count('class="event"') == len(d["log"])
    for r in d["records"]:
        assert html.count('data-record="' + r["id"] + '"') == len(r["items"])
    for name in ("index.html", "kora/index.html", "budget/projects/index.html", "sitemap.xml"):
        assert "gray-county-watch/projects/" in (SOURCE / name).read_text(encoding="utf-8")


def test_unpublished_data_stays_local():
    published = (SOURCE / reviews.PATH).read_text(encoding="utf-8")
    assert "connect-src 'none'" in published and "form-action 'none'" in published
    for secret in ("mail.google.com", "gmail.com", "dropbox.com", "drive.google.com", "libfile_", "sandbox:", "chatgpt.com"):
        assert secret not in published.lower()
    for name in reviews.ASSETS:
        if name.endswith(".js"):
            js = (SOURCE / "projects" / name).read_text(encoding="utf-8")
            for forbidden in ("localStorage", "sessionStorage", "XMLHttpRequest", "fetch(", "innerHTML", "sendBeacon", "indexedDB"):
                assert forbidden not in js


def test_reject_misleading_or_broken_entries():
    d = dataset()
    for section, change in [
        ("log", {"status": "Draft", "reply": "2026-12-20"}),
        ("log", {"status": "Sent", "date": "2199-01-01"}),
        ("records", {"items": ["unknown"]}),
        ("records", {"custodian": "unknown"}),
        ("issues", {"refs": [{"label": "bad", "url": "javascript:void(0)"}]}),
        ("issues", {"refs": [{"label": "private", "url": "https://mail.google.com/example"}]}),
    ]:
        modified = deepcopy(d)
        modified[section][0].update(change)
        with pytest.raises(ValueError):
            reviews.verify(modified)
