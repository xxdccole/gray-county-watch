// Run with node tests/project-letters.cjs from the repository root.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const { group, draft } = require("../projects/letters.js");

const offices = [
  { id: "clerk", name: "County Clerk", email: "office@example.org" },
  { id: "deeds", name: "Register of Deeds", email: "deeds@example.org" }
];
const first = Object.freeze({
  id: "P01", project: "Pixley I", custodian: "clerk", title: "Gravel",
  from: "2025-05-01", text: "Gravel invoices for Phase I."
});
const second = { ...first, id: "H02", project: "Project Helium", title: "Road action",
  from: "2026-06-22", text: "The resolution and road register entry." };
const deed = { ...second, custodian: "deeds", text: "Recorded deeds for the frontage." };
const settings = { through: "2026-12-20" };
const groups = group([first, first, deed, second,
  { ...first, id: "P02", text: "  GRAVEL  invoices\nfor Phase I. " }], offices);
assert.deepEqual(groups.map(g => g.records.map(r => r.id)), [["P01", "H02"], ["H02"]]);
assert.deepEqual(group([], offices), []);
assert.equal(group([first, { ...first, from: "2025-06-01" }], offices)[0].records.length, 2);
const merged = group([first, { ...first, id: "H03", project: "Another project" }], offices);
assert.equal(merged[0].records.length, 1);
assert.match(draft(merged[0], settings).body, /Pixley I \/ Another project/);
assert.equal(first.project, "Pixley I");
assert.throws(() => group([{ ...first, custodian: "unknown" }], offices), /office/);
assert.throws(() => draft({ office: offices[0], records: [first, deed] }, settings), /office/);
assert.throws(() => draft({ office: offices[0], records: [] }, settings), /Select/);

const custom = { ...first, custodian: "other", officeName: "Township Clerk",
  email: "unverified@example.org" };
const others = group([custom, { ...custom, officeName: " township  CLERK " },
  { ...custom, officeName: "City Clerk" }], [...offices, { id: "other", email: "bad@example.org" }]);
assert.deepEqual(others.map(g => g.office), [
  { id: "other", name: "Township Clerk" }, { id: "other", name: "City Clerk" }
]);
assert.throws(() => group([{ ...custom, officeName: " " }], offices), /office/);
assert.throws(() => draft({ office: others[1].office, records: [custom] }, settings), /office/);
assert.doesNotMatch(draft(others[0], settings).body, /@/);

const plain = draft(groups[0], settings);
assert.match(plain.subject, /Pixley I, Project Helium/);
assert.match(plain.body, /May 1, 2025 through December 20, 2026/);
assert.match(plain.body, /June 22, 2026 through December 20, 2026/);
assert.match(plain.body, /before incurring any fees/);
assert.match(plain.body, /Thank you\.$/);
assert.doesNotMatch(plain.body, /@|Gray County Watch|certify|https?:|mailto:|Recorded deeds/);
assert.equal(plain.body.match(/Thank you\./g).length, 1);
assert.equal(plain.body.match(/Gravel invoices/g).length, 1);
const sender = { name: "Sample Writer", address: "Box 123", email: "example@example.org" };
const personal = draft(groups[0], { ...settings, ...sender, fee: "12.5" });
assert.match(personal.body, /above \$12\.50 for this request/);
assert.ok(personal.body.endsWith("Sample Writer\nBox 123\nexample@example.org"));
assert.equal(plain.subject, personal.subject);
assert.deepEqual(draft(groups[0], { ...settings, fee: "0.00" }), plain);
for (const fee of ["-1", "Infinity", "1.001", "NaN", "1e2", "1 extra"]) {
  assert.throws(() => draft(groups[0], { ...settings, fee }), /dollar/);
}
const withRecord = (patch, through = settings.through) =>
  draft({ office: offices[0], records: [{ ...first, ...patch }] }, { through });
for (const from of ["", "2026-2-01", "2025-02-29", "2026-04-31", "0000-01-01", "2026-12-21"]) {
  assert.throws(() => withRecord({ from }), /date/);
}
assert.throws(() => withRecord({}, "2026-13-01"), /date/);
assert.match(withRecord({ from: "2024-02-29" }, "2024-02-29").body,
  /February 29, 2024 through February 29, 2024/);
for (const text of ["  ", undefined, {}, null]) {
  assert.throws(() => withRecord({ text }), /description/);
}
assert.doesNotMatch(withRecord({ project: "Name\r\nBcc: line" }).subject, /[\n\r]/);
const web = { window: {} };
vm.runInNewContext(fs.readFileSync(require.resolve("../projects/letters.js"), "utf8"), web);
assert.equal(web.window.KoraLetters.draft(groups[0], settings).body, plain.body);
console.log("Project KORA letter checks passed");
