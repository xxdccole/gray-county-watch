(function (document) {
  const input = document.querySelector("[data-filter-q]");
  const yearFilter = document.querySelector("[data-filter-year]");
  const bodyFilter = document.querySelector("[data-filter-body]");
  const rows = Array.from(document.querySelectorAll("[data-meeting-row]"));
  const empty = document.querySelector("[data-empty]");
  if (!rows.length) return;
  const table = rows[0].closest("table");
  const header = table && table.querySelector("thead");
  if (!header || !rows.every(row => row.closest("table") === table)) return;

  const months = ["January–March", "April–June", "July–September", "October–December"];
  const records = rows.map(row => {
    const date = row.cells[0].textContent.trim();
    const match = /^(\d{4})-(0[1-9]|1[0-2])-\d{2}$/.exec(date);
    return match && {row, date, year: match[1], quarter: Math.ceil(Number(match[2]) / 3)};
  });
  // Leave the original table intact if an unexpected row format is encountered.
  if (records.some(record => !record)) return;
  records.sort((a, b) => b.date.localeCompare(a.date));
  const archive = document.createElement("div");
  archive.setAttribute("data-quarter-archive", "");
  const status = document.createElement("p");
  status.className = "muted";
  status.setAttribute("role", "status");
  const years = new Map();
  const quarters = new Map();
  function section(parent, label) {
    const details = document.createElement("details");
    const summary = document.createElement("summary");
    summary.style.cssText = "cursor:pointer;font-weight:600;padding:.65rem .25rem";
    details.style.cssText = "margin-bottom:.35rem;border-bottom:1px solid var(--line)";
    summary.textContent = label;
    details.appendChild(summary);
    parent.appendChild(details);
    return {details, summary, label, records: []};
  }
  for (const record of records) {
    let y = years.get(record.year);
    if (!y) {
      y = section(archive, record.year);
      y.details.setAttribute("data-archive-year", record.year);
      years.set(record.year, y);
    }
    const key = `${record.year}-Q${record.quarter}`;
    let q = quarters.get(key);
    if (!q) {
      q = section(y.details, `${record.year} — Q${record.quarter} (${months[record.quarter - 1]})`);
      q.details.setAttribute("data-archive-quarter", key);
      const groupTable = table.cloneNode(false);
      groupTable.removeAttribute("id");
      groupTable.setAttribute("aria-label", q.label);
      groupTable.appendChild(header.cloneNode(true));
      q.tbody = document.createElement("tbody");
      groupTable.appendChild(q.tbody);
      q.details.appendChild(groupTable);
      quarters.set(key, q);
    }
    q.tbody.appendChild(record.row);
    q.records.push(record);
    y.records.push(record);
  }
  table.replaceWith(status, archive);
  const allSections = [...years.values(), ...quarters.values()];
  years.values().next().value.details.open = true;
  quarters.values().next().value.details.open = true;
  let wasFiltering = false;
  let previousOpen = new Map();
  function apply() {
    const query = (input && input.value || "").toLowerCase().trim();
    const year = yearFilter && yearFilter.value;
    const body = bodyFilter && bodyFilter.value;
    const filtering = Boolean(query || year || body);
    if (filtering && !wasFiltering) {
      previousOpen = new Map(allSections.map(s => [s, s.details.open]));
    }
    let matched = 0;
    for (const {row} of records) {
      const hay = (row.getAttribute("data-search") || "").toLowerCase();
      const on = (!year || row.getAttribute("data-year") === year)
        && (!body || row.getAttribute("data-body") === body)
        && (!query || hay.includes(query));
      row.hidden = !on;
      if (on) matched++;
    }
    for (const s of allSections) {
      const count = s.records.filter(r => !r.row.hidden).length;
      s.summary.textContent = `${s.label} — ${count} ${count === 1 ? "meeting" : "meetings"}`;
      s.details.hidden = count === 0;
      if (filtering) s.details.open = count > 0;
      else if (wasFiltering) s.details.open = previousOpen.get(s) || false;
    }
    status.textContent = `${matched} ${filtering ? "matching " : "archived "}${matched === 1 ? "meeting" : "meetings"}`;
    status.hidden = matched === 0;
    if (empty) empty.hidden = matched > 0;
    wasFiltering = filtering;
  }
  [input, yearFilter, bodyFilter].forEach(el => el && el.addEventListener("input", apply));
  [yearFilter, bodyFilter].forEach(el => el && el.addEventListener("change", apply));
  apply();
})(document);
