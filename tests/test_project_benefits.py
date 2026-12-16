"""Guard the reviewed baseline, correlations and static report. No network."""
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import project_benefits as ledger  # noqa: E402


@pytest.fixture
def data():
    return json.loads(ledger.LEDGER.read_text(encoding="utf-8"))


def records(data):
    return {c["id"]: c for p in data["projects"] for c in p["claims"]}


def test_cross_checks(data):
    ledger.reconcile(ledger.validate(data))
    claims = records(data)
    assert claims["helium-county"]["part_of"] == "helium-tax"
    assert claims["cimarron-direct"]["part_of"] == "cimarron-jobs"
    assert not any(c["stage"] == "Received" for c in claims.values())
    assert data["controls"][0]["amount"] == 820945
    assert data["controls"][0]["id"] not in claims
    assert len(data["projects"]) == 11 and len(claims) == 58


@pytest.mark.parametrize("changes", [
    {"amount": -1}, {"amount": True}, {"amount": float("nan")},
    {"amount": 1, "stage": "Unresolved"}, {"qualifier": "Range", "high": 1},
    {"stage": "Received"}, {"stage": "Assumed"}, {"unit": "cash"},
    {"sources": []}, {"sources": ["unavailable"]}, {"part_of": "helium-county", "split": "subset"},
])
def test_cannot_promote_or_misstate_a_claim(data, changes):
    records(data)["helium-payments"].update(changes)
    with pytest.raises(ValueError):
        ledger.validate(data)


def test_identity_and_phase(data):
    projects = {p["id"]: p for p in data["projects"]}
    projects["pixley"]["claims"].append(projects["pixley-ii"]["claims"].pop())
    with pytest.raises(ValueError, match="Bad ID"):
        ledger.validate(data)


def test_required_links_survive_edits(data):
    c = records(data)["helium-county"]
    del c["part_of"], c["split"]
    with pytest.raises(ValueError, match="overlap"):
        ledger.reconcile(ledger.validate(data))


@pytest.mark.parametrize("key", ["cimarron-county", "helium-due2", "cimarron-jobs", "thresher-wind-seward"])
def test_recheck_on_numeric_change(data, key):
    records(data)[key]["amount"] += 1
    with pytest.raises(ValueError):
        ledger.reconcile(ledger.validate(data))


def test_receipts_need_separate_proof_and_unique_transactions(data):
    project = data["projects"][0]
    data["sources"]["proof"] = dict(data["sources"]["gray-budget"], kind="receipt")
    received = dict(records(data)["helium-payments"], id="helium-deposit", receipt_id="test-1",
                    stage="Received", received="2026-12-01", payer="test", receipt_source="proof",
                    sources=["proof"], amount=100, qualifier="")
    project["claims"].append(received)
    ledger.validate(data)
    received["received"] = "2099-01-01"
    with pytest.raises(ValueError, match="Receipt"):
        ledger.validate(data)
    received["received"] = "2026-12-01"
    project["claims"].append(dict(received, id="helium-another"))
    with pytest.raises(ValueError, match="twice"):
        ledger.validate(data)


def test_display_and_static_page(data):
    claims = records(data)
    example = dict(claims["helium-county"], amount=0, qualifier="")
    assert ledger.display(example) == "$0"
    assert ledger.display(dict(example, amount=None)) == "Amount open"
    assert ledger.display(dict(example, high=4500, qualifier="Range")) == "$0–$4,500"
    page = (ledger.ROOT / ledger.PATH).read_text(encoding="utf-8")
    payload = page.split('id="project-data">', 1)[1].split("</script>", 1)[0]
    assert json.loads(payload) == data
    assert all(page.count(f'data-key="{key}"') == 1 for key in claims)
    assert "GCW-Developer-Claims" not in page
