#!/usr/bin/env python3
"""Refresh the homepage cards from the Gray County Watch Graph API feed."""
import argparse
from datetime import datetime
import http.client
import json
import os
from pathlib import Path
import re
import sys
from textwrap import shorten
from urllib.parse import parse_qs, urlencode, urlsplit, urlunsplit
from zoneinfo import ZoneInfo

PAGE = "1256398677565776"
PUBLIC_PROFILE = "61594586913880"
API_VERSION = "v27.0"
CONFIG = Path(__file__).resolve().parents[1] / "data/site-config.json"
FIELDS = "id,from,created_time,is_published,is_hidden,privacy,targeting,parent_id,status_type,permalink_url"
ORIGINAL_TYPES = {"mobile_status_update", "added_photos", "added_video", "published_story"}
# Retire the Dec 3, 2026 placeholder from the homepage only. The public
# permalink may use a different Page ID from the API's app-scoped ID.
EXCLUDED_POST_IDS = {"122135443563486230"}


def excluded(post):
    if post["id"].rsplit("_", 1)[-1] in EXCLUDED_POST_IDS:
        return True
    url = urlsplit(post.get("permalink_url") or "")
    if url.path == "/permalink.php":
        return any(item in EXCLUDED_POST_IDS for item in parse_qs(url.query).get("story_fbid", []))
    return url.path.rstrip("/").rsplit("/", 1)[-1] in EXCLUDED_POST_IDS


def graph(token, path, **parameters):
    # A fixed host and no redirect handling keep the bearer token on Meta's API.
    connection = http.client.HTTPSConnection("graph.facebook.com", timeout=30)
    try:
        connection.request("GET", f"/{API_VERSION}/{path}?{urlencode(parameters)}",
                           headers={"Authorization": f"Bearer {token}"})
        response = connection.getresponse()
        if response.status != 200:
            stage = "published posts" if path.endswith("/published_posts") else "Page" if path == PAGE else "post details"
            codes = [f"HTTP {response.status}"]
            try:
                error = json.loads(response.read(65536)).get("error", {})
                for field in ("code", "error_subcode"):
                    value = error.get(field)
                    if type(value) is int:
                        codes.append(f"{field} {value}")
            except (ValueError, AttributeError):
                pass
            raise ValueError(f"Graph API {stage} request failed ({', '.join(codes)}).")
        result = json.loads(response.read())
        if not isinstance(result, dict) or "error" in result:
            raise ValueError("Graph API returned an invalid response.")
        return result
    finally:
        connection.close()


def eligible(post):
    if post.get("parent_id") or post.get("status_type") == "shared_story":
        return False
    required = {"id", "from", "is_hidden", "is_published", "privacy", "status_type"}
    if not required <= post.keys():
        raise ValueError("Graph API omitted metadata needed to verify a post.")
    if post["from"].get("id") != PAGE:
        return False
    if post["is_published"] is not True or post["is_hidden"] is not False:
        return False
    if post["privacy"].get("value") != "EVERYONE" or post.get("targeting"):
        return False
    if post["status_type"] not in ORIGINAL_TYPES:
        raise ValueError("Graph API returned an unrecognized post type.")
    if not re.fullmatch(PAGE + r"_\d+", post["id"]):
        raise ValueError("Graph API returned an invalid Page post ID.")
    return True


def clean_link(raw):
    url = urlsplit(raw)
    if url.scheme != "https" or url.netloc not in {"www.facebook.com", "facebook.com"}:
        raise ValueError("Graph API returned a non-Facebook permalink.")
    if url.path == "/permalink.php":
        query = parse_qs(url.query)
        ids = query.get("story_fbid", [])
        owners = query.get("id", [])
        if len(owners) != 1 or owners[0] not in {PAGE, PUBLIC_PROFILE} or len(ids) != 1 or not re.fullmatch(r"[a-zA-Z0-9]+", ids[0]):
            raise ValueError("Graph API returned an invalid Facebook permalink.")
        clean_query = urlencode({"story_fbid": ids[0], "id": owners[0]})
    elif re.fullmatch(r"/[a-zA-Z0-9.]+/posts/[a-zA-Z0-9]+/?", url.path):
        clean_query = ""
    else:
        raise ValueError("Graph API returned an unsupported Facebook permalink.")
    return urlunsplit(("https", "www.facebook.com", url.path, clean_query, ""))


def timestamp(post):
    value = datetime.fromisoformat(post["created_time"])
    if value.utcoffset() is None:
        raise ValueError("Graph API returned a timestamp without a time zone.")
    return value


def card(post):
    message = post.get("message", "")
    # Excerpts are plain text. The site renderer escapes them before inserting HTML.
    lines = [" ".join(re.sub(r"https?://\S+", "", line).split()) for line in message.splitlines()]
    # Facebook can return literal Markdown emphasis. Keep the words as plain text.
    lines = [re.sub(r"\*\*([^*]+)\*\*", r"\1", line).strip() for line in lines]
    lines = [line for line in lines if line]
    title = shorten(lines[0], width=82, placeholder="…") if lines else "Gray County Watch on Facebook"
    # Omit a separate headline from the excerpt only if it fit in full.
    body = lines[1:] if len(lines) > 1 and title == lines[0] else lines
    return {
        "date": timestamp(post).astimezone(ZoneInfo("America/Chicago")).date().isoformat(),
        "title": title,
        "summary": shorten(" ".join(body), width=240, placeholder="…") if body else "Open the original Facebook post.",
        "url": clean_link(post["permalink_url"]),
    }


def collect(token):
    page = graph(token, PAGE, fields="id,is_published")
    if page.get("id") != PAGE or page.get("is_published") is not True:
        raise ValueError("Could not verify the published Gray County Watch Page.")

    candidates = {}
    cursors = set()
    params = {"fields": FIELDS, "limit": 100}
    while True:
        result = graph(token, f"{PAGE}/published_posts", **params)
        for post in result["data"]:
            if eligible(post) and not excluded(post):
                candidates[post["id"]] = post
        paging = result.get("paging", {})
        if not paging.get("next"):
            break
        after = paging["cursors"]["after"]
        if after in cursors:
            raise ValueError("Graph API repeated a pagination cursor.")
        cursors.add(after)
        params["after"] = after

    newest = sorted(candidates.values(), key=lambda post: (timestamp(post), post["id"]), reverse=True)[:4]
    if len(newest) != 4:
        raise ValueError("Fewer than four public original posts could be verified.")
    posts = []
    for candidate in newest:
        post = graph(token, candidate["id"], fields=f"{FIELDS},message")
        if not eligible(post) or excluded(post):
            raise ValueError("Post details failed the public original-post check.")
        if post["id"] != candidate["id"]:
            raise ValueError("Post ID differs between listing and details.")
        # Keep the displayed date consistent with the published feed's ordering.
        posts.append(card({**post, "created_time": candidate["created_time"]}))
    return posts


def page_token():
    token = os.environ.get("GCW_FACEBOOK_PAGE_TOKEN", "").strip()
    if not token and sys.platform == "win32":
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
                token = winreg.QueryValueEx(key, "GCW_FACEBOOK_PAGE_TOKEN")[0].strip()
        except FileNotFoundError:
            pass
    if not token:
        raise ValueError("GCW_FACEBOOK_PAGE_TOKEN is missing. Configure the read-only Page token.")
    return token


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="Update facebookPosts in the local site config.")
    args = parser.parse_args()
    try:
        posts = collect(page_token())
        before = CONFIG.read_text(encoding="utf-8")
        config = json.loads(before)
        if config["facebookPosts"] == posts:
            print("Verified four posts. No changes.")
            return 0
        if args.write:
            marker = re.search(r'^  "facebookPosts": ', before, re.MULTILINE)
            if marker is None:
                raise ValueError("Could not locate facebookPosts in the site config.")
            _, length = json.JSONDecoder().raw_decode(before[marker.end():])
            formatted = json.dumps(posts, ensure_ascii=False, indent=2).replace("\n", "\n  ")
            updated = before[:marker.end()] + formatted + before[marker.end() + length:]
            config["facebookPosts"] = posts
            if json.loads(updated) != config:
                raise ValueError("Site config verification failed.")
            CONFIG.write_bytes(updated.encode("utf-8"))
        print("Verified four posts. " + ("Updated site config." if args.write else "Update available."))
        return 0
    except (ValueError, KeyError, TypeError, AttributeError, OSError, http.client.HTTPException) as error:
        # API payloads and post text never go to logs.
        detail = str(error) if type(error) is ValueError else type(error).__name__
        print(f"Facebook refresh failed: {detail}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
