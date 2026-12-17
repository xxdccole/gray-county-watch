// Cloudflare Worker, dependency-free; all outputs private and unpublished.
import { SOURCES } from './sources.mjs';
import { runPilotSmoke } from './pilot-smoke.mjs';
const decoder = new TextDecoder();
const origin = 'https://www.ksdot.gov';
const MAX_ATTEMPTS = 2;
const TIMEOUT_MS = 20_000;
const defaultSleep = ms => new Promise(resolve => setTimeout(resolve, ms));
const resultError = (outcome, status = null, blockHost = false, holdHost = false) => ({ outcome, status, blockHost, holdHost });

function approved(source) {
  const url = new URL(source.url);
  if (url.origin !== origin || url.username || url.password || url.search || url.hash ||
      !/^[a-z0-9-]+$/.test(source.id) ||
      !Number.isSafeInteger(source.maxBytes) || source.maxBytes < 1 || source.maxBytes > 16 * 1024 * 1024 ||
      !['pdf', 'html'].includes(source.kind)) throw new Error('invalid_source');
}
function cleanLabel(html) {
  return html.replace(/<[^>]*>/g, ' ').replace(/&nbsp;|&#160;/gi, ' ')
    .replace(/&amp;/gi, '&').replace(/\s+/g, ' ').trim().slice(0, 200);
}
export function discoverCandidates(html, base) {
  // Narrow extraction; intentionally not a crawler. Never follow these links automatically.
  const found = new Map();
  for (const match of html.matchAll(/<a\b[^>]*\bhref\s*=\s*(?:"([^"]+)"|'([^']+)')[^>]*>([\s\S]*?)<\/a\s*>/gi)) {
    try {
      const url = new URL((match[1] || match[2]).split('&amp;').join('&'), base);
      const label = cleanLabel(match[3]);
      if (url.origin !== origin || url.username || url.password || url.search || url.hash ||
          !/^\/home\/showpublisheddocument\/\d+\/\d+$/i.test(url.pathname) ||
          !/(?:county|engineer|mileage|rural|road)/i.test(label) ||
          !/(?:19|20)\d{2}/.test(label)) continue;
      found.set(url.href, { url: url.href, label });
      if (found.size >= 100) break;
    } catch { /* malformed URL */ }
  }
  return [...found.values()].sort((a, b) => a.url.localeCompare(b.url));
}
async function readLimited(response, limit) {
  const length = response.headers.get('content-length');
  if (length !== null && Number(length) > limit) {
    await response.body?.cancel();
    throw new Error('size_limit');
  }
  if (!response.body) throw new Error('empty_body');
  const reader = response.body.getReader();
  const chunks = [];
  let total = 0;
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      total += value.byteLength;
      if (total > limit) { await reader.cancel(); throw new Error('size_limit'); }
      chunks.push(value);
    }
  } finally { reader.releaseLock(); }
  const bytes = new Uint8Array(total);
  let offset = 0;
  for (const chunk of chunks) { bytes.set(chunk, offset); offset += chunk.byteLength; }
  return bytes;
}
function validate(source, bytes, type) {
  if (source.kind === 'pdf') {
    if (!['application/pdf', 'application/octet-stream'].includes(type) || bytes.length < 1024 ||
        !decoder.decode(bytes.subarray(0, 8)).startsWith('%PDF-') ||
        !/%%EOF\s*$/.test(decoder.decode(bytes.subarray(-1024)))) throw new Error('invalid_pdf');
    return [];
  }
  const html = decoder.decode(bytes);
  const lower = html.toLowerCase();
  if (type !== 'text/html' || !/<(?:html|!doctype html)\b/i.test(html) ||
      /access denied|verify you are human|captcha challenge|just a moment\.\.\./i.test(html) ||
      !source.markers.every(marker => lower.includes(marker))) throw new Error('invalid_html');
  return discoverCandidates(html, source.url);
}
async function digest(bytes) {
  return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', bytes)), x => x.toString(16).padStart(2, '0')).join('');
}
const stateKey = id => 'latest/' + id + '.json';
async function getJson(bucket, key) {
  const object = await bucket.get(key);
  return object ? object.json() : null;
}
async function putJson(bucket, key, data) {
  await bucket.put(key, JSON.stringify(data, null, 2) + '\n', { httpMetadata: { contentType: 'application/json' } });
}
function retryDelay(response) {
  const retryAfter = response.headers.get('retry-after');
  if (retryAfter === null) return 1000;
  const seconds = /^\d+$/.test(retryAfter) ? Number(retryAfter) : (Date.parse(retryAfter) - Date.now()) / 1000;
  return Number.isFinite(seconds) && seconds >= 0 && seconds <= 5 ? Math.max(1000, seconds * 1000) : null;
}
async function collect(source, prev, bucket, fetcher, sleep) {
  const previous = prev?.lastGood;
  // Conditional requests only when the prior validated copy is available and source URL matches.
  const havePrior = previous?.url === source.url && typeof previous?.sha256 === 'string' &&
    /^[0-9a-f]{64}$/.test(previous.sha256) &&
    previous.blob === 'sha256/' + previous.sha256 && Boolean(await bucket.head(previous.blob));
  const headers = new Headers({ Accept: source.kind === 'pdf' ? 'application/pdf' : 'text/html' });
  if (havePrior && previous.etag) headers.set('If-None-Match', previous.etag);
  if (havePrior && previous.lastModified) headers.set('If-Modified-Since', previous.lastModified);
  for (let attempt = 0; attempt < MAX_ATTEMPTS; attempt++) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), TIMEOUT_MS);
    let response, delay = null;
    try {
      response = await fetcher(source.url, { method: 'GET', redirect: 'manual', headers, signal: controller.signal });
      const status = response.status;
      if (status === 304) {
        if (!havePrior || (!headers.has('If-None-Match') && !headers.has('If-Modified-Since'))) return resultError('unexpected_304', status);
        return { outcome: 'not_modified', status, lastGood: previous };
      }
      if ([401, 403, 429, 451].includes(status)) {
        await response.body?.cancel();
        return resultError('access_or_rate_limit', status, true, status !== 429 || response.headers.has('retry-after'));
      }
      if (status >= 300 && status < 400) {
        await response.body?.cancel();
        return resultError('redirect_requires_review', status, true, true);
      }
      if (status === 500 || status === 502 || status === 503 || status === 504) {
        delay = retryDelay(response);
        await response.body?.cancel();
        if (delay === null || attempt + 1 === MAX_ATTEMPTS) return resultError('upstream_unavailable', status, true);
      } else if (status !== 200) {
        await response.body?.cancel();
        return resultError('http_error', status);
      } else {
        let bytes, candidates;
        const type = (response.headers.get('content-type') || '').split(';')[0].trim().toLowerCase();
        try {
          bytes = await readLimited(response, source.maxBytes);
          candidates = validate(source, bytes, type);
        } catch (error) {
          const known = ['size_limit', 'empty_body', 'invalid_pdf', 'invalid_html'];
          return resultError(known.includes(error.message) ? error.message : 'read_failed', status, true, error.message === 'invalid_html');
        }
        const sha256 = await digest(bytes);
        const blob = 'sha256/' + sha256;
        // Content-addressed immutable storage. Duplicate payloads retain one copy.
        if (!(await bucket.head(blob))) {
          await bucket.put(blob, bytes, { httpMetadata: { contentType: type }, customMetadata: { sha256 } });
        }
        return { outcome: havePrior && previous.sha256 === sha256 ? 'unchanged' : 'archived', status, lastGood: {
          url: source.url, sha256, blob, bytes: bytes.byteLength, contentType: type,
          etag: response.headers.get('etag'), lastModified: response.headers.get('last-modified'),
          discoveredCandidates: candidates, validation: 'format_only_unreviewed'
        }};
      }
    } catch (error) {
      // Never retry an R2 failure or uncertain write as a fetch.
      if (response) throw error;
      if (attempt + 1 === MAX_ATTEMPTS) return resultError('network_error', null, true);
      delay = 1000;
    } finally { clearTimeout(timer); }
    await sleep(delay);
  }
  throw new Error('unreachable');
}
export async function runIntake({ bucket, sources = SOURCES, fetcher = fetch, sleep = defaultSleep, now = () => new Date(), runId = crypto.randomUUID() }) {
  if (!bucket) throw new Error('missing_private_bucket');
  if (!/^[a-zA-Z0-9_-]{1,100}$/.test(runId)) throw new Error('invalid_run_id');
  for (const s of sources) approved(s);
  if (new Set(sources.map(s => s.id)).size !== sources.length) throw new Error('duplicate_source_id');
  const blocked = new Set();
  const held = new Set();
  const records = [];
  for (const source of sources) {
    const host = new URL(source.url).host;
    const prev = await getJson(bucket, stateKey(source.id));
    const checkedAt = now().toISOString();
    const holdKey = 'holds/' + host + '.json';
    if (!blocked.has(host) && !held.has(host) && await bucket.head(holdKey)) held.add(host);
    const result = blocked.has(host) ? resultError('paused_after_host_failure') : held.has(host)
      ? resultError('held_for_operator_review') : await collect(source, prev, bucket, fetcher, sleep);
    if (result.blockHost) blocked.add(host);
    if (result.holdHost) await putJson(bucket, holdKey, { runId, sourceId: source.id, checkedAt, outcome: result.outcome, httpStatus: result.status });
    const good = result.lastGood;
    const lastGood = good ? { ...good, lastVerifiedAt: checkedAt,
      firstArchivedAt: prev?.lastGood?.sha256 === good.sha256 && prev?.lastGood?.url === good.url
        ? prev.lastGood.firstArchivedAt : checkedAt } : prev?.lastGood || null;
    const record = {
      schemaVersion: 1, runId, sourceId: source.id, url: source.url, purpose: source.purpose,
      reportYear: source.reportYear ?? null, checkedAt, networkAttempted: !['paused_after_host_failure', 'held_for_operator_review'].includes(result.outcome), outcome: result.outcome, httpStatus: result.status,
      lastGood
    };
    await putJson(bucket, 'runs/' + runId + '/' + source.id + '.json', record);
    await putJson(bucket, stateKey(source.id), record);
    records.push(record);
  }
  return { records, ok: records.every(r => ['archived', 'unchanged', 'not_modified'].includes(r.outcome)) };
}
export async function signalHealthcheck(pingUrl, ok, fetcher = fetch) {
  if (!pingUrl) throw new Error('missing_healthcheck_url');
  const url = new URL(pingUrl);
  if (url.origin !== 'https://hc-ping.com' || url.username || url.password || url.search || url.hash ||
      !/^\/[a-zA-Z0-9-]+\/?$/.test(url.pathname)) throw new Error('invalid_healthcheck_url');
  url.pathname = url.pathname.replace(/\/$/, '') + (ok ? '' : '/fail');
  const response = await fetcher(url, { method: 'POST', body: ok ? 'public source intake completed' : 'public source intake incomplete',
    redirect: 'error', signal: AbortSignal.timeout(10_000) });
  if (!response.ok || (await response.text()).trim() !== 'OK') throw new Error('healthcheck_rejected');
}
export default {
  async scheduled(controller, env) {
    // Either smoke-only mode or explicitly approved real-source access. Default is dormant.
    if (env.PILOT_SMOKE_ID !== undefined || env.PILOT_SMOKE_EPOCH !== undefined) {
      await runPilotSmoke(controller, env, { healthcheck: signalHealthcheck });
      return;
    }
    if (env.KDOT_ACCESS_APPROVED !== 'true') {
      console.log('KDOT source collection disabled pending agency-approved access');
      return;
    }
    try {
      const result = await runIntake({ bucket: env.PUBLIC_SOURCE_ARCHIVE });
      // Logs contain only source IDs and statuses. No content, headers, PII or secrets.
      console.log(JSON.stringify(result.records.map(r => ({ id: r.sourceId, outcome: r.outcome, status: r.httpStatus }))));
      if (!result.ok) throw new Error('public_source_intake_incomplete');
      await signalHealthcheck(env.PUBLIC_SOURCE_HEALTHCHECK_URL, true);
    } catch {
      try { await signalHealthcheck(env.PUBLIC_SOURCE_HEALTHCHECK_URL, false); }
      catch { console.error('public_source_healthcheck_failed'); }
      throw new Error('public_source_intake_incomplete');
    }
  }
};

