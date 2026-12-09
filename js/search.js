(function (document) {
  const input = document.querySelector("[data-filter-q]");
  const year = document.querySelector("[data-filter-year]");
  const body = document.querySelector("[data-filter-body]");
  const rows = Array.from(document.querySelectorAll("[data-meeting-row]"));
  const empty = document.querySelector("[data-empty]");
  if (!rows.length) return;
  const filters = document.querySelector(".filters");
  const limit = document.createElement("select");
  limit.setAttribute("aria-label", "Number of meetings to show");
  limit.setAttribute("data-filter-limit", "");
  for (let count = 10; count <= 100; count += 10) {
    const option = document.createElement("option");
    option.value = String(count);
    option.textContent = `Show ${count} meetings`;
    limit.appendChild(option);
  }
  limit.value = "10";
  const status = document.createElement("p");
  status.className = "muted";
  status.setAttribute("role", "status");
  status.setAttribute("aria-live", "polite");
  if (filters) {
    filters.appendChild(limit);
    filters.insertAdjacentElement("afterend", status);
  }
  function apply() {
    const q = (input && input.value || "").toLowerCase().trim();
    const y = year && year.value;
    const b = body && body.value;
    const selected = Number(limit.value);
    const max = selected >= 10 && selected <= 100 && selected % 10 === 0 ? selected : 10;
    let matched = 0;
    let shown = 0;
    rows.forEach((row) => {
      const hay = (row.getAttribute("data-search") || "").toLowerCase();
      const okY = !y || row.getAttribute("data-year") === y;
      const okB = !b || row.getAttribute("data-body") === b;
      const okQ = !q || hay.includes(q);
      const matches = okY && okB && okQ;
      if (matches) matched += 1;
      const on = matches && shown < max;
      row.hidden = !on;
      if (on) shown += 1;
    });
    status.textContent = `Showing ${shown} of ${matched} matching meetings`;
    status.hidden = matched === 0;
    if (empty) empty.hidden = matched > 0;
  }
  [input, year, body].forEach((el) => el && el.addEventListener("input", apply));
  [year, body, limit].forEach((el) => el && el.addEventListener("change", apply));
  apply();
})(document);
