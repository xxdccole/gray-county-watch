"""Offline tests. The transport is replaced before any request is made."""
import base64
import io
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import context_scrape as ctx

URL = "https://www.grayco.org/meetings"


def response(**fields):
    return io.BytesIO(json.dumps({"url": URL, **fields}).encode())


def output(data, **fields):
    return dict(requested=True, success=True, data=data, **fields)


class Fallback(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, CONTEXT_DEV_API_KEY="offline-only", CONTEXT_DEV_MAX_FALLBACKS="10"))
        self.enterContext(patch.object(ctx, "_used", 0))
        self.send = self.enterContext(patch.object(ctx._http, "open"))

    def test_missing_key(self):
        os.environ.pop("CONTEXT_DEV_API_KEY")
        with self.assertRaises(ctx.ScrapeError):
            ctx.scrape(URL, {"html": True})
        self.send.assert_not_called()

    def test_combined_outputs(self):
        schema = {"type": "object", "properties": {"Item_ID": {"type": ["integer", "null"]}},
                  "additionalProperties": False}
        self.send.return_value = response(json=output({}), highlights=output([]),
                                          product=output({"isProductPage": False, "product": None}),
                                          parsed=output({"reviews": []}, type="google-maps-reviews"),
                                          isPartial=True)
        result = ctx.scrape("https://maps.google.com/?cid=123",
                            dict(json=True, highlights=True, product=True, parsed=True, markdown=True),
                            jsonParams={"schema": schema}, highlightsParams={"query": "plans"},
                            productParams={"dedupeImages": True},
                            parseParams=dict(type="prebuilt", parser="google-maps-reviews", sort="oldest", limit=1))
        req = self.send.call_args.args[0]
        self.assertEqual((req.full_url, req.get_method()), (ctx.ENDPOINT, "POST"))
        self.assertEqual(req.get_header("Authorization"), "Bearer offline-only")
        self.assertEqual(json.loads(req.data)["jsonParams"]["schema"], schema)
        self.assertEqual(ctx.records(result), [])
        self.assertTrue(result["isPartial"])
        self.assertFalse(result["markdown"]["success"])
        self.assertIsNone(result["product"]["data"]["product"])
        self.assertFalse(result["images"]["requested"])

    def test_validation(self):
        for args in (dict(formats={"highlights": True}, highlightsParams={"query": "x"}, zdr="enabled"),
                     dict(formats={"parsed": True}, parseParams={"type": "prebuilt", "parser": "google-maps",
                                                                  "rules": []}),
                     dict(formats={"json": True}, jsonParams={"schema": {"type": "array"}})):
            with self.assertRaises(ValueError):
                ctx.scrape(URL, **args)
        self.send.assert_not_called()

    def test_pdf_retry(self):
        data = b"%PDF-1.7\n%%EOF"
        value = {"base64": base64.b64encode(data).decode(), "contentType": "application/pdf"}
        self.send.side_effect = [TimeoutError(), TimeoutError(), response(bytes=output(value))]
        with patch.object(ctx.time, "sleep") as sleep:
            self.assertEqual(ctx.recover(URL, {"www.grayco.org"}, rendered=False, cap=100, pdf=True)[3], data)
        self.assertEqual([c.args[0] for c in sleep.call_args_list], [1, 2])

    def test_fail_closed(self):
        for r in [response(html=output("")), response(html=output("data"), isPartial=True),
                  response(html=output("data"), url="https://other.example"), response(html=output("oversize")),
                  response(html=output("<title>Just a moment")), io.BytesIO(b"invalid")]:
            self.send.return_value = r
            self.assertIsNone(ctx.recover(URL, {"www.grayco.org"}, rendered=True, cap=5))
        self.send.reset_mock()
        self.assertIsNone(ctx.recover(URL, {"different.host"}, rendered=True, cap=50))
        os.environ["CONTEXT_DEV_MAX_FALLBACKS"] = "0"
        self.assertIsNone(ctx.recover(URL, {"www.grayco.org"}, rendered=True, cap=50))
        self.send.assert_not_called()

    def test_browser_first(self):
        import asyncio
        # Parsing isn't invoked for this upcoming listing. Isolate the optional HTML dependency.
        with patch.dict(sys.modules):
            if not __import__("importlib.util").util.find_spec("bs4"):
                from unittest.mock import MagicMock
                sys.modules["bs4"] = MagicMock()
            import scrape
            with patch.object(scrape, "browser_listing", new_callable=AsyncMock) as primary:
                primary.return_value = "<html>primary</html>"
                self.assertEqual(asyncio.run(scrape.goto(object(), URL)), primary.return_value)
                self.send.assert_not_called()
                primary.side_effect = scrape.CloudflareBlocked()
                self.send.return_value = response(html=output("<html>fallback</html>"))
                self.assertEqual(asyncio.run(scrape.goto(object(), URL)), "<html>fallback</html>")
                self.send.assert_called_once()


if __name__ == "__main__":
    unittest.main()
