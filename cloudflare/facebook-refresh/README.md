# Gray County Watch cloud jobs

GitHub Actions schedules the Facebook refresh independently at minute 37 of every hour. Scheduled runs can start late. Run **Refresh Facebook posts** on `main` for an immediate check. Only changes to the four newest eligible posts trigger a build and publication. The homepage omits the December 3, 2026 placeholder by post ID. The original remains on Facebook.

The optional Cloudflare Worker dispatches the jobs below when deployed. All times below are in America/Chicago, including daylight saving time.

| GitHub Actions workflow | Schedule | What it does |
| --- | --- | --- |
| Scrape county meetings | 6 a.m. daily | Downloads public county meeting listings and PDFs, rebuilds and checks the archive, then verifies the live homepage and schedule. |
| Refresh Facebook posts | 8 a.m. and 8 p.m. daily | Additional checks using the same workflow as the hourly schedule. |

All runs use the existing GitHub Pages site and send completion or failure signals to Healthchecks. The separate overnight rebuild already in GitHub Actions still runs from existing data.

## 1. Create the two Healthchecks monitors

Create two checks in [Healthchecks.io](https://healthchecks.io/) and attach your email or other notification integration to both. Choose cron scheduling and the America/Chicago time zone.

| Check | Cron | Grace period |
| --- | --- | --- |
| County meeting scraper | `0 6 * * *` | 60 minutes |
| Facebook refresh | `0 8,20 * * *` | 30 minutes |

Keep both ping URLs private. A workflow failure or rejected dispatch sends a failure signal. If a job never starts or never reports a result, the missing success ping triggers the alert after the grace period.

## 2. Add the GitHub Actions secrets

In the [repository's Actions secrets](https://github.com/xxdccole/gray-county-watch/settings/secrets/actions), add:

| Secret | Value |
| --- | --- |
| `GCW_PUBLISH_TOKEN` | Fine-grained GitHub token scoped to this repository with **Contents: Read and write**, owned by an account that can push to `main` and trigger GitHub Pages. The built-in Actions token does not trigger a branch-source Pages deployment. |
| `GCW_FACEBOOK_PAGE_TOKEN` | Read-capable [Meta Page access token](https://developers.facebook.com/docs/graph-api/reference/page/) for Gray County Watch, with `pages_read_engagement` and any Page access Meta requires for your app. |
| `GCW_COUNTY_HEALTHCHECK_URL` | The county meeting scraper check's ping URL. |
| `GCW_HEALTHCHECK_URL` | The Facebook refresh check's ping URL. |

## 3. Test both workflows and deploy the scheduler

From [GitHub Actions](https://github.com/xxdccole/gray-county-watch/actions), run **Scrape county meetings** and **Refresh Facebook posts** on `main`, one at a time. Confirm the live verification step and the corresponding Healthchecks success ping. If the county site presents a Cloudflare challenge, the scraper stops before publication and the workflow alerts. Verify that the GitHub-hosted runner can reach the public county site before retiring the existing intake task.

From this directory in your local checkout, sign in to the intended Cloudflare account and deploy the same Worker for both jobs:

```sh
npx wrangler login
npx wrangler deploy
npx wrangler secret put GITHUB_DISPATCH_TOKEN
npx wrangler secret put COUNTY_HEALTHCHECK_URL
npx wrangler secret put HEALTHCHECK_URL
```

Use a separate fine-grained GitHub token scoped to this repository with **Actions: Read and write** for `GITHUB_DISPATCH_TOKEN`. Enter the county and Facebook ping URLs at their respective prompts. The Worker has no public HTTP route.

Verify dispatches in the GitHub Actions history. Hourly Facebook runs also ping Healthchecks, so a healthy monitor alone does not prove Cloudflare dispatched a run. Disable the old Windows county intake task if it is still active. The Codex Facebook schedule is already paused.
