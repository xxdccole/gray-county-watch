// Synthetic cloud-runtime acceptance test. Never calls KDOT.
const FIXTURE_TYPE = 'synthetic-pilot-fixture';
export function validSmokeConfig(env, event, now = Date.now()) {
  const id = env.PILOT_SMOKE_ID;
  const epoch = Number(env.PILOT_SMOKE_EPOCH);
  return typeof id === 'string' && /^[a-f0-9]{32}$/.test(id) &&
    Number.isSafeInteger(epoch) && epoch > 0 && epoch % 60000 === 0 &&
    event?.scheduledTime === epoch && now >= epoch - 60000 && now <= epoch + 600000;
}
export function fixtureText(id, epoch) {
  return JSON.stringify({ type: FIXTURE_TYPE, id, scheduledTime: epoch });
}
export async function smokeHash(value) {
  const bytes = new TextEncoder().encode(value);
  return [...new Uint8Array(await crypto.subtle.digest('SHA-256', bytes))].map(b => b.toString(16).padStart(2, '0')).join('');
}
export async function runPilotSmoke(event, env, { now = () => Date.now(), healthcheck } = {}) {
  if (!validSmokeConfig(env, event, now())) throw new Error('pilot_smoke_not_authorized_for_this_event');
  const bucket = env.PUBLIC_SOURCE_ARCHIVE;
  if (!bucket) throw new Error('missing_private_bucket');
  const id = env.PILOT_SMOKE_ID;
  const epoch = Number(env.PILOT_SMOKE_EPOCH);
  const prefix = 'pilot-smoke/' + id + '/';
  // An already finished invocation is inert; only synthetic bytes go into this prefix.
  if (await bucket.head(prefix + 'receipt.json')) return { reused: true };
  const fixture = fixtureText(id, epoch);
  const hash = await smokeHash(fixture);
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
  const receipt = { type: 'synthetic-pilot-smoke', id, scheduledTime: epoch, completedAt: new Date(now()).toISOString(),
    fixtureSha256: hash, r2RoundTrip: true, healthcheck: monitoring, kdotNetworkAttempted: false };
  await bucket.put(prefix + 'receipt.json', JSON.stringify(receipt), { httpMetadata: { contentType: 'application/json' } });
  if (monitoring === 'failed') throw new Error('pilot_smoke_healthcheck_failed');
  return receipt;
}
