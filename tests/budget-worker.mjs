import assert from "node:assert/strict";
import worker from "../cloudflare/facebook-refresh/worker.mjs";

const calls = [];
globalThis.fetch = async (url, opts) => {
  calls.push(url);
  assert.equal(opts.method, "POST");
  return new Response(null, { status: 204 });
};
for (const [date, expected] of [
  ["2026-12-06T12:30Z", "budget-monitor.yml"],
  ["2026-12-06T11:30Z", null],
  ["2026-07-01T11:30Z", "budget-monitor.yml"],
  ["2026-07-01T12:30Z", null],
  ["2026-12-06T12:00Z", "county-meetings.yml"],
  ["2026-07-01T13:00Z", "facebook-refresh.yml"],
  ["2026-12-06T02:00Z", "facebook-refresh.yml"],
]) {
  calls.length = 0;
  await worker.scheduled({ scheduledTime: Date.parse(date) }, { GITHUB_DISPATCH_TOKEN: "offline-test" });
  assert.equal(calls.length, expected ? 1 : 0, date);
  if (expected) assert.ok(calls[0].endsWith("/" + expected + "/dispatches"));
}
console.log("Seven Chicago scheduling checks passed.");
