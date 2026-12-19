"""Offline checks for the four public Facebook cards."""
from datetime import timedelta, timezone
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import refresh_facebook as feed


def original(number, time, **extra):
    return {
        "id": f"{feed.PAGE}_{number}",
        "from": {"id": feed.PAGE},
        "created_time": time,
        "is_hidden": False,
        "is_published": True,
        "privacy": {"value": "EVERYONE"},
        "status_type": "added_photos",
        "permalink_url": f"https://www.facebook.com/{feed.PAGE}/posts/{number}",
        **extra,
    }


class FacebookRefreshTest(unittest.TestCase):
    def test_retired_card_is_excluded_before_limit(self):
        latest = original(6, "2026-12-20T01:00:00+0000", message="Today")
        retired = original(5, "2026-12-03T13:00:00+0000",
                           permalink_url="https://www.facebook.com/122136110331486230/posts/122135443563486230/?ref=x")
        older = [original(n, f"2026-11-{n:02}T12:00:00+0000") for n in range(1, 4)]
        hidden = original(7, "2026-12-20T02:00:00+0000", is_hidden=True)
        shared = original(8, "2026-12-20T03:00:00+0000", status_type="shared_story")
        private = original(9, "2026-12-20T04:00:00+0000", privacy={"value": "SELF"})
        details = {p["id"]: p for p in older + [latest]}

        def graph(token, path, **params):
            if path == feed.PAGE:
                return {"id": feed.PAGE, "is_published": True}
            if path.endswith("/published_posts"):
                if "after" in params:
                    return {"data": [latest, hidden, shared, private, older[0]]}
                return {"data": [retired, *older], "paging": {"next": "next", "cursors": {"after": "2"}}}
            return details[path]

        # All fixtures are in Central Standard Time, including on Windows without tzdata.
        with patch.object(feed, "graph", graph), patch.object(feed, "ZoneInfo", return_value=timezone(timedelta(hours=-6))):
            cards = feed.collect("fixture")
        self.assertEqual([c["url"].split("/")[-1] for c in cards], ["6", "3", "2", "1"])
        self.assertEqual(cards[0]["date"], "2026-12-19")
        self.assertEqual(cards[0]["title"], "Today")

    def test_retired_id_variants(self):
        self.assertTrue(feed.excluded({"id": f"{feed.PAGE}_122135443563486230"}))
        self.assertTrue(feed.excluded({
            "id": f"{feed.PAGE}_5",
            "permalink_url": f"https://www.facebook.com/permalink.php?id={feed.PAGE}&story_fbid=122135443563486230",
        }))
        self.assertFalse(feed.excluded({"id": f"{feed.PAGE}_122135443563486231"}))

    @patch.object(feed, "ZoneInfo", return_value=timezone.utc)
    def test_standalone_headline_is_not_repeated(self, _zone):
        post = original(4, "2026-12-19T17:00:00+0000",
                        message="**Who's Afraid of a Second Bid?**\n\nIf we were going to build a house…")
        card = feed.card(post)
        self.assertEqual(card["title"], "Who's Afraid of a Second Bid?")
        self.assertEqual(card["summary"], "If we were going to build a house…")

    @patch.object(feed, "ZoneInfo", return_value=timezone.utc)
    def test_long_opening_is_preserved_in_summary(self, _zone):
        opening = "A long first sentence " * 5 + "with a question?"
        card = feed.card(original(3, "2026-12-19T16:00:00+0000", message=f"**{opening}**\nMore."))
        self.assertTrue(card["title"].endswith("…"))
        self.assertEqual(card["summary"], opening + " More.")
