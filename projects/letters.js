/* Plain-text Kansas open records requests. No network, storage or DOM access. */
(function () {
  "use strict";

  const clean = value => String(value ?? "").replace(/\s+/gu, " ").trim();
  const key = value => clean(value).normalize("NFC").toLowerCase();

  function group(records, offices) {
    const directory = new Map(offices.map(office => [office.id, office]));
    const buckets = new Map();
    for (const record of records) {
      const custom = record.custodian === "other";
      const office = custom
        ? { id: "other", name: clean(record.officeName) }
        : directory.get(record.custodian);
      if (!office || !clean(office.name)) {
        throw new Error("Choose the public office that keeps each record.");
      }
      const officeKey = custom ? "custom/" + key(office.name) : "office/" + office.id;
      if (!buckets.has(officeKey)) {
        buckets.set(officeKey, { office, records: [], ids: new Map(), scopes: new Map() });
      }
      const bucket = buckets.get(officeKey);
      // Start dates belong to individual selections. Never broaden a range to
      // the earliest date just because two records go to the same custodian.
      const id = JSON.stringify([record.from, record.id]);
      const scope = JSON.stringify([record.from, key(record.text)]);
      const prior = (record.id && bucket.ids.get(id)) || bucket.scopes.get(scope);
      const entry = prior || { record: { ...record }, projects: new Set() };
      if (!prior) bucket.records.push(entry.record);
      if (record.id) bucket.ids.set(id, entry);
      bucket.scopes.set(scope, entry);
      entry.projects.add(clean(record.project));
      entry.record.project = [...entry.projects].join(" / ");
    }
    return Array.from(buckets.values(), ({ office, records }) => ({ office, records }));
  }

  const dateFormat = new Intl.DateTimeFormat("en-US", {
    month: "long", day: "numeric", year: "numeric", timeZone: "UTC"
  });

  function displayDate(iso) {
    if (typeof iso === "string" && /^\d{4}-\d{2}-\d{2}$/.test(iso) && !iso.startsWith("0000")) {
      const date = new Date(iso + "T00:00:00Z");
      if (Number.isFinite(date.valueOf()) && date.toISOString().slice(0, 10) === iso) {
        return dateFormat.format(date);
      }
    }
    throw new Error("Enter a valid start and end date for each request.");
  }

  function feeParagraph(fee) {
    const value = clean(fee) || "0";
    if (!/^(?:\d+(?:\.\d{1,2})?|\.\d{1,2})$/.test(value)) {
      throw new Error("Enter a nonnegative dollar amount with up to two decimal places.");
    }
    const [whole, fraction = ""] = value.split(".");
    const amount = (whole || "0").replace(/^0+(?=\d)/, "") + "." + fraction.padEnd(2, "0");
    const threshold = amount === "0.00" ? "any fees" : "total fees above $" + amount + " for this request";
    return "Please send an itemized estimate and wait for my written approval before incurring " + threshold + ".";
  }

  function draft({ office, records }, options = {}) {
    if (!office || !clean(office.name) || !Array.isArray(records) || !records.length) {
      throw new Error("Select at least one record and its public office.");
    }
    const end = displayDate(options.through);
    const projects = new Set();
    const scopes = records.map((record, i) => {
      if (record.custodian !== office.id ||
          (office.id === "other" && key(record.officeName) !== key(office.name))) {
        throw new Error("Each letter must go to a single public office.");
      }
      const start = displayDate(record.from);
      if (record.from > options.through) {
        throw new Error("The end date must be on or after every selected start date.");
      }
      const project = clean(record.project);
      if (!project || typeof record.text !== "string" || !clean(record.text)) {
        throw new Error("Give each selection a project name and a description of the records.");
      }
      projects.add(project);
      const heading = [project, clean(record.title)].filter(Boolean).join(" — ");
      return (i + 1) + ". " + heading + "\n" + start + " through " + end + "\n" + clean(record.text);
    });
    const names = [...projects].join(", ");
    const subject = "Kansas Open Records Act request — " +
      (names.length > 120 ? "Project records" : names);
    const sender = [options.name, options.address, options.email].map(clean).filter(Boolean);
    const body = [
      clean(office.name) + "\n\nDear Records Custodian,",
      "Under the Kansas Open Records Act (K.S.A. 45-215 et seq.), please provide electronic copies or direct public links for the following existing public records in your custody. Dates are inclusive. One copy of each record is sufficient, even if it matches more than one item.",
      ...scopes,
      feeParagraph(options.fee),
      "If another office keeps a record, please provide the custodian’s name and location if known or readily available. If access is delayed, please explain the reason and give the earliest date, time and place for access.",
      "Please release any separable open portions. For any denial, including a partial denial, I request written reasons citing the specific legal provision for each withholding.",
      "Thank you.",
      sender.join("\n")
    ].filter(Boolean).join("\n\n");
    return { subject, body };
  }

  const api = { group, draft };
  if (typeof module === "object" && module.exports) module.exports = api;
  else window.KoraLetters = api;
}());
