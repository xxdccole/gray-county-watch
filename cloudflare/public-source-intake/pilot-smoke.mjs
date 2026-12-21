// Synthetic cloud-runtime acceptance test. Never calls KDOT.
const FIXTURE_TYPE = 'synthetic-pilot-fixture';
export function cronForEpoch(epoch) {
  const d = new Date(epoch);
  return [d.getUTCMinutes(), d.getUTCHours(), d.getUTCDate(), d.getUTCMonth()+1, '*'].join(' ');
}
export function smokeGuardReason(env, event, now = Date.now()) {
  const id = env.PILOT_SMOKE_ID;
  const epoch = Number(env.PILOT_SMOKE_EPOCH);
  if (typeof id !== 'string' || !/^[a-f0-9]{32}$/.test(id)) return 'invalid_id';
  if (!Number.isSafeInteger(epoch) || epoch <= 0 || epoch % 60000 !== 0 || !Number.isFinite(new Date(epoch).getTime())) return 'invalid_epoch';
  if (event?.cron !== cronForEpoch(epoch)) return 'unexpected_cron';
  // Cloud runtime timestamps need not equal the minute boundary exactly. Keep the
  // exact cron identity and year-specific bounded window; later recurrences stay inert.
  if (!Number.isSafeInteger(event?.scheduledTime) || event.scheduledTime < epoch - 60000 || event.scheduledTime > epoch + 600000) return 'event_outside_window';
  if (!Number.isFinite(now) || now < epoch - 60000 || now > epoch + 600000) return 'clock_outside_window';
  return null;
}
export function validSmokeConfig(env, event, now = Date.now()) {
  return smokeGuardReason(env, event, now) === null;
}
export function fixtureText(id, epoch) {
  return JSON.stringify({ type: FIXTURE_TYPE, id, scheduledTime: epoch });
}
export async function smokeHash(value) {
  const bytes = new TextEncoder().encode(value);
  return [...new Uint8Array(await crypto.subtle.digest('SHA-256', bytes))].map(b => b.toString(16).padStart(2, '0')).join('');
}
export async function runPilotSmoke(event, env, { now = () => Date.now(), healthcheck, log = console.log } = {}) {
  const observedAt = now();
  const reason = smokeGuardReason(env, event, observedAt);
  log(JSON.stringify({ stage: 'pilot_smoke_guard', reason, expectedEpoch: Number(env.PILOT_SMOKE_EPOCH),
    actualScheduledTime: typeof event?.scheduledTime === 'number' ? event.scheduledTime : null, observedAt,
    cronMatched: event?.cron === cronForEpoch(Number(env.PILOT_SMOKE_EPOCH)), bucketBound: Boolean(env.PUBLIC_SOURCE_ARCHIVE) }));
  if (reason) throw new Error('pilot_smoke_not_authorized_for_this_event:' + reason);
  const bucket = env.PUBLIC_SOURCE_ARCHIVE;
  if (!bucket) throw new Error('missing_private_bucket');
  const id = env.PILOT_SMOKE_ID;
  const epoch = Number(env.PILOT_SMOKE_EPOCH);
  const prefix = 'pilot-smoke/' + id + '/';
  log(JSON.stringify({ stage: 'pilot_smoke_r2_head', id }));
  // An already finished invocation is inert; only synthetic bytes go into this prefix.
  if (await bucket.head(prefix + 'receipt.json')) return { reused: true };
  const fixture = fixtureText(id, epoch);
  const hash = await smokeHash(fixture);
  log(JSON.stringify({ stage: 'pilot_smoke_r2_put_fixture', id }));
  await bucket.put(prefix + 'fixture.json', fixture, { httpMetadata: { contentType: 'application/json' } });
  const object = await bucket.get(prefix + 'fixture.json');
  if (!object || (await object.text()) !== fixture) throw new Error('pilot_smoke_r2_roundtrip_failed');
  let monitoring = 'not_configured';
  if (env.PUBLIC_SOURCE_HEALTHCHECK_URL) {
    try {
      if (typeof healthcheck !== 'function') throw new Error('missing_monitoring_handler');
      await healthcheck(env.PUBLIC_SOURCE_HEALTHCHECK_URL, true);
      monitoring = 'success';
    } catch { monitoring = 'failed'; }
  }
  const receipt = { type: 'synthetic-pilot-smoke', id, scheduledTime: epoch, actualScheduledTime: event.scheduledTime, completedAt: new Date(now()).toISOString(),
    fixtureSha256: hash, r2RoundTrip: true, healthcheck: monitoring, kdotNetworkAttempted: false };
  log(JSON.stringify({ stage: 'pilot_smoke_r2_put_receipt', id, healthcheck: monitoring }));
  await bucket.put(prefix + 'receipt.json', JSON.stringify(receipt), { httpMetadata: { contentType: 'application/json' } });
  log(JSON.stringify({ stage: 'pilot_smoke_receipt_written', id }));
  if (monitoring === 'failed') throw new Error('pilot_smoke_healthcheck_failed');
  return receipt;
}
