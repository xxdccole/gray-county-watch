"""Server-only Context.dev REST client. No collector credentials or cookies are forwarded."""
import base64
import http.client
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

ENDPOINT = "https://api.context.dev/v1/web/scrape"
FORMATS = "html markdown screenshot images bytes parsed json highlights product".split()
PAGE = {"emails", "phone-numbers", "links"}
SORT = {"newest", "oldest", "relevant", "highest", "lowest"}


class ScrapeError(RuntimeError):
    pass


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None  # never forward the bearer token to another origin


_http = urllib.request.build_opener(_NoRedirect)


def configured():
    return bool(os.getenv("CONTEXT_DEV_API_KEY", "").strip())


def _validate(body):
    f = body["formats"]
    if not any(f.values()) or set(f) - set(FORMATS) or any(type(v) is not bool for v in f.values()):
        raise ValueError("Select one or more supported formats")
    if f.get("json"):
        p = body.get("jsonParams", {})
        schema = p.get("schema")
        if not isinstance(schema, dict) or schema.get("type") != "object" or len(
                json.dumps(schema, ensure_ascii=False, separators=(",", ":"))) > 50000:
            raise ValueError("Expected an object schema up to 50000 characters")
        if len(p.get("instructions", "")) > 2000:
            raise ValueError("Instructions too long")
    if f.get("highlights"):
        p = body.get("highlightsParams", {})
        q, n = p.get("query"), p.get("maxCharacters", 4000)
        if (not isinstance(q, str) or not q.strip() or len(q) > 2000 or type(n) is not int
                or not 100 <= n <= 20000 or body.get("zdr") == "enabled"):
            raise ValueError("Invalid highlights options or incompatible ZDR")
    if f.get("parsed"):
        p = body.get("parseParams", {})
        if p.get("type", "custom") == "custom":
            if not p.get("rules") or "parser" in p:
                raise ValueError("Custom parsing needs CSS rules")
        elif p.get("type") == "prebuilt" and p.get("parser") and "rules" not in p:
            if p["parser"] not in PAGE and body["sharedParams"].get("profile"):
                raise ValueError("Parser incompatible with browser profiles")
            if p["parser"] == "google-maps-reviews":
                n = p.get("limit", 100)
                if type(n) is not int or not 1 <= n <= 1000 or p.get("sort", "relevant") not in SORT:
                    raise ValueError("Invalid Maps review sort or limit")
        else:
            raise ValueError("Use a prebuilt parser without rules or custom CSS rules")


def scrape(url, formats, *, maxAgeMs=21600000, sharedParams=None, **options):
    """Pass REST names unchanged, including arbitrary schema and parser keys.

    Return the full envelope, including requested/success/data, parsed.type,
    isPartial and provider errors. A successful empty array is still a result.
    """
    key = os.getenv("CONTEXT_DEV_API_KEY", "").strip()
    if not key:
        raise ScrapeError("CONTEXT_DEV_API_KEY is unset")
    body = dict(url=url, formats=formats, maxAgeMs=maxAgeMs,
                sharedParams={"country": "US", **(sharedParams or {})}, **options)
    body.setdefault("timeoutOpts", {"milliseconds": 60000, "behavior": "return-partial"})
    _validate(body)
    req = urllib.request.Request(ENDPOINT, json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode(),
                                 {"Authorization": "Bearer " + key, "Content-Type": "application/json"})
    for attempt in range(3):
        try:
            with _http.open(req, timeout=60) as response:
                limit = 100 * 1024 * 1024
                raw = response.read(limit + 1)
                if len(raw) > limit:
                    raise ScrapeError("Response exceeds 100 MiB")
                result = json.loads(raw)
            if not isinstance(result, dict):
                raise ScrapeError("Invalid scrape response")
            for name in FORMATS:
                if not formats.get(name):
                    result[name] = {"requested": False, "success": None, "data": None}
                elif not isinstance(result.get(name), dict) or result[name].get("requested") is not True:
                    result[name] = {"requested": True, "success": False, "data": None,
                                    "error_code": "MISSING_OUTPUT"}
                    result["isPartial"] = True
            result.setdefault("isPartial", False)
            return result
        except urllib.error.HTTPError as exc:
            exc.close()
            error = f"Context HTTP {exc.code}"
            if exc.code not in (408, 429, 500, 502, 503, 504):
                raise ScrapeError(error) from None
        except (OSError, http.client.HTTPException):
            error = "Context transport failed"
        except ValueError:
            raise ScrapeError("Invalid Context JSON") from None
        if attempt < 2:
            time.sleep(2 ** attempt)
    raise ScrapeError(error)


def records(result):
    """Read a parsed collection without discarding product or other sibling metadata in result."""
    parsed = result.get("parsed") or {}
    kind, data = parsed.get("type"), parsed.get("data")
    if not parsed.get("success") or not isinstance(data, dict):
        return data if parsed.get("success") else None
    field = {"google-maps": "results", "tiktok-feed": "videos", "tiktok-comments": "comments",
             "tiktok-followers": "users", "tiktok-following": "users", "tiktok-user-search": "users"}.get(kind)
    if (kind or "").endswith("-reviews"):
        field = "reviews"
    return data.get(field) if field else data


def challenged(data):
    head = data[:8192].lower()
    return any(x in head for x in (b"<title>just a moment", b"cf-challenge", b"<title>attention required",
                                    b"enable javascript and cookies to continue", b"<title>access denied"))


_lock = threading.Lock()
_used = 0


def recover(url, hosts, *, rendered, cap, pdf=False):
    """Conservative automatic fallback for failed public sources. None keeps the primary failure."""
    global _used
    if not configured():
        return None
    try:
        target = urllib.parse.urlsplit(url)
        if (target.scheme not in ("https", "http") or not target.hostname or target.username is not None
                or target.netloc.lower() not in hosts or "\\" in url):
            return None
        with _lock:
            if _used >= int(os.getenv("CONTEXT_DEV_MAX_FALLBACKS", "10")):
                print("Context fallback limit reached", file=sys.stderr)
                return None
            _used += 1
        name = "html" if rendered else "bytes"
        result = scrape(url, {name: True})
        out = result[name]
        final = result["url"]
        dest = urllib.parse.urlsplit(final)
        if (dest.path.rstrip("/") != target.path.rstrip("/") or dest.netloc.lower() != target.netloc.lower() or dest.scheme not in (target.scheme, "https")
                or out.get("success") is not True or result["isPartial"]):
            raise ScrapeError("partial, failed or redirected output")
        value = out["data"]
        if rendered:
            data, mime = value.encode(), "text/html"
        else:
            data, mime = base64.b64decode(value["base64"], validate=True), value["contentType"]
        if (len(data) > cap or not data.strip() or challenged(data) or not isinstance(mime, str)
                or (pdf and not (data.startswith(b"%PDF-") and b"%%EOF" in data[-2048:]))):
            raise ScrapeError("empty, blocked, oversized or invalid document")
        print(f"Context fallback recovered {name} from {target.hostname}", file=sys.stderr)
        return 200, final, mime, data
    except (ScrapeError, KeyError, ValueError, TypeError, AttributeError) as exc:
        print("Context fallback unavailable:", str(exc) if isinstance(exc, ScrapeError) else "invalid output",
              file=sys.stderr)
        return None
