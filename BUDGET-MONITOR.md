# County budget monitoring and recovery

The existing meeting and nightly workflows rebuild the site and compare every warrant table with a second PDF extraction before publishing. The budget monitor is read-only. It compares the live page and data with Git and checks Kansas for missing, revised or newly published filings. A failed check never replaces the last reviewed budget.

## Activation after approval

1. Review the branch and preview, then merge through the normal release process. Confirm the Pages deployment serves the updated tracker. Keep the current Worker version available for rollback.
2. Create an independent Healthchecks check for 6:30 a.m. America/Chicago daily with a 60-minute grace period and an alert recipient. Store its private ping URL as GCW_BUDGET_HEALTHCHECK_URL in GitHub Actions and BUDGET_HEALTHCHECK_URL in the existing Cloudflare Worker. Never commit the URL.
3. Manually run Check county budget filings on main. Require a passing run and a received heartbeat before enabling its schedule. Confirm the existing dispatch token can invoke that workflow.
4. Run node tests/budget-worker.mjs, review the Worker diff and deploy the existing Worker from cloudflare/facebook-refresh using its usual account. The two UTC half-hour triggers cover daylight and standard time. Only the 06:30 Chicago invocation dispatches.
5. Verify the first scheduled GitHub run, the live budget page, the heartbeat and both existing jobs. Test missing-ping notifications separately in Healthchecks.

## New or changed filing

A new or changed state document raises an alert and is retained in the county-budget-candidates workflow artifact for 30 days. Inspect the run before acting. Network, markup, digest and document failures are also alerts. An explicitly empty 2027 directory is a successful pending check.

1. Download the candidate into a review branch. Confirm county, budget year, signed adoption, version and expenditure and levy totals against the printed certificate. Exclude library, fire and township documents. Keep superseded PDFs, text and their source records under a separate archive outside the live year directories.
2. Save the approved file in docs/budgets/YYYY/adopted-budget.pdf. Regenerate text/budgets/YYYY/adopted-budget.txt with pdftotext -layout -enc UTF-8. Add the recorded source fields to data/budget-sources.json with retrieved date, SHA-256 for PDF and text_sha256 for extracted text, certificate_levy and any reviewed mill rates. Recheck any earlier actuals from this filing and update reviewedDocuments in data/budget-funds.json only after confirming the values against the replacement. Update the next year's directory in scripts/monitor_budgets.py.
3. Run python scripts/budget.py, inspect the review list and changes, then python scripts/build.py, python scripts/budget.py --verify --check, python scripts/check_site.py and python -m pytest tests/test_budget.py tests/test_budget_reconciliation.py -q. Confirm the prior-year actuals use the correct reporting year and clear pending language only with a verified filing.
4. Review and merge through the normal release process. Re-run the monitor after Pages catches up. On a faulty release revert the release commit, verify the last good data and restore the prior Worker version if needed.

## Outstanding review

The 88 existing exceptions remain itemized in data/budget-review.json. These include 82 detail checks, five budget checks and an unprinted 2019 County General amount. Keep unavailable amounts unknown. Obtain clarification from the clerk before assigning a value to the blank row. The Landfill to Waste Disposal mapping remains provisional. The monitor does not obtain audit reports, pre-2022 budgets or amendments outside the watched directories.
