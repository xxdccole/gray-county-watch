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


def test_shared_county_filters_and_draft():
    d = dataset()
    counties = reviews.county_groups(d["projects"])
    assert set("WLSBG") <= set(counties["finney"][1])
    assert set("PH") <= set(counties["barber"][1])
    event = next(row for row in d["log"] if row["id"] == "finney-dec19")
    assert set(event["project"]) == set("WLSBG")
    assert event["status"] == "Draft" and "reply" not in event
    assert 'href="#finney" data-filter="finney"' in (SOURCE / reviews.PATH).read_text(encoding="utf-8")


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
        ("records", {"defer": "false"}),
        ("issues", {"review": "assume-approved"}),
        ("issues", {"evidence": "probably"}),
        ("issues", {"path": "ask-around"}),
        ("issues", {"as_of": "2199-01-01"}),
        ("offices", {"form": "javascript:void(0)"}),
        ("issues", {"refs": [{"label": "bad", "url": "javascript:void(0)"}]}),
        ("issues", {"refs": [{"label": "private", "url": "https://mail.google.com/example"}]}),
    ]:
        modified = deepcopy(d)
        modified[section][0].update(change)
        with pytest.raises(ValueError):
            reviews.verify(modified)


def test_only_resolved_issues_can_drop_their_last_request_scope():
    d = dataset()
    issue = next(i for i in d["issues"] if i["id"] == "L-G01")
    for rec in d["records"]:
        if issue["id"] in rec["items"]:
            rec["items"].remove(issue["id"])
    d["records"] = [r for r in d["records"] if r["items"]]
    for status in ("partial", "open", "later"):
        issue.update(review=status, need="Additional records.", path="kora")
        with pytest.raises(ValueError, match="No record scope"):
            reviews.verify(d)
    issue.update(review="resolved", path="none")
    issue.pop("need")
    reviews.verify(d)


def test_finney_water_windows_and_starter():
    import csv
    from collections import Counter

    data = dataset()
    starter = [r for r in data["records"] if r.get("firstFor") == "finney"]
    assert {r["id"] for r in starter} == {"L01", "S01", "B01", "G01", "W01", "G02"}
    assert Counter(r["custodian"] for r in starter) == {"finney": 4, "dwr": 1, "fplan": 1}
    item = next(i for i in data["issues"] if i["id"] == "G-W01")
    src = next(r["url"] for r in item["refs"] if r["url"].endswith(".csv"))
    with (SOURCE / "projects" / src.split("/")[-1]).open(encoding="utf-8") as f:
        points = list(csv.DictReader(f))
    assert len(points) == len({(r["Use year"], r["KGS point ID"]) for r in points}) == 48
    assert {r["DWR file"] for r in points} == {"20898-00"}
    assert Counter(int(r["Use year"]) for r in points) == dict.fromkeys(range(2014, 2026), 4)
    for start in (2014, 2015, 2016):
        total = sum(float(r["Reported use (AF)"]) for r in points
                    if start <= int(r["Use year"]) < start + 10)
        assert f"{total / 10:.1f}" in item["found"]
        assert f"{1 - 774 / (total / 10):.1%}" in item["found"]


def test_ford_initial_review_and_separate_leads():
    d = dataset()
    projects = set(reviews.county_groups(d["projects"])["ford"][1])
    assert projects == set("IMOFRUYJXN")
    issues = {i["id"]: i for i in d["issues"] if i["id"][0] in projects}
    assert len(issues) == 73
    log = next(row for row in d["log"] if row["id"] == "ford-dec19")
    assert log["status"] == "Draft" and set(log["project"]) == projects
    assert log["scope"].count("GEN-") == 6
    records = [r for r in d["records"] if r["id"][0] in projects]
    assert set(i for r in records for i in r["items"]) == {
        i for i, v in issues.items() if v["review"] != "resolved"}
    for i in ("U-C02", "Y-C02", "J-C02"):
        assert issues[i]["review"] != "resolved"
    assert len([r for r in records if "R-C14" in r["items"]]) == 1
    assert all("R-C16" not in r["items"] or r.get("defer") for r in records)
    assert all(r.get("defer") is not True for r in records if r.get("firstFor"))


def test_non_records_paths_need_no_request_scope():
    d = dataset()
    issue = next(i for i in d["issues"] if i["path"] == "kora")
    for rec in d["records"]:
        if issue["id"] in rec["items"]:
            rec["items"].remove(issue["id"])
    d["records"] = [r for r in d["records"] if r["items"]]
    with pytest.raises(ValueError, match="No record scope"):
        reviews.verify(d)
    issue["path"] = "technical"
    reviews.verify(d)


def test_claim_rules():
    d = dataset()
    rec = d["records"][0]
    good = {"id": "c1", "records": [rec["id"]], "office": rec["custodian"], "label": "A Gray County resident",
            "claimed": "2026-12-10", "expires": "2026-12-24", "status": "claimed"}
    d["claims"] = [dict(good)]
    reviews.verify(d)
    for change in ({"expires": "2026-12-30"}, {"office": "nowhere"}, {"status": "sent"}, {"label": " "},
                   {"records": ["NOPE"]}):
        d["claims"] = [dict(good, **change)]
        with pytest.raises(ValueError):
            reviews.verify(d)


def test_log_records_must_be_options_of_the_same_office():
    d = dataset()
    entry = d["log"][0]
    other = next(r for r in d["records"] if r["custodian"] != entry["office"])
    entry["records"] = [other["id"]]
    with pytest.raises(ValueError, match="record options"):
        reviews.verify(d)
    same = next((r for r in d["records"] if r["custodian"] == entry["office"]), None)
    if same:
        entry["records"] = [same["id"]]
        reviews.verify(d)


def test_december_agreement_followups_and_map_history():
    d = dataset()
    history = {x["id"]: x for x in d["log"]}
    records = {x["id"]: x for x in d["records"]}
    assert history["ford-dec19"]["status"] == "Draft"
    assert records["P12"]["custodian"] == "treasurer"
    for original, followup, office, scopes in [
        ("barber-supplement", "barber-road-files", "barber", {"P13", "H18"}),
        ("kiowa-mako", "kiowa-mako-agreements", "kiowa", {"M08"}),
    ]:
        first, later = history[original], history[followup]
        assert first["office"] == later["office"] == office
        assert first["date"] == "2026-12-22"
        assert first["reply"] == later["date"] == "2026-12-28"
        assert later["status"] != "Draft" and set(later["records"]) == scopes
        assert all(records[x]["custodian"] == office for x in scopes)
    script = (SOURCE / "data/wind-map/ks-reviews.js").read_text(encoding="utf-8")
    entries = json.loads(script.removeprefix("window.KS_REVIEWS=").strip().removesuffix(";"))
    for pid, scope in [("P", "P13"), ("H", "H18"), ("M", "M08")]:
        project = next(value for value in entries.values() if value["id"] == pid)
        event = history["kiowa-mako-agreements" if pid == "M" else "barber-road-files"]
        assert any(x["title"] == event["title"] for x in project["log"])
        assert next(x for x in project["records"] if x["id"] == scope)["sent"] == event["date"]
