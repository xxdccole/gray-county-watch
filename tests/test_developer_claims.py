"""Exercise the private inbox without contacting Meta or touching the website."""
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import developer_claims as dc  # noqa: E402

PAGE = {"id": "123", "publisher": "Example", "role": "owner", "project": None}
NOW = datetime(2026, 12, 15, tzinfo=timezone.utc)


def post(text):
    return {"id": "123_456", "page_id": "123", "url": "https://www.facebook.com/123_456",
            "published_at": NOW.isoformat(), "text": text}


@pytest.mark.parametrize("phrase,key", [
    ("Triton Wind Energy", "triton"), ("Ironstar Wind", "iron-star"),
    ("Iron Star Wind", "iron-star"), ("Pixley Solar Energy LLC", "pixley"),
    ("Pixley Solar II", "pixley-ii"), ("Pixley II Solar", "pixley-ii"),
    ("Pixley Solar 2", "pixley-ii"), ("Project Helium", "helium"),
    ("Barber County Data Center", "helium"), ("Stellar Forge Properties", "stellar-forge"),
    ("SFP 241 242 LLC", "stellar-forge"), ("Saddle Ridge Energy Center", "saddle-ridge"),
    ("Thresher Wind", "thresher-wind"), ("Thresher Solar", "thresher-solar"),
    ("Cimarron Energy Storage", "cimarron"), ("Grain Belt Express", "grain-belt"),
])
def test_routing(phrase, key):
    row = dc.candidate(post(phrase + " · property tax estimate and 50 jobs"), PAGE)
    assert row["mentioned_projects"] == [key]
    assert row["review_topics"] == ["taxes and public payments", "employment"]
    assert "verdict" not in row


def test_identity_and_media():
    assert dc.candidate(post("Saddle Ridge subdivision phase one"), PAGE) is None
    assert dc.candidate(post("Helium production"), PAGE) is None
    partner = {**PAGE, "role": "partner", "project": "helium"}
    row = dc.candidate(post(""), partner)
    assert row["role"] == "partner" and not row["mentioned_projects"]
    assert row["needs_media_review"]
    different = dc.candidate(post("Iron Star Wind at peak"), partner)
    assert different["page_project"] == "helium" and different["mentioned_projects"] == ["iron-star"]


def test_edits_beyond_excerpt():
    caption = "Iron Star Wind " + "a" * dc.MAX_TEXT
    before, after = (dc.candidate(post(caption + version), PAGE) for version in ("1", "2"))
    assert before["excerpt"] == after["excerpt"] and before["truncated"]
    assert before["sha256"] != after["sha256"]


def test_coverage_and_window(monkeypatch):
    def read(token, page_id, since):
        assert since == int(NOW.timestamp()) - 14 * 86400
        if page_id != "123":
            raise ValueError("remote sensitive response")
        return [post("Pixley Solar"), post(""), post("unrelated")]

    monkeypatch.setattr(dc, "fetch_posts", read)
    data = dc.collect([PAGE, {**PAGE, "id": "321"}], "test", NOW)
    assert data["coverage"][0]["skipped_uncaptioned"] == 1
    assert data["coverage"][0]["skipped_unmatched"] == 2
    assert data["coverage"][1]["status"] == "unavailable"
    assert len(data["candidates"]) == 1
    assert "sensitive" not in json.dumps(data)


@pytest.mark.parametrize("rows", [
    [], [PAGE, PAGE], [{**PAGE, "api_token": "no"}], [{**PAGE, "id": "example.com"}],
    [{**PAGE, "project": "nonexistent"}], [{**PAGE, "role": "commenter"}],
])
def test_allowlist(rows):
    with pytest.raises(ValueError):
        dc.validate({"pages": rows})


def test_no_public_writes_or_other_file_replacement(tmp_path):
    with pytest.raises(ValueError):
        dc.private_path(dc.ROOT / "_cache")
    target = tmp_path / dc.FILENAME
    target.write_text('{"unrelated": 1}', encoding="utf-8")
    with pytest.raises(ValueError):
        dc.write_snapshot(tmp_path, {})
    assert json.loads(target.read_text()) == {"unrelated": 1}


def test_command_keeps_private_on_failure(tmp_path, monkeypatch, capsys):
    config = tmp_path / "pages.json"
    config.write_text(json.dumps({"pages": [PAGE]}), encoding="utf-8")
    args = ["--config", str(config), "--inbox", str(tmp_path)]
    target = tmp_path / dc.FILENAME
    remote = []

    def read(token, *_):
        remote.append(token)
        if len(remote) == 2:
            raise ValueError("sensitive error")
        return [post("Iron Star Wind original caption")]

    monkeypatch.setattr(dc, "fetch_posts", read)
    monkeypatch.delenv(dc.TOKEN, raising=False)
    monkeypatch.setenv("GCW_FACEBOOK_PAGE_TOKEN", "homepage-token")
    assert dc.main(args) == 2
    monkeypatch.setenv(dc.TOKEN, "homepage-token")
    assert dc.main(args) == 2
    monkeypatch.setenv(dc.TOKEN, "separate-user-token")
    assert dc.main(args + ["--check"]) == 0
    assert not remote and not target.exists()
    assert dc.main(args) == 0
    snapshot = target.read_text(encoding="utf-8")
    assert "original caption" in snapshot and "separate-user-token" not in snapshot
    assert dc.main(args) == 1
    assert target.read_text(encoding="utf-8") == snapshot
    out, err = capsys.readouterr()
    for secret in ("sensitive error", "original caption", "separate-user-token", "homepage-token"):
        assert secret not in out + err
