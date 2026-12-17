import test from 'node:test';
import assert from 'node:assert/strict';
import { runIntake, discoverCandidates } from './intake.mjs';
import { SOURCES } from './sources.mjs';
const source = SOURCES[1], index = SOURCES[0], second = SOURCES[3];
const pdf = '%PDF-1.7\n' + 'x'.repeat(1200) + '\n%%EOF\n';
const pdfResponse = (body = pdf, extra = {}) => new Response(body, { headers: { 'content-type': 'application/pdf', ...extra } });
class Bucket {
  data = new Map();
  async head(key) { return this.data.has(key) ? {} : null; }
  async get(key) { return this.data.has(key) ? { json: async () => JSON.parse(this.data.get(key)) } : null; }
  async put(key, value) { this.data.set(key, value); }
}
const latest = (bucket, s) => JSON.parse(bucket.data.get('latest/' + s.id + '.json'));
const blobs = bucket => [...bucket.data.keys()].filter(k => k.startsWith('sha256/'));
let id = 0;
const run = (bucket, fetcher, sources = [source], more = {}) => runIntake({
  bucket, fetcher, sources, sleep: async () => {}, runId: 'test-' + ++id,
  now: () => new Date('2026-12-15T00:00:00Z'), ...more
});
test('archives validated bytes with provenance and private per-run status', async () => {
  const bucket = new Bucket();
  const out = await run(bucket, async (url, options) => {
    assert.equal(url, source.url); assert.equal(options.redirect, 'manual');
    return pdfResponse(pdf, { etag: '"abc"' });
  });
  assert.equal(out.ok, true);
  const r = latest(bucket, source);
  assert.equal(r.outcome, 'archived');
  assert.equal(r.lastGood.validation, 'format_only_unreviewed');
  assert.equal(r.lastGood.blob, 'sha256/' + r.lastGood.sha256);
  assert.equal(r.lastGood.bytes, pdf.length);
  assert.equal(bucket.data.size, 3);
});
test('unchanged bytes deduplicate and retain prior versions when content changes', async () => {
  const bucket = new Bucket();
  await run(bucket, async () => pdfResponse());
  const good = latest(bucket, source).lastGood;
  await run(bucket, async () => pdfResponse());
  assert.equal(latest(bucket, source).outcome, 'unchanged');
  assert.equal(blobs(bucket).length, 1);
  await run(bucket, async () => pdfResponse(pdf.replace('xxxx', 'yyyy')));
  assert.equal(blobs(bucket).length, 2);
  assert.notEqual(latest(bucket, source).lastGood.sha256, good.sha256);
  assert.ok(bucket.data.has(good.blob));
});
test('conditional 304 requires existing validated copy and retains candidate history', async () => {
  const bucket = new Bucket();
  await run(bucket, async () => pdfResponse(pdf, { etag: '"abc"', 'last-modified': 'Tue, 15 Dec 2026 00:00:00 GMT' }));
  const good = latest(bucket, source).lastGood;
  await run(bucket, async (_, opts) => {
    assert.equal(opts.headers.get('if-none-match'), '"abc"');
    assert.equal(opts.headers.get('if-modified-since'), 'Tue, 15 Dec 2026 00:00:00 GMT');
    return new Response(null, { status: 304 });
  });
  assert.equal(latest(bucket, source).outcome, 'not_modified');
  assert.equal(latest(bucket, source).lastGood.sha256, good.sha256);
  bucket.data.delete(good.blob);
  await run(bucket, async (_, opts) => {
    assert.equal(opts.headers.has('if-none-match'), false);
    return new Response(null, { status: 304 });
  });
  assert.equal(latest(bucket, source).outcome, 'unexpected_304');
});
test('403 preserves last known good, pauses same host, and never retries or switches providers', async () => {
  const bucket = new Bucket();
  await run(bucket, async () => pdfResponse());
  const good = latest(bucket, source).lastGood;
  let calls = 0;
  const out = await run(bucket, async () => { calls++; return new Response('blocked', { status: 403 }); }, [source, second]);
  assert.equal(calls, 1); assert.equal(out.ok, false);
  assert.equal(latest(bucket, source).httpStatus, 403);
  assert.deepEqual(latest(bucket, source).lastGood, good);
  assert.equal(latest(bucket, second).outcome, 'paused_after_host_failure');
  assert.equal(blobs(bucket).length, 1);
});
test('429 and redirects fail closed after one request', async () => {
  for (const status of [301, 302, 401, 429, 451]) {
    const bucket = new Bucket(); let calls = 0;
    const out = await run(bucket, async () => { calls++; return new Response(null, { status, headers: { location: 'https://example.com' } }); }, [source, second]);
    assert.equal(calls, 1); assert.equal(out.ok, false); assert.equal(blobs(bucket).length, 0);
  }
});
test('404 is recorded without retry and does not skip independently reviewed sources', async () => {
  const bucket = new Bucket(); let calls = 0;
  await run(bucket, async () => ++calls === 1 ? new Response('', { status: 404 }) : pdfResponse(), [source, second]);
  assert.equal(calls, 2); assert.equal(latest(bucket, source).outcome, 'http_error');
  assert.equal(latest(bucket, second).outcome, 'archived');
});
test('network and retryable HTTP errors get one bounded retry', async () => {
  for (const first of [() => { throw new Error('network'); }, () => new Response('', { status: 503 })]) {
    const bucket = new Bucket(); let calls = 0;
    const out = await run(bucket, async () => ++calls === 1 ? first() : pdfResponse());
    assert.equal(calls, 2); assert.equal(out.ok, true);
  }
});
test('long Retry-After does not result in an early retry', async () => {
  const bucket = new Bucket(); let calls = 0;
  await run(bucket, async () => { calls++; return new Response('', { status: 503, headers: { 'retry-after': '120' } }); }, [source, second]);
  assert.equal(calls, 1);
  assert.equal(latest(bucket, second).outcome, 'paused_after_host_failure');
});
test('wrong MIME, corrupt PDF, and challenge HTML do not replace last known good', async () => {
  const bucket = new Bucket();
  await run(bucket, async () => pdfResponse());
  const good = latest(bucket, source).lastGood;
  for (const response of [new Response(pdf, { headers: { 'content-type': 'text/html' } }), pdfResponse(pdf.replace('%%EOF', '')), pdfResponse('<html>challenge</html>')]) {
    await run(bucket, async () => response);
    assert.equal(latest(bucket, source).outcome, 'invalid_pdf');
    assert.deepEqual(latest(bucket, source).lastGood, good);
  }
});
test('size caps apply to actual bytes even without content-length and to declared size', async () => {
  const bucket = new Bucket();
  for (const response of [pdfResponse(pdf), pdfResponse(pdf, { 'content-length': '99999999' })]) {
    await run(bucket, async () => response, [{ ...source, maxBytes: 1100 }]);
    assert.equal(latest(bucket, source).outcome, 'size_limit');
  }
  assert.equal(blobs(bucket).length, 0);
});
test('discovery is narrow, non-executing, and never follows links', async () => {
  const valid = '/home/showpublisheddocument/11/22';
  const html = '<html>Local Projects County Engineer <a href="' + valid + '">2025 county engineer summary</a>' +
    '<a href="https://evil.test/home/showpublisheddocument/11/22">2025 county mileage</a>' +
    '<a href="/home/showpublisheddocument/99/22?secret=1">2025 county mileage</a>' +
    '<a href="/portal">2025 county mileage</a></html>';
  assert.equal(discoverCandidates(html, index.url).length, 1);
  const bucket = new Bucket(); let calls = 0;
  await run(bucket, async () => { calls++; return new Response(html, { headers: { 'content-type': 'text/html' } }); }, [index]);
  assert.equal(calls, 1);
  assert.equal(latest(bucket, index).lastGood.discoveredCandidates[0].url, 'https://www.ksdot.gov' + valid);
  await run(bucket, async () => new Response('<html>Local Projects County Engineer Access Denied</html>', { headers: { 'content-type': 'text/html' } }), [index]);
  assert.equal(latest(bucket, index).outcome, 'invalid_html');
});
test('invalid registry URLs or duplicate IDs fail before any network activity', async () => {
  const fetcher = () => { throw new Error('should not fetch'); };
  for (const sources of [[{ ...source, url: 'https://bad.test/' }], [source, source], [{ ...source, url: source.url + '?auth=foo' }]]) {
    await assert.rejects(run(new Bucket(), fetcher, sources), /invalid_source|duplicate_source_id/);
  }
});
test('storage failure rejects run rather than reporting success or retrying the fetch', async () => {
  const bucket = new Bucket(); let calls = 0;
  bucket.put = async () => { throw new Error('storage_failure'); };
  await assert.rejects(run(bucket, async () => { calls++; return pdfResponse(); }), /storage_failure/);
  assert.equal(calls, 1);
});
test('access denial persists a host hold across invocations until operator review', async () => {
  const bucket = new Bucket();
  await run(bucket, async () => new Response('', { status: 403 }));
  assert.ok(bucket.data.has('holds/www.ksdot.gov.json'));
  let calls = 0;
  await run(bucket, async () => { calls++; return pdfResponse(); }, [source, second]);
  assert.equal(calls, 0);
  assert.equal(latest(bucket, source).outcome, 'held_for_operator_review');
  assert.equal(latest(bucket, source).networkAttempted, false);
  bucket.data.delete('holds/www.ksdot.gov.json'); // Simulated human-authorized release only.
  await run(bucket, async () => pdfResponse());
  assert.equal(latest(bucket, source).outcome, 'archived');
});
test('healthcheck accepts only private configured HC endpoint, no redirect, and signals success or failure', async () => {
  const { signalHealthcheck } = await import('./intake.mjs');
  let calls = 0;
  for (const ok of [true, false]) {
    await signalHealthcheck('https://hc-ping.com/test-id', ok, async (url, opts) => {
      calls++;
      assert.equal(url.pathname, ok ? '/test-id' : '/test-id/fail');
      assert.equal(opts.redirect, 'error');
      assert.equal(opts.method, 'POST');
      assert.ok(!opts.body.includes('test-id'));
      return new Response('OK');
    });
  }
  for (const url of ['', 'https://evil.test/token', 'https://hc-ping.com/test-id?secret=1', 'https://hc-ping.com/test-id/fail']) {
    await assert.rejects(signalHealthcheck(url, true, () => { calls++; }));
  }
  assert.equal(calls, 2);
});
