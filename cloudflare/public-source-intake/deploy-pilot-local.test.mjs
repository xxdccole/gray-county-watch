import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { runLocalPilot, parseArgs, verifyConfig, PILOT } from './deploy-pilot-local.mjs';
const account = 'a'.repeat(32);
const config = readFileSync(new URL('./wrangler.pilot.toml', import.meta.url), 'utf8');
function fake(overrides = {}) {
  const calls = [];
  const runner = (kind, args) => {
    const key = kind === 'test' ? 'test' : args[0] === 'deploy' ? (args.includes('--dry-run') ? 'dry-run' : 'deploy') :
      args[0] === 'r2' ? 'r2-' + args[2] : args[0] === 'deployments' ? 'worker-list' : args[0];
    calls.push(key);
    if (key in overrides) return overrides[key];
    if (key === 'whoami') return { status: 0, stdout: JSON.stringify({ accounts: [{ id: account }] }) };
    if (key === 'worker-list') return { status: 1, stderr: 'This Worker does not exist on your account. [code: 10007]' };
    return { status: 0, stdout: '' };
  };
  return { calls, runner };
}
function run(apply, overrides, more = {}) {
  const f = fake(overrides);
  const result = runLocalPilot({ account, config, apply, runner: f.runner, log: () => {}, ...more });
  return { result, calls: f.calls };
}
test('default preflight makes no resource changes', () => {
  const { result, calls } = run(false);
  assert.deepEqual(result, { applied: false });
  assert.deepEqual(calls, ['test','whoami','dry-run','r2-list','worker-list']);
});
test('apply only creates the isolated bucket and Worker after preflight', () => {
  const { result, calls } = run(true);
  assert.equal(result.applied, true);
  assert.deepEqual(calls, ['test','whoami','dry-run','r2-list','worker-list','r2-create','r2-info','deploy']);
});
test('wrong account or inherited account conflict aborts', () => {
  assert.throws(() => run(true, { whoami: { status: 0, stdout: '{"id":"wrong"}' } }), /confirm the intended account/);
  assert.throws(() => run(true, {}, { priorAccount: 'b'.repeat(32) }), /conflicts/);
});
test('existing bucket or Worker refuses overwrite', () => {
  assert.throws(() => run(true, { 'r2-list': { status: 0, stdout: 'name: ' + PILOT } }), /bucket already exists/);
  assert.throws(() => run(true, { 'worker-list': { status: 0, stdout: 'existing deployment' } }), /refusing to overwrite/);
});
test('unavailable R2 or ambiguous worker inventory fail closed', () => {
  assert.throws(() => run(true, { 'r2-list': { status: 1 } }), /inventory failed/);
  assert.throws(() => run(true, { 'worker-list': { status: 1, stderr: 'network unavailable' } }), /inconclusive/);
});
test('unexpected route, schedule, account, bucket or Worker in config fails closed', () => {
  for (const extra of ['\n[triggers]\ncrons=["* * * * *"]','\naccount_id="wrong"','\nroutes=["bad"]']) {
    assert.throws(() => verifyConfig(config + extra), /Unexpected/);
  }
  assert.throws(() => verifyConfig(config.replace(PILOT, 'existing-worker')), /Unexpected/);
});
test('build or storage failure stops deployment', () => {
  for (const failAt of ['test','dry-run','r2-create','r2-info']) {
    const f = fake({ [failAt]: { status: 1 } });
    assert.throws(() => runLocalPilot({ account, config, apply: true, runner: f.runner, log: () => {} }), /failed/);
    assert.equal(f.calls.includes('deploy'), false);
  }
});
test('arguments are constrained to the expected account and explicit apply', () => {
  assert.deepEqual(parseArgs(['--account', account]), { account, apply: false });
  assert.deepEqual(parseArgs(['--account', account, '--apply']), { account, apply: true });
  assert.throws(() => parseArgs(['--account', 'abc;boom', '--apply']));
  assert.throws(() => parseArgs(['--account', account, '--force']));
});
