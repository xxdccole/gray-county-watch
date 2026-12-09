(function (document, fetch) {
  const period = document.querySelector("[data-filter-period]");
  const tbody = document.querySelector("[data-archive-rows]");
  if (!period || !tbody) return;
  const query = document.querySelector("[data-filter-q]");
  const body = document.querySelector("[data-filter-body]");
  const status = document.querySelector("[data-archive-status]");
  const empty = document.querySelector("[data-empty]");
  const retry = document.querySelector("[data-archive-retry]");
  const table = document.querySelector("[data-archive-table]");
  const latest = period.getAttribute("data-default-period");
  const cache = new Map([[latest, tbody.innerHTML]]);
  let loaded = latest;
  let request = 0;
  function filter() {
    if (loaded !== period.value) return;
    const q = (query.value || "").toLowerCase().trim();
    const b = body.value;
    let count = 0;
    const rows = Array.from(tbody.querySelectorAll("[data-meeting-row]"));
    for (const row of rows) {
      const matches = (!b || row.getAttribute("data-body") === b)
        && (!q || (row.getAttribute("data-search") || "").toLowerCase().includes(q));
      row.hidden = !matches;
      if (matches) count++;
    }
    empty.hidden = count !== 0;
    status.textContent = `${count} of ${rows.length} meetings in selected period`;
    table.setAttribute("aria-busy", "false");
  }
  function show(key, html) {
    tbody.innerHTML = html;
    loaded = key;
    retry.hidden = true;
    filter();
  }
  async function load() {
    const key = period.value;
    const ticket = ++request;
    retry.hidden = true;
    if (cache.has(key)) {
      show(key, cache.get(key));
      return;
    }
    loaded = null;
    tbody.innerHTML = "";
    empty.hidden = true;
    table.setAttribute("aria-busy", "true");
    status.textContent = "Loading selected meetings…";
    try {
      const option = period.options[period.selectedIndex];
      const url = option && option.getAttribute("data-url");
      if (!url) throw new Error("Missing period URL");
      const response = await fetch(url, {credentials: "same-origin"});
      if (!response.ok) throw new Error("Request failed");
      const data = await response.json();
      if (data.period !== key || typeof data.rows !== "string") throw new Error("Invalid archive response");
      cache.set(key, data.rows);
      if (ticket === request && key === period.value) show(key, data.rows);
    } catch (error) {
      if (ticket !== request || key !== period.value) return;
      table.setAttribute("aria-busy", "false");
      status.textContent = "Unable to load this period. Please retry.";
      retry.hidden = false;
    }
  }
  period.addEventListener("change", load);
  query.addEventListener("input", filter);
  body.addEventListener("change", filter);
  retry.addEventListener("click", load);
  // Keep the embedded quarter on every fresh visit, including browser form restoration.
  period.value = latest;
  filter();
})(document, window.fetch.bind(window));
