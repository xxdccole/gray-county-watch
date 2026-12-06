(function () {
  const table = document.getElementById("budget-ledger");
  if (!table) return;
  const rows = Array.from(table.tBodies[0].rows);
  const q = document.getElementById("bf-q");
  const year = document.getElementById("bf-year");
  const kind = document.getElementById("bf-kind");
  const min = document.getElementById("bf-min");
  const count = document.getElementById("bf-count");
  const hay = rows.map((r) => r.textContent.toLowerCase());
  function apply() {
    const text = (q.value || "").toLowerCase().trim();
    const floor = Math.round(parseFloat(min.value || "0") * 100) || 0;
    let shown = 0;
    rows.forEach((row, i) => {
      const on =
        (!year.value || row.dataset.year === year.value) &&
        (!kind.value || row.dataset.kind === kind.value) &&
        (!floor || Number(row.dataset.amount) >= floor) &&
        (!text || hay[i].includes(text));
      row.hidden = !on;
      if (on) shown += 1;
    });
    count.textContent = shown.toLocaleString() + " of " + rows.length.toLocaleString() + " entries";
  }
  [q, year, kind, min].forEach((el) => {
    el.addEventListener("input", apply);
    el.addEventListener("change", apply);
  });
  apply();
})();
