"""Read public, original developer Page posts with separately approved Meta access.

See https://developers.facebook.com/docs/features-reference/page-public-content-access/
and https://developers.facebook.com/docs/graph-api/reference/page-post/ for field access.
Incomplete reads raise ValueError so the caller can retain its prior checkpoint.
"""
from datetime import datetime, timezone
import re

from refresh_facebook import ORIGINAL_TYPES, graph, timestamp

FIELDS = ("id,from{id},created_time,is_published,is_hidden,privacy,targeting,"
          "feed_targeting,parent_id,status_type,message")
MAX_PAGES = 8
LIMIT = 100


def _original(post, page_id, since):
    if not isinstance(post, dict):
        raise ValueError("Malformed Facebook post.")
    if post.get("parent_id") or post.get("status_type") == "shared_story":
        return None
    owner = post.get("from")
    post_id = post.get("id")
    if (not isinstance(post_id, str) or not re.fullmatch(r"[0-9]+_[0-9]+", post_id)
            or not isinstance(owner, dict) or not isinstance(owner.get("id"), str)
            or not re.fullmatch(r"[0-9]+", owner["id"])):
        raise ValueError("Cannot verify Facebook post identity.")
    if not post_id.startswith(page_id + "_") or owner["id"] != page_id:
        return None

    privacy = post.get("privacy")
    if (type(post.get("is_published")) is not bool or type(post.get("is_hidden")) is not bool
            or not isinstance(privacy, dict) or not isinstance(privacy.get("value"), str)
            or not isinstance(post.get("status_type"), str)):
        raise ValueError("Cannot verify Facebook post visibility or type.")
    if (not post["is_published"] or post["is_hidden"] or privacy["value"] != "EVERYONE"
            or privacy.get("allow") or privacy.get("deny")
            or post.get("targeting") or post.get("feed_targeting")
            or post["status_type"] not in ORIGINAL_TYPES):
        return None

    raw = post.get("created_time")
    try:
        published = (datetime.fromtimestamp(raw, timezone.utc) if type(raw) is int
                     else timestamp(post).astimezone(timezone.utc))
    except (KeyError, ValueError, TypeError, OverflowError, OSError):
        raise ValueError("Invalid Facebook post time.") from None
    if published.timestamp() < since:
        return None
    message = post.get("message", "")
    if not isinstance(message, str):
        raise ValueError("Invalid Facebook post text.")
    # Rebuild the documented Page post URL from the verified ID. Never keep
    # tracking parameters or secrets from URLs returned by the API.
    # https://developers.facebook.com/docs/pages-api/posts/#page-post-urls
    return {"id": post_id, "page_id": page_id, "url": "https://www.facebook.com/" + post_id,
            "published_at": published.isoformat(), "text": message.strip()}


def fetch_posts(token: str, page_id: str, since: int) -> list[dict]:
    """Return verified posts since an inclusive Unix second, newest first.

    Requires a token approved for Page Public Content Access. Keep separate
    from the homepage Page token. Meta limits coverage even after approval.
    """
    if not isinstance(page_id, str) or not re.fullmatch(r"[0-9]+", page_id):
        raise ValueError("Expected a numeric Facebook Page ID.")
    if not isinstance(token, str) or not re.fullmatch(r"[!-~]+", token):
        raise ValueError("Expected a separate Facebook access token.")
    if type(since) is not int or since < 0:
        raise ValueError("Expected a nonnegative Unix second.")
    posts = {}
    seen = set()
    params = {"fields": FIELDS, "since": since, "limit": LIMIT}
    for _ in range(MAX_PAGES):
        try:
            result = graph(token, f"{page_id}/published_posts", **params)
        except Exception:
            # Transport errors can include headers, URLs and remote text.
            raise ValueError("Developer Page request failed. Check Meta access and availability.") from None
        if (not isinstance(result, dict) or "error" in result
                or not isinstance(result.get("data"), list) or len(result["data"]) > LIMIT):
            raise ValueError("Invalid developer Page response.")
        for raw in result["data"]:
            post = _original(raw, page_id, since)
            if post is None:
                continue
            if token in post["text"] or re.search(r"access_token(?:\s*=|%3d)", post["text"], re.I):
                raise ValueError("Skipped read containing possible credentials.")
            if post["id"] in posts and posts[post["id"]] != post:
                raise ValueError("Facebook post changed during pagination. Retry the read.")
            posts[post["id"]] = post

        # Graph paging.next may contain an access token. Only test for its
        # presence, never log, parse or follow it. Rebuild the fixed-host GET.
        paging = result.get("paging", {})
        if not isinstance(paging, dict):
            raise ValueError("Malformed Facebook pagination.")
        if "next" not in paging:
            return sorted(posts.values(), key=lambda p: (p["published_at"], p["id"]), reverse=True)
        cursors = paging.get("cursors")
        after = cursors.get("after") if isinstance(cursors, dict) else None
        if (not isinstance(paging["next"], str) or not paging["next"]
                or not isinstance(after, str) or not re.fullmatch(r"[A-Za-z0-9_./+=-]{1,2048}", after)
                or token in after or after in seen):
            raise ValueError("Missing, unsafe or repeated Facebook cursor.")
        seen.add(after)
        params["after"] = after
    raise ValueError("Facebook pagination limit reached. Retry a smaller time window.")
