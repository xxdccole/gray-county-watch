# Authorized Cloudflare pilot deployment — separate session handoff

**Prefer the existing Stepwise/GCW Wrangler login on the owner's Windows PC.** No new API token or GitHub deployment environment is necessary for that route. The cloud workspace cannot access the owner's local credential store. No pilot is currently deployed.

## Preferred: existing local deployment

Use a fresh checkout on the same PC and Windows user account that deployed Stepwise. Verify the intended account ID in the Cloudflare dashboard and replace the placeholder (not a secret):

```powershell
git clone --branch feature/shared-kdot-public-intake --single-branch https://github.com/xxdccole/gray-county-watch.git gcw-kdot-pilot-local
cd gcw-kdot-pilot-local
node .\cloudflare\public-source-intake\deploy-pilot-local.mjs --account <ACCOUNT_ID>
```

This is a read-only/preflight command: it runs Node tests, checks the existing Wrangler identity against the specific account, performs a dry-run, and checks R2 and Worker availability. It installs/uses the pinned Wrangler release through npx without requesting a new credential. If it succeeds, the same command with `--apply` creates the isolated R2 Standard bucket and deploys the pilot Worker. It refuses to overwrite an existing pilot bucket or Worker; it aborts on ambiguity, account conflict, R2 unavailability, invalid configuration, or a failed build. It never enables a cron or public route or creates a token. Do not activate billing, accept terms or grant broader access if preflight fails; inspect and resolve on the owner PC first. If authentication has expired, use the normal local Wrangler sign-in instead of sharing credentials. After apply, verify private bindings/routes in the dashboard, set the separate pilot Healthchecks secret if available, and use the live acceptance checks in README Gate 2.

```powershell
node .\cloudflare\public-source-intake\deploy-pilot-local.mjs --account <ACCOUNT_ID> --apply
```

The local bootstrap wrapper is unit-tested with fake CLI responses, not verified against the owner's local Wrangler login, account or live Cloudflare R2. If any step fails, stop; do not blindly rerun a partial deployment. No production schedule or data publication is authorized by this script.

## Alternative: scoped GitHub deployment environment

Use this only if the owner prefers CI credentials instead of the existing local login. The original secure setup below is unchanged. It requires one-time owner setup through Cloudflare and GitHub and does not disclose a token to ChatGPT.

## Owner setup (only in the intended existing Cloudflare account)

1. Verify the existing GCW/GRRR Cloudflare projects are visible. Do not grant access to them or change them.
2. Create the isolated **private** R2 Standard bucket `gcw-public-source-intake-pilot`, only if R2 is already active and no new paid plan/terms are required. Keep public development URLs and custom domains disabled.
3. Create a blank Worker named `gcw-public-source-intake-pilot`. Remove/disable its public workers.dev route, preview URLs and any schedule. No existing Worker should be modified. If the dashboard does not permit setup without public exposure or billing activation, stop and reassess with owner.
4. Create a short-lived Cloudflare API token with **Editor only for that specific existing pilot Worker**, plus only the minimum metadata read permission needed by Wrangler for the specific account/bucket binding. Do not grant DNS, zones, existing Workers, account-wide Workers edit/admin, or R2 data edit. If the account cannot issue a per-Worker scoped token or binding requires greater authority, stop; use the account owner's local Wrangler login and pilot config rather than broadening persistent CI access. Cloudflare docs: https://developers.cloudflare.com/workers/authorization/ and https://developers.cloudflare.com/workers/authorization/workers/. The owner provisions the bucket directly; CI won't create or delete buckets.
5. In GCW repository [GitHub Environments](https://github.com/xxdccole/gray-county-watch/settings/environments), create environment `gcw-kdot-pilot`. Restrict deployment branches to the exact branch `feature/shared-kdot-public-intake`; enable required reviewer/approval protection if available. Store environment secrets `CLOUDFLARE_API_TOKEN` (scoped token) and `CLOUDFLARE_ACCOUNT_ID` (intended account). Do not paste credentials into chat, PRs, files, logs or repository-wide secrets.
6. Tell the operator that setup is ready. After explicit approval of this one deployment, commit the dedicated `PILOT_DEPLOY_REQUEST.md` marker to the pilot branch. Its addition is the only branch push trigger for this pilot deployment workflow. The marker is intentionally absent at initial PR creation. A new workflow's manual dispatch requires it to exist on the default branch; this branch-only trigger avoids merging the draft prematurely.

## Workflow and after-deployment checks

The pilot job runs offline tests, verifies its dedicated config does not include routes or cron, performs a pinned Wrangler dry-run, then deploys that isolated Worker with scoped environment secrets. The action has read-only GitHub permissions, does not persist checkout credentials, and neither provisions nor deletes resources. No other branch or source change triggers it. Manual dispatch is also restricted to the pilot branch and explicit approval input. UI environment protection is separate from branch/code review and should not be waived if offered.

After success: verify Worker name, binding to the private pilot bucket, no public routes/URLs and no cron. Configure the separate Healthchecks secret only in the pilot Worker. Obtain KDOT confirmation/supported endpoint if automated access is denied. Run a single temporary scheduled event as described in README Gate 2; inspect CPU/runtime, status, archive and alerts; remove temporary schedule. **Do not** enable production or publish mileage until live and semantic acceptance gates pass. Revoke/expire the temporary pilot token after the deployment; no token necessary for scheduled execution.

If any step would involve billing, broader credentials, an existing Worker, or enabling public routes, stop and obtain owner approval.
