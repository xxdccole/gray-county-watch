# Gray County Watch

## Before merging a pull request

- Run the relevant tests locally. Add a regression test for each bug fix.
- Wait for both jobs in `.github/workflows/tests.yml` to succeed on the current PR head. The job names are `Site and data` and `JavaScript and Chromium`. Check again after a new commit or base update. Treat missing, cancelled or skipped results as unverified.
- If a check fails, inspect its log, fix the cause and rerun the tests. Keep the existing coverage and report any unresolved failure.
- No separate reviewer approval is required. Merge only within the scope authorized by the owner, using the verified head SHA.
- Report the commit and link to the test run. For a release, verify the Pages deployment and affected public pages separately.
