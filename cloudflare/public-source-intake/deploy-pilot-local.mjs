#!/usr/bin/env node
// Run on the same owner PC and profile used by the existing Wrangler deployment.
import { spawnSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, resolve } from 'node:path';

export const PILOT = 'gcw-public-source-intake-pilot';
export const VERSION = '4.173.0';
const CONFIG = 'wrangler.pilot.toml';
const DIR = dirname(fileURLToPath(import.meta.url));
const exactConfig = `name = "${PILOT}"
main = "intake.mjs"
compatibility_date = "2026-12-06"
workers_dev = false
preview_urls = false
[[r2_buckets]]
binding = "PUBLIC_SOURCE_ARCHIVE"
bucket_name = "${PILOT}"`;
export function verifyConfig(text) {
  // Reject anything beyond the exact known values, including added binds/routes/cron/account.
  const active = text.replace(/\r/g, '').split('\n').map(line => line.trim())
    .filter(line => line && !line.startsWith('#')).join('\n');
  if (active !== exactConfig) throw new Error('Unexpected pilot configuration; aborting');
}
export function parseArgs(args) {
  if (args.length !== 2 && args.length !== 3) throw new Error('Usage: --account <32-hex account ID> [--apply]');
  if (args[0] !== '--account' || !/^[a-f0-9]{32}$/i.test(args[1]) ||
      (args.length === 3 && args[2] !== '--apply')) throw new Error('Invalid arguments; use --account <32-hex account ID> [--apply]');
  return { account: args[1].toLowerCase(), apply: args.length === 3 };
}
function requireSuccess(result, label) {
  if (result.status !== 0 || result.error) throw new Error(label + ' failed; no further action taken (review on the owner PC)');
  return result.stdout || '';
}
function resultText(result) {
  return [result.stdout, result.stderr].filter(Boolean).join('\n');
}
export function hasAccount(text, account) {
  // The output is JSON from whoami; examine only scalar values, never print user information.
  let json;
  try { json = JSON.parse(text); } catch { return false; }
  function visit(value) {
    if (typeof value === 'string') return value.toLowerCase() === account;
    if (value && typeof value === 'object') return Object.values(value).some(visit);
    return false;
  }
  return visit(json);
}
export function isScriptNotFound(result) {
  // An ambiguous error is never treated as permission to overwrite/create a resource.
  return result.status !== 0 && !result.error &&
    /(?:\bcode:\s*10007\b|\bworkers\.api\.error\.script_not_found\b)/i.test(resultText(result));
}
export function runLocalPilot({ account, apply, config, runner, log = console.log, priorAccount = '' }) {
  if (!/^[a-f0-9]{32}$/.test(account)) throw new Error('Expected a valid account ID');
  if (priorAccount && priorAccount.toLowerCase() !== account) throw new Error('Existing CLOUDFLARE_ACCOUNT_ID conflicts with intended account; aborting');
  verifyConfig(config);
  requireSuccess(runner('test', []), 'Offline tests');
  log('Offline tests passed.');
  const who = requireSuccess(runner('wrangler', ['whoami', '--account', account, '--json']), 'Existing Wrangler authentication');
  if (!hasAccount(who, account)) throw new Error('Could not independently confirm the intended account; aborting');
  log('Authenticated Wrangler confirms the intended account.');
  requireSuccess(runner('wrangler', ['deploy', '--dry-run', '--config', CONFIG]), 'Dry-run build');
  log('Pilot dry-run passed; no deployment performed.');
  // Listing must succeed: an inactive R2 subscription or permission failure is not authorization to activate billing.
  const buckets = requireSuccess(runner('wrangler', ['r2', 'bucket', 'list']), 'R2 inventory');
  if (new RegExp('(^|[^a-z0-9-])' + PILOT + '([^a-z0-9-]|$)', 'i').test(buckets)) {
    throw new Error('Pilot bucket already exists; review it manually before any deployment');
  }
  const worker = runner('wrangler', ['deployments', 'list', '--config', CONFIG]);
  if (!isScriptNotFound(worker)) throw new Error('Pilot Worker may already exist, or inventory is inconclusive; refusing to overwrite');
  log('Pilot bucket not listed; pilot Worker explicitly not found.');
  if (!apply) {
    log('Preflight complete. Run the same command with --apply only after confirming pilot setup.');
    return { applied: false };
  }
  requireSuccess(runner('wrangler', ['r2', 'bucket', 'create', PILOT, '--storage-class', 'Standard']), 'Private pilot R2 creation');
  log('Pilot bucket created; no public URL/domain enabled.');
  requireSuccess(runner('wrangler', ['r2', 'bucket', 'info', PILOT, '--json']), 'Pilot R2 verification');
  requireSuccess(runner('wrangler', ['deploy', '--config', CONFIG]), 'Isolated pilot Worker deployment');
  log('Isolated pilot Worker deployment succeeded. No cron or public route configured.');
  log('Verify Worker and bucket in Cloudflare dashboard. Live KDOT access and Healthchecks are NOT yet verified.');
  return { applied: true };
}
function makeRunner(account) {
  const env = { ...process.env, CLOUDFLARE_ACCOUNT_ID: account, CI: 'true', WRANGLER_SEND_METRICS: 'false' };
  return (kind, args) => {
    if (kind === 'test') return spawnSync(process.execPath, ['--test', 'intake.test.mjs', 'deploy-pilot-local.test.mjs'],
      { cwd: DIR, env, encoding: 'utf8', timeout: 120_000, maxBuffer: 8 * 1024 * 1024 });
    if (kind !== 'wrangler') throw new Error('Unknown command class');
    // Windows npx is a .cmd shim. All CLI arguments are constants or the validated hexadecimal account ID.
    return spawnSync(process.platform === 'win32' ? 'npx.cmd' : 'npx',
      ['--yes', 'wrangler@' + VERSION, ...args],
      { cwd: DIR, env, shell: process.platform === 'win32', encoding: 'utf8', timeout: 240_000, maxBuffer: 8 * 1024 * 1024 });
  };
}
if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  try {
    const options = parseArgs(process.argv.slice(2));
    runLocalPilot({ ...options, config: readFileSync(resolve(DIR, CONFIG), 'utf8'), runner: makeRunner(options.account),
      priorAccount: process.env.CLOUDFLARE_ACCOUNT_ID || '' });
  } catch (err) {
    console.error('PILOT STOPPED: ' + err.message);
    process.exitCode = 1;
  }
}
