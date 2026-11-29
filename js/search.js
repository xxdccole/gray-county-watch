(function () {
  const input = document.querySelector("[data-filter-q]");
  const year = document.querySelector("[data-filter-year]");
  const body = document.querySelector("[data-filter-body]");
  const rows = Array.from(document.querySelectorAll("[data-meeting-row]"));
  const empty = document.querySelector("[data-empty]");
  if (!rows.length) return;
  function apply() {
    const q = (input && input.value || "").toLowerCase().trim();
    const y = year && year.value;
    const b = body && body.value;
    let shown = 0;
    rows.forEach((row) => {
      const hay = (row.getAttribute("data-search") || "").toLowerCase();
      const okY = !y || row.getAttribute("data-year") === y;
      const okB = !b || row.getAttribute("data-body") === b;
      const okQ = !q || hay.includes(q);
      const on = okY && okB && okQ;
      row.hidden = !on;
      if (on) shown += 1;
    });
    if (empty) empty.hidden = shown > 0;
  }
  [input, year, body].forEach((el) => el && el.addEventListener("input", apply));
  [year, body].forEach((el) => el && el.addEventListener("change", apply));
  apply();
})();
