#!/usr/bin/env node
// Isolated, one-time Cloudflare synthetic smoke test. No KDOT requests.
import { mkdtempSync, readFileSync, writeFileSync, rmSync } from 'node:fs';
import { dirname, resolve, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { randomUUID, createHash } from 'node:crypto';
import { PILOT, parseArgs, verifyConfig, hasAccount, makeRunner } from './deploy-pilot-local.mjs';
import { fixtureText, cronForEpoch } from './pilot-smoke.mjs';
const DIR = dirname(fileURLToPath(import.meta.url));
export const configFor = (plan, cleanup = false) => {
  const base = `name = "${PILOT}"
main = "../intake.mjs"
compatibility_date = "2026-12-06"
workers_dev = false
preview_urls = false
[[r2_buckets]]
binding = "PUBLIC_SOURCE_ARCHIVE"
bucket_name = "${PILOT}"
`;
  return cleanup ? base + '\n[triggers]\ncrons = []\n' : base +
    '\n[observability]\nenabled = true\n[observability.logs]\ninvocation_logs = true\nhead_sampling_rate = 1\n' +
    '\n[vars]\nPILOT_SMOKE_ID = "' + plan.id + '"\nPILOT_SMOKE_EPOCH = "' + plan.epoch +
    '"\n\n[triggers]\ncrons = ["' + plan.cron + '"]\n';
};
export function planSmoke(now = Date.now(), id = randomUUID().replace(/-/g,'')) {
  if (!/^[a-f0-9]{32}$/.test(id)) throw Error('invalid smoke id');
  const epoch = Math.ceil((now + 22 * 60000) / 60000) * 60000;
  return { id, epoch, cron: cronForEpoch(epoch) };
}
export function cliFailureSummary(result) {
  // Only allowlisted diagnostic values; Wrangler output may include account details.
  const raw = [result.stdout, result.stderr].filter(Boolean).join('\n');
  const codes = Array.from(raw.matchAll(/\bcode:\s*(\d{1,8})\b/gi), m => m[1]);
  const category = result.error?.code === 'ETIMEDOUT' ? 'timeout' : /not found|does not exist|no such key/i.test(raw) ? 'not_found' :
    /unauthorized|forbidden|access denied|permission|authentication/i.test(raw) ? 'authorization' : 'other';
  return JSON.stringify({ exitStatus: result.status, category, codes: [...new Set(codes)] });
}
function success(result, label) {
  if (result.status !== 0 || result.error) throw new Error(label + ' failed; ' + cliFailureSummary(result));
  return result.stdout || '';
}
export function verifyPrivacy(devUrl, domains) {
  // Fail closed on unfamiliar Wrangler output. Never change bucket access settings automatically.
  const dev = devUrl.replace(/\x1b\[[0-9;]*m/g, '');
  const dom = domains.replace(/\x1b\[[0-9;]*m/g, '');
  if (!/\bdisabled\b/i.test(dev) || /\b(?:not disabled|disabled\s*:\s*false|enabled\s*:\s*true|public access is enabled)\b/i.test(dev)) throw Error('Could not confirm r2.dev is disabled');
  if (!/\b(?:no\s+(?:custom\s+)?domains(?:\s+(?:are|were))?(?:\s+(?:found|configured|connected|associated))?|0\s+(?:custom\s+)?domains)\b/i.test(dom) && !/^\s*\[\s*\]\s*$/.test(dom)) throw Error('Could not confirm no R2 custom domains');
}
export function verifyReceipt(plan, receipt, fixture) {
  if (receipt.type !== 'synthetic-pilot-smoke' || receipt.id !== plan.id || receipt.scheduledTime !== plan.epoch ||
    receipt.r2RoundTrip !== true || receipt.kdotNetworkAttempted !== false ||
    !['not_configured','success','failed'].includes(receipt.healthcheck) ||
    !Number.isSafeInteger(receipt.actualScheduledTime) || receipt.actualScheduledTime < plan.epoch - 60000 || receipt.actualScheduledTime > plan.epoch + 600000) throw Error('invalid smoke receipt');
  const completed = Date.parse(receipt.completedAt);
  if (!Number.isFinite(completed) || completed < plan.epoch - 60000 || completed > plan.epoch + 630000) throw Error('smoke receipt time outside window');
  if (fixture !== fixtureText(plan.id, plan.epoch) ||
    createHash('sha256').update(fixture).digest('hex') !== receipt.fixtureSha256) throw Error('R2 smoke fixture/hash mismatch');
  return receipt.healthcheck;
}
async function main() {
  const { account, apply } = parseArgs(process.argv.slice(2));
  const prior = process.env.CLOUDFLARE_ACCOUNT_ID || '';
  if (prior && prior.toLowerCase() !== account) throw Error('Configured account conflicts with intended account');
  verifyConfig(readFileSync(join(DIR, 'wrangler.pilot.toml'), 'utf8'));
  const run = makeRunner(account);
  const call = args => run('wrangler', args);
  success(run('test', []), 'Offline tests');
  console.log('Offline tests passed.');
  const who = success(call(['whoami','--account',account,'--json']), 'Wrangler authentication');
  if (!hasAccount(who, account)) throw Error('Unable to confirm intended account');
  success(call(['deployments','list','--config','wrangler.pilot.toml']), 'Existing isolated pilot Worker inventory');
  success(call(['r2','bucket','info',PILOT,'--json']), 'Existing pilot bucket inventory');
  const dev = success(call(['r2','bucket','dev-url','get',PILOT]), 'R2 development URL verification');
  const domains = success(call(['r2','bucket','domain','list',PILOT]), 'R2 custom domain verification');
  try { verifyPrivacy(dev, domains); } catch (e) {
    console.log('Inspect the private pilot only with: wrangler r2 bucket dev-url get ' + PILOT + ' and wrangler r2 bucket domain list ' + PILOT);
    throw e;
  }
  console.log('Verified account, existing pilot and private R2 access.');
  if (!apply) { console.log('Read-only preflight complete. Use --apply to run the synthetic edge test.'); return; }
  const work = mkdtempSync(join(DIR,'.pilot-smoke-'));
  const smokeCfg = join(work,'smoke.toml'), cleanupCfg = join(work,'cleanup.toml');
  let attempted = false, restored = false, interrupted = false;
  const onInterrupt = () => { interrupted = true; console.log('Interrupt requested; will remove temporary schedule.'); };
  process.on('SIGINT', onInterrupt);
  try {
    const plan = planSmoke();
    console.log('Smoke ID: ' + plan.id + '; private R2 prefix: pilot-smoke/' + plan.id + '/');
    writeFileSync(smokeCfg, configFor(plan), 'utf8');
    writeFileSync(cleanupCfg, configFor(plan,true), 'utf8');
    success(call(['deploy','--dry-run','--config',smokeCfg]), 'Synthetic-only build');
    if (interrupted) throw Error('Interrupted before pilot deployment');
    if (Date.now() > plan.epoch - 16*60000) throw Error('Insufficient cron propagation lead time; aborting before deploy');
    attempted = true; // Even an ambiguous failed deploy gets a cleanup attempt.
    success(call(['deploy','--config',smokeCfg]), 'Temporary synthetic pilot schedule');
    console.log('Synthetic edge event scheduled for ' + new Date(plan.epoch).toISOString() + ' (UTC). No KDOT access enabled.');
    const sleep = ms => new Promise(r => setTimeout(r, ms));
    const until = async target => {
      while (Date.now() < target && !interrupted) await sleep(Math.min(10000, target-Date.now()));
      if (interrupted) throw Error('Interrupted');
    };
    await until(plan.epoch + 90*1000);
    const receiptFile = join(work,'receipt.json');
    let received = false;
    const deadline = plan.epoch + 660000;
    for (let attempt=0; attempt<12; attempt++) {
      if (interrupted) throw Error('Interrupted');
      const result = call(['r2','object','get',PILOT+'/pilot-smoke/'+plan.id+'/receipt.json','--remote','--file',receiptFile]);
      if (result.status===0 && !result.error) { received=true; break; }
      console.log('Receipt probe ' + (attempt+1) + ': ' + cliFailureSummary(result));
      if (Date.now() >= deadline) break;
      if (attempt<11) await until(Math.min(deadline, Date.now()+60000));
    }
    if (!received) throw Error('No edge receipt received; open pilot Observability and inspect pilot_smoke_guard / R2 stages; run ID ' + plan.id);
    const fixtureFile = join(work,'fixture.json');
    success(call(['r2','object','get',PILOT+'/pilot-smoke/'+plan.id+'/fixture.json','--remote','--file',fixtureFile]), 'Remote R2 fixture read');
    const receipt = JSON.parse(readFileSync(receiptFile,'utf8'));
    const monitoring = verifyReceipt(plan,receipt,readFileSync(fixtureFile,'utf8'));
    console.log('Cloudflare edge + private R2 round-trip PASSED; fixture SHA-256 verified.');
    console.log('Healthchecks: ' + monitoring + '; live KDOT retrieval has NOT been attempted.');
    if (monitoring === 'failed') throw Error('Healthchecks failed; verify monitor before production');
  } finally {
    process.off('SIGINT',onInterrupt);
    try {
      if (attempted) {
        success(call(['deploy','--config',cleanupCfg]), 'Remove temporary cron and restore dormant pilot');
        restored = true;
        console.log('Temporary schedule removed from configuration; propagation may take 15 minutes. Real-source guard remains OFF.');
      }
    } finally {
      // Preserve generated config/evidence if cleanup failed to assist operator recovery.
      if (!attempted || restored) rmSync(work,{recursive:true,force:true});
      else console.error('CLEANUP NOT CONFIRMED. The synthetic event guard expires; manually remove the pilot cron. Recovery config: '+cleanupCfg);
    }
  }
}
if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  main().catch(e=>{console.error('SMOKE STOPPED: '+e.message);process.exitCode=1;});
}
