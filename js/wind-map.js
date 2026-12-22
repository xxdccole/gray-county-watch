/* Kansas energy map: wind, solar, storage, transmission and grid requests, each project with its own sublayers.
   Data: data/wind-map/ks-wind.js (scripts/wind_map.py), ks-solar.js (solar_map.py), ks-assets.js (asset_map.py).
   [R3 claude-opus-5-5 2026-12-22] */
(function () {
  'use strict';
  var W = window.KS_WIND, S = window.KS_SOLAR, A = window.KS_ASSETS, RV = window.KS_REVIEWS || {};
  var CLAIM = 'https://github.com/xxdccole/gray-county-watch/issues/new?template=kora-claim.yml&title=';
  var ITEMS = [], YEAR = 9999;
  var KS = [[36.99, -102.05], [40.0, -94.6]];
  var CAT = {}, ORDER = [];
  function cat(k, label, color, group, on) { CAT[k] = { label: label, color: color, group: group, on: on !== false }; ORDER.push(k); }
  var WC = { op: '#2f80ed', bf: '#16a085', ap: '#f2c94c', ex: '#9b9b9b', pr: '#eb5757' };
  Object.keys(W.status).forEach(function (k) { cat('wind:' + k, W.status[k], WC[k], 'Wind'); });
  var SCOL = { op: '#ff9f1c', uc: '#ffd60a', lp: '#e76f51' };
  Object.keys(S.status).forEach(function (k) { cat('solar:' + k, S.status[k], SCOL[k], 'Solar and storage'); });
  var ACOL = { grid: '#c77dff', line: '#00e5ff', permit: '#ff70a6', plant: '#cfd8dc' };
  Object.keys(A.cats).forEach(function (k) { cat(k, A.cats[k], ACOL[k], 'Grid, transmission and other records'); });
  cat('outline', 'Wind project outlines', '#ffffff', 'Grid, transmission and other records');

  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); }
  function key(name) {
    return String(name).toLowerCase().replace(/\b(llc|l\.l\.c|inc|farm|project|energy center|co)\b/g, ' ')
      .replace(/[^a-z0-9]+/g, ' ').trim().replace(/\s+wind$/, '').replace(/\s+/g, '-');
  }

  var map = L.map('map', { preferCanvas: true, zoomSnap: 0.5 }).fitBounds(KS);
  var esri = 'https://server.arcgisonline.com/ArcGIS/rest/services/';
  var aerial = L.tileLayer(esri + 'World_Imagery/MapServer/tile/{z}/{y}/{x}', { maxZoom: 19, attribution: 'Imagery &copy; Esri, Maxar, Earthstar Geographics' }).addTo(map);
  var labels = L.tileLayer(esri + 'Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}', { maxZoom: 19, attribution: 'Labels &copy; Esri' }).addTo(map);
  L.control.layers({ 'Aerial': aerial }, { 'Place names and boundaries': labels }, { collapsed: true }).addTo(map);
  var R = L.canvas({ padding: 0.5 });

  var REG = {}, LIST = [];
  function proj(name) {
    var k = key(name);
    if (!REG[k]) { REG[k] = { key: k, name: name, kinds: {}, subs: {}, order: [], on: true, open: false, bounds: L.latLngBounds([]), facts: [] }; LIST.push(REG[k]); }
    return REG[k];
  }
  function sub(p, sk, label, c) {
    if (!p.subs[sk]) { p.subs[sk] = { label: label, cat: c, layer: L.layerGroup(), n: 0, on: true }; p.order.push(sk); }
    return p.subs[sk];
  }

  // wind
  var markers = [];
  var KINDLAB = { t: 'Turbines', m: 'Met towers', a: 'Aircraft detection lighting' };
  var SHORT = { op: 'operating', bf: 'built (FAA)', ap: 'approved, not built', ex: 'approval expired', pr: 'proposed' };
  var GROUP = { id: 'same project record', near: 'within 2 km of this project', sponsor: 'FAA sponsor name',
    cluster: 'unnamed FAA studies within 3 km of each other', small: 'small sponsor, grouped by county' };
  var hullPts = {};
  W.pts.forEach(function (q) {
    var wp = W.projects[q[2]], p = proj(wp.name);
    p.kinds.wind = 1;
    var s = sub(p, q[3] + ':' + q[4], KINDLAB[q[3]] + ': ' + SHORT[q[4]], 'wind:' + q[4]);
    var m = L.circleMarker([q[1], q[0]], { renderer: R, radius: 3.5, color: q[3] === 't' ? '#00000080' : '#ffffff', weight: q[3] === 't' ? 0.6 : 2,
      fillColor: WC[q[4]], fillOpacity: 0.92 });
    m._k = q[3];
    m.bindPopup(function () {
      return '<b>' + esc(wp.name) + '</b><br>' + esc(W.kind[q[3]]) + ' &middot; ' + esc(W.status[q[4]]) + (q[5] ? '<br>FAA study ' + esc(q[5]) : '') +
        (q[6] ? '<br>Height ' + q[6] + ' ft' : '') + (q[7] ? '<br>' + esc(q[7]) : '') + (q[9] ? '<br>' + (q[4] === 'op' ? 'Online ' : 'Filed or built ') + q[9] : '') +
        '<br><small>Grouped by: ' + esc(GROUP[q[8]]) + '</small>' + (RV[p.key] ? '<br><a href="' + RV[p.key].review + '">Gray County Watch review and records</a>' : '');
    });
    s.layer.addLayer(m); s.n++; markers.push(m); ITEMS.push({ l: m, g: s.layer, y: q[9] || 0 });
    p.bounds.extend([q[1], q[0]]);
    (hullPts[p.key] = hullPts[p.key] || []).push([q[0], q[1]]);
    if (!p._w) { p._w = 1; p.facts.push((wp.counties || []).slice(0, 3).join(', ') + (wp.year ? ' · ' + wp.year : '') + (wp.mw ? ' · ' + wp.mw + ' MW' : '')); }
  });
  function hull(xy) {
    if (xy.length < 3) return xy;
    xy = xy.slice().sort(function (a, b) { return a[0] - b[0] || a[1] - b[1]; });
    function cr(o, a, b) { return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]); }
    var lo = [], up = [], i;
    for (i = 0; i < xy.length; i++) { while (lo.length >= 2 && cr(lo[lo.length - 2], lo[lo.length - 1], xy[i]) <= 0) lo.pop(); lo.push(xy[i]); }
    for (i = xy.length - 1; i >= 0; i--) { while (up.length >= 2 && cr(up[up.length - 2], up[up.length - 1], xy[i]) <= 0) up.pop(); up.push(xy[i]); }
    return lo.slice(0, -1).concat(up.slice(0, -1));
  }
  Object.keys(hullPts).forEach(function (k) {
    var p = REG[k], b = p.bounds, span = b.getSouthWest().distanceTo(b.getNorthEast()) / 1000, h = hull(hullPts[k]);
    if (h.length < 3 || span > 60) return;
    var s = sub(p, 'outline', 'Project outline (drawn around its points)', 'outline');
    s.layer.addLayer(L.polygon(h.map(function (c) { return [c[1], c[0]]; }), { renderer: R, color: '#ffffff', weight: 1.2, opacity: 0.7, fill: false, interactive: false }));
    s.n = 1;
  });

  // solar and storage
  var SP = {};
  S.projects.forEach(function (x) { SP[x.id] = x; });
  S.features.forEach(function (f) {
    var sp = SP[f.properties.project_id], p = proj(sp.name), st = f.properties.status;
    p.kinds.solar = 1;
    var s = sub(p, 's:' + f.properties.kind + ':' + st, f.properties.kind, 'solar:' + st), c = SCOL[st];
    var lay = L.geoJSON(f, { renderer: R, style: { color: c, weight: 2, fillColor: c, fillOpacity: 0.35 },
      pointToLayer: function (g, ll) { return L.circleMarker(ll, { renderer: R, radius: 6, color: '#3b1f00', weight: 1.5, fillColor: c, fillOpacity: 0.95 }); } });
    ITEMS.push({ l: lay, g: null, y: parseInt(sp.year, 10) || 0 });
    lay.bindPopup('<b>' + esc(sp.name) + '</b><br>' + esc(sp.tech.join(' + ')) + (sp.mw ? ' &middot; ' + sp.mw + ' MW' : '') + '<br>' + esc(S.status[st]) +
      '<br>' + esc(f.properties.kind) + (f.properties.detail ? '<br>' + esc(f.properties.detail) : '') +
      (f.properties.basis ? '<br><small>' + esc(f.properties.basis) + '</small>' : '') + '<br><small>Source: ' + esc(sp.source) + '</small>');
    s.layer.addLayer(lay); s.n++; ITEMS[ITEMS.length - 1].g = s.layer;
    p.bounds.extend(lay.getBounds());
    if (!p._s) { p._s = 1; p.facts.push(sp.tech.join(' + ') + (sp.mw ? ' · ' + sp.mw + ' MW' : '') + ' · ' + sp.counties.join(', ')); }
  });

  // grid requests, transmission, permits, plants
  A.features.forEach(function (f) {
    var q = f.properties, p = proj(q.project), c = ACOL[q.cat];
    p.kinds[q.cat] = 1;
    var s = sub(p, 'a:' + q.sub, q.sub, q.cat);
    var lay = L.geoJSON(f, { renderer: R,
      style: { color: c, weight: /allowance|permit area/i.test(q.sub) ? 1.5 : 3, dashArray: /superseded/i.test(q.sub) ? '6 6' : null,
        fillColor: c, fillOpacity: /allowance/i.test(q.sub) ? 0.15 : 0.25 },
      pointToLayer: function (g, ll) {
        return q.cat === 'grid' ? L.circleMarker(ll, { renderer: R, radius: 6, color: '#2a0040', weight: 2, fillColor: c, fillOpacity: 0.9 })
          : L.circleMarker(ll, { renderer: R, radius: 6, color: '#111', weight: 1.5, fillColor: c, fillOpacity: 0.95 });
      } });
    lay.bindPopup('<b>' + esc(q.project) + '</b><br>' + esc(q.sub) + (q.detail && q.detail !== q.project ? '<br>' + esc(q.detail) : '') +
      (q.mw ? '<br>' + esc(q.mw) + ' MW' : '') + (q.status ? '<br>' + esc(q.status) + (q.date ? ' (' + esc(q.date) + ')' : '') : '') +
      (q.precision ? '<br><small>Location: ' + esc(q.precision) + '</small>' : '') + (q.basis ? '<br><small>' + esc(q.basis) + '</small>' : ''));
    s.layer.addLayer(lay); s.n++; ITEMS.push({ l: lay, g: s.layer, y: parseInt(String(q.date || '').slice(0, 4), 10) || 0 });
    p.bounds.extend(lay.getBounds());
    if (q.cat === 'grid' && !p._g) { p._g = 1; p.facts.push((q.mw ? q.mw + ' MW ' : '') + (q.tech || '') + ' request'); }
  });
  LIST.sort(function (a, b) { return a.name.toLowerCase() < b.name.toLowerCase() ? -1 : 1; });

  var centres = L.layerGroup().addTo(map);
  function visible(p, sk) { var s = p.subs[sk]; return p.on && s.on && CAT[s.cat].on; }
  function refresh() {
    centres.clearLayers();
    var z = map.getZoom();
    LIST.forEach(function (p) {
      p.order.forEach(function (sk) {
        var s = p.subs[sk], v = visible(p, sk);
        if (v && !map.hasLayer(s.layer)) s.layer.addTo(map);
        if (!v && map.hasLayer(s.layer)) map.removeLayer(s.layer);
        if (v && z < 12 && s.cat.indexOf('solar:') === 0 && s.label.indexOf('Plant location') < 0 && p.bounds.isValid() && s.layer.getLayers().length) {
          centres.addLayer(L.circleMarker(p.bounds.getCenter(), { renderer: R, radius: 6, color: '#3b1f00', weight: 1.5, fillColor: CAT[s.cat].color, fillOpacity: 0.95 })
            .bindPopup('<b>' + esc(p.name) + '</b><br>' + esc(s.label) + '<br><small>Zoom in to see the outline.</small>'));
        }
      });
    });
  }
  function sizes(small) { markers.forEach(function (m) { m.setRadius(m._k === 't' ? (small ? 2.5 : 3.5) : (small ? 3 : 5.5)); }); }
  var lastSmall = map.getZoom() < 9;
  sizes(lastSmall);
  map.on('zoomend', function () {
    var small = map.getZoom() < 9;
    if (small !== lastSmall) { sizes(small); lastSmall = small; }
    refresh();
  });

  // global layer filters
  var box = document.getElementById('filters'), grp = '';
  ORDER.forEach(function (k) {
    var c = CAT[k];
    if (c.group !== grp) { grp = c.group; box.insertAdjacentHTML('beforeend', '<h3>' + esc(grp) + '</h3>'); }
    var n = 0;
    LIST.forEach(function (p) { p.order.forEach(function (sk) { if (p.subs[sk].cat === k) n += p.subs[sk].n; }); });
    box.insertAdjacentHTML('beforeend', '<label class="f"><input type="checkbox"' + (c.on ? ' checked' : '') + ' data-c="' + k + '"><span class="dot" style="background:' + c.color +
      '"></span>' + esc(c.label) + ' (' + n.toLocaleString() + ')</label>');
  });
  box.addEventListener('change', function (e) { var k = e.target.dataset.c; if (k) { CAT[k].on = e.target.checked; refresh(); list(); } });

  // context overlays (existing grid, aviation, wildlife): not projects, drawn under them
  var C = window.KS_CONTEXT, CTX = {};
  if (C) {
    map.createPane('ctx').style.zIndex = 350;
    var RC = L.canvas({ pane: 'ctx', padding: 0.3 });
    var CCOL = { tx345: '#ff3b30', tx230: '#ff9f0a', tx115: '#ffd60a', subs: '#ffffff', apt: '#64d2ff', apt_priv: '#9fb3c8', apt_mil: '#0a84ff',
      mtr: '#bf5af2', sua: '#bf5af2', lepc: '#a2845e', whcr: '#30d158',
      rules_block: '#ff453a', rules_regs: '#32d74b', rules_none: '#8e8e93', rules_unk: '#5e5ce6', tallgrass: '#ffcc00' };
    Object.keys(C.layers).forEach(function (k) { CTX[k] = { label: C.layers[k].label, group: C.layers[k].group, on: C.layers[k].on, layer: L.layerGroup(), n: 0 }; });
    C.features.forEach(function (f) {
      var q = f.properties, k = q.layer, c = CCOL[k], t = CTX[k];
      var rules = k.indexOf('rules_') === 0, area = rules || k === 'sua' || k === 'lepc' || k === 'whcr' || k === 'tallgrass';
      var lay = L.geoJSON(f, { renderer: RC, pane: 'ctx',
        style: { color: c, weight: area ? 1 : k === 'mtr' ? 1.5 : k === 'tx345' ? 2.5 : 1.8, opacity: 0.85, dashArray: k === 'mtr' ? '8 6' : null,
          fillColor: c, fillOpacity: k === 'whcr' ? 0.08 : rules ? 0.3 : area ? 0.15 : 0 },
        pointToLayer: function (g, ll) { return L.circleMarker(ll, { renderer: RC, pane: 'ctx', radius: k === 'subs' ? 4 : 5, color: '#000', weight: 1, fillColor: c, fillOpacity: 0.9 }); } });
      lay.bindPopup('<b>' + esc(q.label) + '</b>' + (q.detail ? '<br>' + q.detail.split(' | ').map(esc).join('<br>') : '') +
        (q.links ? '<br>' + q.links.map(function (l) { return '<a href="' + esc(l.u) + '" target="_blank" rel="noopener">' + esc(l.t) + '</a>'; }).join(' · ') : '') +
        '<br><small>Source: ' + esc(q.source) + '</small>', { maxWidth: 340 });
      t.layer.addLayer(lay); t.n++;
    });
    var cg = '';
    Object.keys(CTX).forEach(function (k) {
      var t = CTX[k];
      if (t.group !== cg) { cg = t.group; box.insertAdjacentHTML('beforeend', '<h3>Context: ' + esc(cg) + '</h3>'); }
      box.insertAdjacentHTML('beforeend', '<label class="f"><input type="checkbox"' + (t.on ? ' checked' : '') + ' data-x="' + k + '"><span class="dot" style="background:' + CCOL[k] +
        '"></span>' + esc(t.label) + ' (' + t.n.toLocaleString() + ')</label>');
      if (t.on) t.layer.addTo(map);
    });
    box.addEventListener('change', function (e) {
      var k = e.target.dataset.x; if (!k) return;
      CTX[k].on = e.target.checked;
      if (CTX[k].on) CTX[k].layer.addTo(map); else map.removeLayer(CTX[k].layer);
    });
  }

  // project list with sublayers
  var q = document.getElementById('q'), ul = document.getElementById('list'), count = document.getElementById('count'), sel = null;
  function shows(p) { return p.order.some(function (sk) { return CAT[p.subs[sk].cat].on; }); }
  function select(p) {
    sel = p.key; p.on = true; p.open = true; refresh(); list();
    var li = ul.querySelector('li.on'); if (li) li.scrollIntoView({ block: 'nearest' });
    if (p.bounds.isValid()) map.fitBounds(p.bounds, { padding: [30, 30], maxZoom: 15 });
    // a project with one record (e.g. a grid request sharing a substation with others): open that record
    var recs = []; p.order.forEach(function (sk) { if (visible(p, sk)) recs = recs.concat(p.subs[sk].layer.getLayers()); });
    if (recs.length === 1 && recs[0].openPopup) { var r = recs[0]; if (r.bringToFront) r.bringToFront(); r.openPopup(); }
    history.replaceState(null, '', '#' + p.key);
  }
  function list() {
    var t = q.value.trim().toLowerCase(), n = 0;
    ul.innerHTML = '';
    LIST.forEach(function (p) {
      if (!shows(p)) return;
      var text = (p.name + ' ' + p.facts.join(' ') + ' ' + Object.keys(p.kinds).join(' ') + ' ' + p.order.map(function (sk) { return p.subs[sk].label; }).join(' ')).toLowerCase();
      if (t && text.indexOf(t) < 0) return;
      n++;
      var li = document.createElement('li');
      li.dataset.key = p.key;
      if (p.key === sel) li.className = 'on';
      li.innerHTML = '<div class="row"><input type="checkbox" class="pon" aria-label="Show ' + esc(p.name) + '"' + (p.on ? ' checked' : '') + '>' +
        '<button type="button" class="pick">' + esc(p.name) + '</button><button type="button" class="exp" aria-expanded="' + p.open + '" aria-label="Layers in ' + esc(p.name) + '">' + (p.open ? '&#9662;' : '&#9656;') + '</button></div>' +
        '<small>' + esc(p.facts.join(' | ')) + (p.facts.length ? ' · ' : '') + p.order.length + ' layer' + (p.order.length > 1 ? 's' : '') + '</small>';
      var rv = RV[p.key];
      if (rv) li.querySelector('small').insertAdjacentHTML('afterend', '<small class="rv"><a href="' + rv.review + '">Gray County Watch review</a> · ' +
        rv.records.length + ' record requests, ' + rv.records.filter(function (r) { return r.sent; }).length + ' sent, ' +
        rv.records.filter(function (r) { return r.claimed; }).length + ' claimed</small>');
      if (p.open && rv) {
        var rd = document.createElement('div'); rd.className = 'recs';
        rd.innerHTML = (rv.log.length ? '<p>' + rv.log.map(function (l) { return esc(l.date + ' ' + l.office + ': ' + l.title + ' (' + l.status + ')'); }).join('<br>') + '</p>' : '') +
          '<ul>' + rv.records.slice(0, 6).map(function (r) {
            return '<li>' + esc(r.title) + ' <span>(' + esc(r.office) + ')</span> ' + (r.sent ? '<em>sent ' + esc(r.sent) + '</em>' : r.claimed ? '<em>claimed</em>' :
              '<a href="' + CLAIM + encodeURIComponent('KORA claim: ' + r.id + ' ' + r.title) + '">claim</a>') + '</li>';
          }).join('') + '</ul>' + (rv.records.length > 6 ? '<a href="' + rv.review + '">All ' + rv.records.length + ' record requests</a>' : '');
        li.appendChild(rd);
      }
      if (p.open) {
        var d = document.createElement('div'); d.className = 'subs';
        p.order.forEach(function (sk) {
          var s = p.subs[sk];
          var lab = document.createElement('label');
          lab.innerHTML = '<input type="checkbox"' + (s.on ? ' checked' : '') + (CAT[s.cat].on ? '' : ' disabled') + '><span class="dot" style="background:' + CAT[s.cat].color + '"></span>' +
            esc(s.label) + ' (' + s.n.toLocaleString() + ')';
          lab.firstChild.onchange = function (e) { s.on = e.target.checked; refresh(); };
          d.appendChild(lab);
        });
        li.appendChild(d);
      }
      li.querySelector('.pon').onchange = function (e) { p.on = e.target.checked; refresh(); };
      li.querySelector('.pick').onclick = function () { select(p); };
      li.querySelector('.exp').onclick = function () { p.open = !p.open; list(); };
      ul.appendChild(li);
    });
    count.textContent = n + ' of ' + LIST.length + ' projects';
  }
  q.addEventListener('input', list);
  document.getElementById('all').onclick = function () { sel = null; LIST.forEach(function (p) { p.on = true; }); refresh(); list(); map.fitBounds(KS); history.replaceState(null, '', location.pathname); };
  document.getElementById('none').onclick = function () { LIST.forEach(function (p) { p.on = false; }); refresh(); list(); };
  // timeline
  var ys = ITEMS.map(function (i) { return i.y; }).filter(function (y) { return y > 1990; });
  var ymin = Math.min.apply(null, ys), ymax = Math.max.apply(null, ys), tl = document.getElementById('year'), tv = document.getElementById('yearv');
  tl.min = ymin; tl.max = ymax; tl.value = ymax; tv.textContent = ymax + ' (all)';
  tl.addEventListener('input', function () {
    YEAR = +tl.value; tv.textContent = YEAR + (YEAR === ymax ? ' (all)' : '');
    ITEMS.forEach(function (i) {
      if (!i.g) return;
      var show = !i.y || i.y <= YEAR, has = i.g.hasLayer(i.l);
      if (show && !has) i.g.addLayer(i.l); else if (!show && has) i.g.removeLayer(i.l);
    });
    refresh();  // solar overview dots follow the timeline too
  });
  refresh(); list();
  function fromHash() { var h = decodeURIComponent(location.hash.slice(1)); if (h && REG[h] && h !== sel) select(REG[h]); }
  window.addEventListener('hashchange', fromHash);
  fromHash();
  document.getElementById('notes').insertAdjacentHTML('beforeend', '<li>Data as of ' + esc(W.generated) + '. Wind studies not shown: ' +
    Object.keys(W.skipped).map(function (k) { return W.skipped[k].toLocaleString() + ' ' + esc(k); }).join('; ') + '.</li>');
  window.KS_MAP = { reg: REG, list: LIST, cat: CAT, ctx: CTX, refresh: refresh, reviews: RV };
})();
