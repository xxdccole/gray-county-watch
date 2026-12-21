"""Offline Graph API fixtures for developer Page reads. No access to real tokens."""
from pathlib import Path
import sys
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import developer_facebook as fb  # noqa: E402

TOKEN = "fixture-only-value"
PAGE = "123"
SINCE = 1735689600  # 2025-01-01 00:00:00 UTC


def post(**changes):
    return {
        "id": "123_456", "from": {"id": PAGE}, "created_time": "2024-12-31T18:00:00-0600",
        "is_published": True, "is_hidden": False, "privacy": {"value": "EVERYONE"},
        "status_type": "mobile_status_update", "message": "  Our tax estimate  ",
        "permalink_url": "https://example.invalid/ignored?access_token=" + TOKEN,
        **changes,
    }


def more(cursor):
    return {"next": "https://example.invalid/wrong?access_token=" + TOKEN, "cursors": {"after": cursor}}


@pytest.fixture
def api(monkeypatch):
    graph = Mock()
    monkeypatch.setattr(fb, "graph", graph)
    return graph


def test_only_original_public_page_posts_and_cursor_paging(api):
    media = post(id="123_789", status_type="added_photos", created_time=SINCE + 1)
    del media["message"]
    excluded = [
        post(created_time=SINCE - 1), post(parent_id="123_321"), post(status_type="shared_story"),
        post(status_type="comment"), post(id="1234_456"), post(**{"from": {"id": "234"}}),
        post(is_hidden=True), post(is_published=False), post(privacy={"value": "CUSTOM"}),
        post(privacy={"value": "EVERYONE", "deny": "123"}), post(targeting={"cities": ["1"]}),
        post(feed_targeting={"age_min": 21}),
    ]
    api.side_effect = [
        {"data": [post(), *excluded], "paging": more("safe_cursor==")},
        {"data": [media, post()], "paging": {"cursors": {"after": "end"}}},
    ]
    assert fb.fetch_posts(TOKEN, PAGE, SINCE) == [
        {"id": "123_789", "page_id": PAGE, "url": "https://www.facebook.com/123_789",
         "published_at": "2025-01-01T00:00:01+00:00", "text": ""},
        {"id": "123_456", "page_id": PAGE, "url": "https://www.facebook.com/123_456",
         "published_at": "2025-01-01T00:00:00+00:00", "text": "Our tax estimate"},
    ]
    assert api.call_count == 2
    first, last = api.call_args_list
    assert first.args == last.args == (TOKEN, "123/published_posts")
    assert first.kwargs == {"since": SINCE, "fields": fb.FIELDS, "limit": 100}
    assert last.kwargs == {**first.kwargs, "after": "safe_cursor=="}
    assert "comments" not in fb.FIELDS
    assert all(key in fb.FIELDS for key in ("from", "privacy", "feed_targeting", "is_hidden"))


@pytest.mark.parametrize("args", [
    (TOKEN, "1/2", SINCE), (TOKEN, "１２３", SINCE), (TOKEN, 123, SINCE),
    ("", PAGE, SINCE), ("bad\nheader", PAGE, SINCE), (TOKEN, PAGE, False), (TOKEN, PAGE, -1),
])
def test_reject_invalid_arguments_before_http(api, args):
    with pytest.raises(ValueError):
        fb.fetch_posts(*args)
    api.assert_not_called()


@pytest.mark.parametrize("result", [
    None, {}, {"data": {}}, {"data": [], "error": {"code": 200, "message": TOKEN}},
    {"data": [None]}, {"data": [post(id="123_1/comments")]}, {"data": [post(privacy=None)]},
    {"data": [post(**{"from": {}})]}, {"data": [post(is_published=1)]},
    {"data": [post(created_time=TOKEN)]}, {"data": [post(created_time="2025-01-01T12:00")]},
    {"data": [post(message=TOKEN)]}, {"data": [post(message="link?access_token=other")]},
    {"data": [], "paging": {"next": TOKEN}}, {"data": [], "paging": more("https://example.invalid/")},
    OSError(TOKEN), ValueError("Graph permissions error " + TOKEN),
])
def test_bad_later_page_never_returns_partial_data_or_leaks_tokens(api, result, capsys):
    api.side_effect = [{"data": [post()], "paging": more("start")}, result]
    with pytest.raises(ValueError) as exc:
        fb.fetch_posts(TOKEN, PAGE, SINCE)
    assert TOKEN not in str(exc.value)
    assert capsys.readouterr() == ("", "")


def test_loop_and_page_bound(api):
    api.return_value = {"data": [], "paging": more("unchanged")}
    with pytest.raises(ValueError, match="repeated"):
        fb.fetch_posts(TOKEN, PAGE, SINCE)
    assert api.call_count == 2
    api.reset_mock()
    api.side_effect = [{"data": [], "paging": more(str(n))} for n in range(fb.MAX_PAGES)]
    with pytest.raises(ValueError, match="pagination limit"):
        fb.fetch_posts(TOKEN, PAGE, SINCE)
    assert api.call_count == fb.MAX_PAGES
