# Gray County Watch Facebook refresh

Cloudflare Workers dispatches the GitHub Actions workflow at 8 a.m. and 8 p.m. America/Chicago. GitHub runs the Python refresh and verifies the Facebook section on the live GitHub Pages site. The Worker has no public HTTP route.

Configure a Healthchecks.io check with cron schedule `0 8,20 * * *`, time zone America/Chicago, and a 30-minute grace period. Enable an email or other notification integration. A dispatch or workflow failure sends an immediate failure signal. A missed run or missing completion signals after the grace period.

Add these GitHub Actions repository secrets:

- `GCW_FACEBOOK_PAGE_TOKEN` — Meta Page access token with read access for Gray County Watch.
- `GCW_PUBLISH_TOKEN` — fine-grained GitHub token restricted to this repository with Contents read/write. It must belong to a user who can publish to the Pages source branch. GitHub's built-in workflow token does not trigger a branch-source Pages deployment.
- `GCW_HEALTHCHECK_URL` — the check's private Healthchecks ping URL.

From this directory, with Wrangler authenticated to the intended Cloudflare account:

```sh
npx wrangler deploy
npx wrangler secret put GITHUB_DISPATCH_TOKEN
npx wrangler secret put HEALTHCHECK_URL
```

Use a repository-scoped GitHub token with Actions write for `GITHUB_DISPATCH_TOKEN`. Use the same check's private ping URL for `HEALTHCHECK_URL`.

Run **Refresh Facebook posts** manually on GitHub Actions to verify Meta access, live site verification, and the success ping. For a Cloudflare end-to-end test, run the scheduled handler with a Chicago 8 a.m. or 8 p.m. timestamp using Wrangler's local scheduled-event test. Confirm the workflow is dispatched and the check records a success. Then turn off the legacy Codex schedule to avoid overlapping refreshes.
