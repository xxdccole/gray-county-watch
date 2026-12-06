"""Report the GitHub Actions run result without logging the ping secret."""

import os
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

url = os.environ["HEALTHCHECK_URL"].rstrip("/")
parsed = urlsplit(url)
if parsed.scheme != "https" or parsed.netloc != "hc-ping.com" or not parsed.path or parsed.query or parsed.fragment:
    raise SystemExit("Configure the Healthchecks ping URL secret.")
if os.environ["RESULT"] != "success":
    url += "/fail"
run = f'{os.environ["GITHUB_SERVER_URL"]}/{os.environ["GITHUB_REPOSITORY"]}/actions/runs/{os.environ["GITHUB_RUN_ID"]}'
try:
    with urlopen(Request(url, data=run.encode(), method="POST"), timeout=15) as response:
        if response.read().strip() != b"OK":
            raise ValueError()
except Exception:
    raise SystemExit("Healthchecks did not acknowledge the result.") from None
