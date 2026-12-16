(() => {
  'use strict';
  const byId = id => document.getElementById(id);
  const form = byId('benefit-filters');
  const data = JSON.parse(byId('project-data').textContent);
  const clean = s => s.toLowerCase().replace(/[^a-z0-9]+/g, '');
  const count = (n, word) => n + ' ' + word + (n === 1 ? '' : 's');
  const panels = data.projects.map(p => {
    const el = byId(p.id);
    const summary = el.querySelector('.benefit-feature');
    const names = [...summary.children].map(n => n.textContent);
    const rows = p.claims.map(c => ({
      p, c, el: el.querySelector('[data-key="' + c.id + '"]'),
      text: clean([p.name, p.id, p.owner, p.type, ...p.counties, c.metric, c.recipient, c.period,
        c.basis, c.amount, c.stage, ...c.sources.map(id => data.sources[id].name)].join(' '))
    }));
    const download = el.querySelector('.export-project');
    download.hidden = false;
    download.addEventListener('click', () => save(p.id, rows.filter(r => !r.el.hidden)));
    return {p, el, rows, summary, names, download};
  });
  function filter() {
    const term = clean(byId('lookup').value);
    const area = byId('area').value;
    const track = byId('track').value;
    const stage = byId('stage').value;
    let n = 0, m = 0;
    for (const {p, el, rows, summary, names, download} of panels) {
      const inArea = !area || p.counties.includes(area);
      let shown = 0;
      for (const r of rows) {
        r.el.hidden = !inArea || (track && track !== r.c.track) ||
          (stage && stage !== r.c.stage) || !r.text.includes(term);
        if (!r.el.hidden) shown++;
      }
      el.hidden = !shown;
      if (!shown) continue;
      m++;
      n += shown;
      for (const g of el.querySelectorAll('.benefit-group')) {
        g.hidden = !g.querySelector('.benefit-line:not([hidden])');
      }
      const partial = shown < rows.length;
      const narrowed = term || area || track || stage;
      el.querySelector('.filter-note').hidden = !partial;
      download.textContent = partial ? 'Download matching CSV' : 'Download project CSV';
      summary.children[0].textContent = narrowed ? count(shown, 'record') : names[0];
      summary.children[1].textContent = narrowed ?
        (area && p.counties.length > 1 ? 'Multiple counties · check each recipient' : 'Open for evidence') : names[1];
    }
    byId('benefit-match-count').textContent = count(m, 'project') + ' · ' + count(n, 'record');
    byId('no-records').hidden = !!n;
    byId('export-rows').disabled = !n;
  }
  function csvCell(v) {
    const text = String(v ?? '');
    return '"' + (/^\s*[=+@-]/.test(text) ? "'" : '') + text.replace(/"/g, '""') + '"';
  }
  function save(name, rows) {
    const table = [['reviewed', 'project_id', 'project', 'project_footprint', 'issuer_or_owner', 'scope',
      'record_id', 'category', 'metric', 'stage', 'qualifier', 'amount_or_low', 'high', 'unit',
      'recipient', 'period', 'part_of', 'split', 'basis', 'payer', 'receipt_id', 'received', 'sources', 'next_records']];
    for (const {p, c} of rows) {
      const sources = c.sources.map(id => {
        const s = data.sources[id];
        return [s.name, s.date, s.pin, s.url].join(' · ');
      });
      table.push([data.reviewed, p.id, p.name, p.counties.join(' / '), p.owner, p.scope, c.id,
        c.track, c.metric, c.stage, c.qualifier, c.amount, c.high, c.unit, c.recipient,
        c.period, c.part_of, c.split, c.basis, c.payer, c.receipt_id, c.received, sources.join(' | '), p.next]);
    }
    const csv = table.map(row => row.map(csvCell).join(',')).join('\r\n');
    const a = document.createElement('a');
    a.download = name + '-' + data.reviewed + '.csv';
    a.href = URL.createObjectURL(new Blob(['\ufeff', csv], {type:'text/csv;charset=utf-8'}));
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 10000);
  }
  form.addEventListener('input', filter);
  form.addEventListener('reset', () => setTimeout(filter, 0));
  form.addEventListener('submit', e => e.preventDefault());
  byId('export-rows').addEventListener('click', () =>
    save('project-benefits', panels.flatMap(p => p.rows).filter(r => !r.el.hidden)));
  function openProject() {
    const panel = panels.find(x => '#' + x.p.id === location.hash);
    if (!panel) return;
    if (panel.el.hidden) { form.reset(); filter(); }
    panel.el.open = true;
    panel.el.scrollIntoView();
  }
  window.addEventListener('hashchange', openProject);
  form.hidden = false;
  filter();
  openProject();
})();
