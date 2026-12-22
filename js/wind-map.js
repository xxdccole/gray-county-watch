/* Kansas wind map. Data: data/wind-map/ks-wind.js (scripts/wind_map.py). [R3 claude-opus-5-5 2026-12-22] */
(function () {
  'use strict';
  var D = window.KS_WIND, P = D.projects, pts = D.pts;
  var COLOR = { op: '#2f80ed', bf: '#16a085', ap: '#f2c94c', ex: '#9b9b9b', pr: '#eb5757' };
  var GROUP = { id: 'same project record', near: 'within 2 km of this project', sponsor: 'FAA sponsor name',
    cluster: 'unnamed FAA studies within 3 km of each other', small: 'small sponsor, grouped by county' };
  var SHORT = { op: 'operating', bf: 'built (FAA)', ap: 'approved, not built', ex: 'expired', pr: 'proposed' };
  var on = { op: true, bf: true, ap: true, ex: true, pr: true }, sel = -1;

  var map = L.map('map', { preferCanvas: true, zoomSnap: 0.5 }).fitBounds([[36.99, -102.05], [40.0, -94.6]]);
  var esri = 'https://server.arcgisonline.com/ArcGIS/rest/services/';
  var aerial = L.tileLayer(esri + 'World_Imagery/MapServer/tile/{z}/{y}/{x}', { maxZoom: 19,
    attribution: 'Imagery &copy; Esri, Maxar, Earthstar Geographics' }).addTo(map);
  var labels = L.tileLayer(esri + 'Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}', { maxZoom: 19,
    attribution: 'Labels &copy; Esri' }).addTo(map);
  L.control.layers({ 'Aerial': aerial }, { 'Place names and boundaries': labels }, { collapsed: true }).addTo(map);

  var renderer = L.canvas({ padding: 0.5 });
  var layer = L.layerGroup().addTo(map), outlines = L.layerGroup().addTo(map);

  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); }
  function popup(q) {
    var p = P[q[2]];
    return '<b>' + esc(p.name) + '</b><br>' + esc(D.kind[q[3]]) + ' &middot; ' + esc(D.status[q[4]]) +
      (q[5] ? '<br>FAA study ' + esc(q[5]) : '') + (q[6] ? '<br>Height ' + q[6] + ' ft' : '') +
      (q[7] ? '<br>' + esc(q[7]) : '') + '<br><small>Grouped by: ' + esc(GROUP[q[8]]) + '</small>';
  }
  function hull(xy) {
    if (xy.length < 3) return xy;
    xy = xy.slice().sort(function (a, b) { return a[0] - b[0] || a[1] - b[1]; });
    function cross(o, a, b) { return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]); }
    var lo = [], up = [], i;
    for (i = 0; i < xy.length; i++) { while (lo.length >= 2 && cross(lo[lo.length - 2], lo[lo.length - 1], xy[i]) <= 0) lo.pop(); lo.push(xy[i]); }
    for (i = xy.length - 1; i >= 0; i--) { while (up.length >= 2 && cross(up[up.length - 2], up[up.length - 1], xy[i]) <= 0) up.pop(); up.push(xy[i]); }
    return lo.slice(0, -1).concat(up.slice(0, -1));
  }
  var byProj = P.map(function () { return []; });
  pts.forEach(function (q) { byProj[q[2]].push(q); });

  function draw() {
    layer.clearLayers(); outlines.clearLayers();
    var z = map.getZoom();
    byProj.forEach(function (list, i) {
      var shown = list.filter(function (q) { return on[q[4]]; });
      if (!shown.length) return;
      var h = hull(shown.map(function (q) { return [q[0], q[1]]; }));
      var b = P[i].bbox, span = Math.hypot((b[2] - b[0]) * 88, (b[3] - b[1]) * 111);  // km, rough at Kansas latitude
      if (h.length >= 3 && span < 60) {
        L.polygon(h.map(function (c) { return [c[1], c[0]]; }), { renderer: renderer, color: i === sel ? '#ffd166' : '#ffffff',
          weight: i === sel ? 3 : 1, opacity: i === sel ? 1 : 0.55, fill: i === sel, fillOpacity: 0.06, interactive: false })
          .bindTooltip(esc(P[i].name), { permanent: false, className: 'plabel', sticky: true }).addTo(outlines);
      }
      shown.forEach(function (q) {
        var big = i === sel;
        L.circleMarker([q[1], q[0]], { renderer: renderer, radius: (q[3] === 't' ? (z < 9 ? 2.5 : 3.5) : (z < 9 ? 3 : 5.5)) + (big ? 1.5 : 0),
          color: q[3] === 't' ? '#00000080' : '#ffffff', weight: q[3] === 't' ? 0.6 : 2,
          fillColor: COLOR[q[4]], fillOpacity: 0.92 }).bindPopup(function () { return popup(q); }).addTo(layer);
      });
    });
  }

  var filters = document.getElementById('filters');
  Object.keys(D.status).forEach(function (k) {
    var n = pts.filter(function (q) { return q[4] === k; }).length;
    var lab = document.createElement('label');
    lab.style.cssText = 'text-transform:none;letter-spacing:0;font-weight:500;font-size:14px;color:#22372d';
    lab.innerHTML = '<input type="checkbox" checked data-k="' + k + '"><span class="dot" style="background:' + COLOR[k] + '"></span>' +
      esc(D.status[k]) + ' (' + n.toLocaleString() + ')';
    filters.appendChild(lab);
  });
  var mt = document.createElement('div');
  mt.style.cssText = 'font-size:13px;color:#506357';
  mt.textContent = 'Small dots: turbines. Larger white-ringed dots: met towers and aircraft-detection equipment.';
  filters.appendChild(mt);
  filters.addEventListener('change', function (e) { if (e.target.dataset.k) { on[e.target.dataset.k] = e.target.checked; draw(); list(); } });

  var q = document.getElementById('q'), ul = document.getElementById('list'), count = document.getElementById('count');
  function list() {
    var t = q.value.trim().toLowerCase(), n = 0;
    ul.innerHTML = '';
    P.forEach(function (p, i) {
      var shown = byProj[i].filter(function (x) { return on[x[4]]; }).length;
      if (!shown) return;
      if (t && (p.name + ' ' + p.counties.join(' ')).toLowerCase().indexOf(t) < 0) return;
      n++;
      var li = document.createElement('li');
      if (i === sel) li.className = 'on';
      var st = Object.keys(p.status_counts).map(function (k) { return p.status_counts[k] + ' ' + SHORT[k]; }).join(', ');
      li.innerHTML = '<b>' + esc(p.name) + '</b><small>' + esc(p.counties.slice(0, 3).join(', ')) + ' &middot; ' +
        shown + ' structures' + (p.year ? ' &middot; ' + esc(p.year) : '') + (p.mw ? ' &middot; ' + p.mw + ' MW' : '') +
        '</small><small>' + esc(st) + '</small>';
      li.tabIndex = 0;
      li.onclick = li.onkeydown = function (e) {
        if (e.type === 'keydown' && e.key !== 'Enter') return;
        sel = i; draw(); list();
        var b = p.bbox; map.fitBounds([[b[1], b[0]], [b[3], b[2]]], { padding: [30, 30], maxZoom: 14 });
        if (location.hash !== '#' + p.id) history.replaceState(null, '', '#' + p.id);
      };
      ul.appendChild(li);
    });
    count.textContent = n + ' of ' + P.length + ' projects';
  }
  q.addEventListener('input', list);
  document.getElementById('all').onclick = function () { sel = -1; draw(); list(); map.fitBounds([[36.99, -102.05], [40.0, -94.6]]); history.replaceState(null, '', location.pathname); };
  var lastZ = map.getZoom();
  map.on('zoomend', function () { var z = map.getZoom(); if ((z < 9) !== (lastZ < 9)) draw(); lastZ = z; });
  draw(); list();
  var start = P.findIndex(function (p) { return '#' + p.id === location.hash; });
  if (start >= 0) { sel = start; draw(); list(); var b = P[start].bbox; map.fitBounds([[b[1], b[0]], [b[3], b[2]]], { padding: [30, 30], maxZoom: 14 }); }
  document.getElementById('notes').insertAdjacentHTML('beforeend', '<li>Data as of ' + esc(D.generated) + '. Not shown: ' +
    Object.keys(D.skipped).map(function (k) { return D.skipped[k].toLocaleString() + ' ' + esc(k); }).join('; ') + '.</li>');
})();
