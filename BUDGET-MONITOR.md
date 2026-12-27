# County budget monitoring and recovery

GitHub Actions runs the budget monitor at 12:47 UTC daily. The meeting intake and nightly rebuild update the tracker from new minutes. The monitor discovers the next state directory, compares PDF hashes, and prepares new filings in a temporary checkout. It publishes a new year only after the certificate, levy, fund totals, payments, site and tests pass. Replacements and failed checks require review. No routine manual push is necessary.

GitHub Actions records failures. For an independent missed-run alarm, configure GCW_BUDGET_HEALTHCHECK_URL in GitHub with a daily 12:47 UTC check and a 90-minute grace period. The optional Cloudflare half-hour trigger is a scheduling alternative. Disable the GitHub cron before enabling that trigger to avoid duplicate checks.

## Exceptions

Candidate files remain in the county-budget-candidates artifact for 30 days. Review new or revised documents that fail automatic checks as follows.

1. Download the candidate into a review branch. Confirm county, budget year, signed adoption, version and expenditure and levy totals against the printed certificate. Exclude library, fire and township documents. Keep superseded PDFs, text and their source records under a separate archive outside the live year directories.
2. Save the approved file in docs/budgets/YYYY/adopted-budget.pdf. Regenerate text/budgets/YYYY/adopted-budget.txt with pdftotext -layout -enc UTF-8. Add the recorded source fields to data/budget-sources.json with retrieved date, SHA-256 for PDF and text_sha256 for extracted text, certificate_levy and any reviewed mill rates. Recheck any earlier actuals from this filing and update reviewedDocuments in data/budget-funds.json only after confirming the values against the replacement.
3. Run python scripts/budget.py, inspect the review list and changes, then python scripts/build.py, python scripts/budget.py --verify --check, python scripts/check_site.py and python -m pytest tests/test_budget.py tests/test_budget_reconciliation.py -q. Confirm the prior-year actuals use the correct reporting year and clear pending language only with a verified filing.
4. Review and merge through the normal release process. Re-run the monitor after Pages catches up. On a faulty release revert the release commit, verify the last good data and restore the prior Worker version if needed.

## Outstanding review

The 90 existing exceptions remain itemized in data/budget-review.json. These include 82 detail checks, seven budget checks and an unprinted 2019 County General amount. Keep unavailable amounts unknown. Obtain clarification from the clerk before assigning a value to the blank row. The Landfill to Waste Disposal mapping remains provisional. The monitor does not obtain audit reports, pre-2022 budgets or amendments outside the watched directories.
