/* Aadhi App Kit runtime: renders a complete business application from window.APP_SPEC.
   Data stays in the browser (localStorage). No network calls, no external resources. */
(function () {
  'use strict';
  var SPEC = window.APP_SPEC || {title: 'App', entities: []};
  var ENTITIES = SPEC.entities || [];
  var BASE = 'aadhi-kit:' + (SPEC.id || SPEC.title || 'app') + ':';
  var STORE = BASE;
  var ACCOUNTS = SPEC.accounts && SPEC.accounts.enabled ? SPEC.accounts : null;
  var USER = null;
  var CURRENCY = SPEC.currency || 'INR';
  var PAGE_SIZE = 12;
  var state = {route: '', search: {}, filters: {}, sort: {}, page: {}, view: {}};

  /* ------------------------------------------------------------------ helpers */
  function $(sel, root) { return (root || document).querySelector(sel); }
  function el(tag, attrs, children) {
    var node = document.createElement(tag);
    if (attrs) Object.keys(attrs).forEach(function (k) {
      var v = attrs[k];
      if (v === null || v === undefined || v === false) return;
      if (k === 'text') node.textContent = v;
      else if (k === 'class') node.className = v;
      else if (k.slice(0, 2) === 'on') node.addEventListener(k.slice(2), v);
      else if (k === 'style') node.setAttribute('style', v);
      else node.setAttribute(k, v === true ? '' : v);
    });
    (children || []).forEach(function (c) { if (c !== null && c !== undefined && c !== false) node.appendChild(typeof c === 'string' || typeof c === 'number' ? document.createTextNode(String(c)) : c); });
    return node;
  }
  function entity(id) { for (var i = 0; i < ENTITIES.length; i++) if (ENTITIES[i].id === id) return ENTITIES[i]; return null; }
  function field(ent, key) { for (var i = 0; i < ent.fields.length; i++) if (ent.fields[i].key === key) return ent.fields[i]; return null; }
  function titleField(ent) { var f = ent.fields.filter(function (x) { return x.type === 'text'; })[0]; return f ? f.key : ent.fields[0].key; }
  function uid() { return Date.now().toString(36) + Math.random().toString(36).slice(2, 7); }
  function hue(text) { var h = 0; String(text).split('').forEach(function (c) { h = (h * 31 + c.charCodeAt(0)) % 360; }); return h; }
  var moneyFmt;
  try { moneyFmt = new Intl.NumberFormat(CURRENCY === 'INR' ? 'en-IN' : undefined, {style: 'currency', currency: CURRENCY, maximumFractionDigits: 0}); }
  catch (e) { moneyFmt = new Intl.NumberFormat(undefined, {maximumFractionDigits: 0}); }
  var numFmt = new Intl.NumberFormat(CURRENCY === 'INR' ? 'en-IN' : undefined, {maximumFractionDigits: 2});
  function fmtDate(v) { if (!v) return ''; var d = new Date(v + (String(v).length === 10 ? 'T00:00:00' : '')); return isNaN(d) ? String(v) : d.toLocaleDateString(undefined, {day: 'numeric', month: 'short', year: 'numeric'}); }
  function display(ent, f, value) {
    if (value === undefined || value === null || value === '') return '';
    switch (f.type) {
      case 'money': return moneyFmt.format(Number(value) || 0);
      case 'number': return numFmt.format(Number(value) || 0);
      case 'percent': return numFmt.format(Number(value) || 0) + '%';
      case 'date': return fmtDate(value);
      case 'checkbox': return value ? 'Yes' : 'No';
      case 'relation': var other = entity(f.relation); if (!other) return String(value); var rec = load(other.id).filter(function (r) { return r.id === value; })[0]; return rec ? String(rec[titleField(other)] || '') : '';
      default: return String(value);
    }
  }
  function cell(ent, f, value) {
    if (f.type === 'select' && value) return el('span', {class: 'kit-badge', style: '--h:' + hue(value), text: value});
    if (f.type === 'rating') { var n = Math.max(0, Math.min(5, Number(value) || 0)); return el('span', {class: 'kit-stars', 'aria-label': n + ' of 5', text: '★★★★★'.slice(0, n) + '☆☆☆☆☆'.slice(0, 5 - n)}); }
    if (f.type === 'checkbox') return el('span', {class: 'kit-check', 'data-on': value ? 'true' : 'false', text: value ? '✓' : '–'});
    if (f.type === 'email' && value) return el('a', {href: 'mailto:' + value, text: value});
    return document.createTextNode(display(ent, f, value));
  }

  /* ------------------------------------------------------------------ storage */
  function load(id) {
    try { var raw = localStorage.getItem(STORE + id); if (raw) return JSON.parse(raw); } catch (e) { /* fall through */ }
    var ent = entity(id); var seeded = (ent.records || []).map(function (r) { var c = {}; Object.keys(r).forEach(function (k) { c[k] = r[k]; }); c.id = c.id || uid(); return c; });
    resolveRelations(ent, seeded); save(id, seeded); return seeded;
  }
  function save(id, rows) { try { localStorage.setItem(STORE + id, JSON.stringify(rows)); } catch (e) { toast('Could not save: storage is full'); } }
  function resolveRelations(ent, rows) {
    ent.fields.forEach(function (f) {
      if (f.type !== 'relation') return;
      var other = entity(f.relation); if (!other) return;
      var others = load(other.id), tf = titleField(other);
      rows.forEach(function (r) {
        if (!r[f.key]) return;
        var match = others.filter(function (o) { return o.id === r[f.key] || String(o[tf]).toLowerCase() === String(r[f.key]).toLowerCase(); })[0];
        r[f.key] = match ? match.id : (others[0] ? others[0].id : '');
      });
    });
  }

  /* ------------------------------------------------------------------ toast + modal */
  function toast(message) {
    document.querySelectorAll('.kit-toast').forEach(function (old) { old.remove(); });
    var t = el('div', {class: 'kit-toast', role: 'status', text: message});
    document.body.appendChild(t); setTimeout(function () { t.classList.add('out'); }, 2400); setTimeout(function () { t.remove(); }, 2900);
  }
  function modal(title, body, actions) {
    var back = el('div', {class: 'kit-modal-back'});
    var box = el('div', {class: 'kit-modal', role: 'dialog', 'aria-modal': 'true', 'aria-label': title}, [
      el('div', {class: 'kit-modal-head'}, [el('h2', {text: title}), el('button', {type: 'button', class: 'kit-icon-btn', 'aria-label': 'Close', text: '×', onclick: close})]),
      body, actions ? el('div', {class: 'kit-modal-actions'}, actions) : null]);
    function close() { back.remove(); document.removeEventListener('keydown', esc); }
    function esc(e) { if (e.key === 'Escape') close(); }
    back.addEventListener('click', function (e) { if (e.target === back) close(); });
    document.addEventListener('keydown', esc);
    back.appendChild(box); document.body.appendChild(back);
    var first = box.querySelector('input,select,textarea,button:not(.kit-icon-btn)'); if (first) first.focus();
    return close;
  }
  function confirmBox(message, onYes) {
    var close = modal('Please confirm', el('p', {text: message}), [
      el('button', {type: 'button', class: 'kit-btn', text: 'Cancel', onclick: function () { close(); }}),
      el('button', {type: 'button', class: 'kit-btn danger', text: 'Delete', onclick: function () { close(); onYes(); }})]);
  }

  /* ------------------------------------------------------------------ forms */
  function input(ent, f, value) {
    var id = 'f-' + ent.id + '-' + f.key, common = {id: id, name: f.key, required: f.required ? true : null};
    var node;
    if (f.type === 'select') {
      node = el('select', common, [el('option', {value: '', text: 'Choose…'})].concat((f.options || []).map(function (o) { return el('option', {value: o, text: o, selected: o === value ? true : null}); })));
    } else if (f.type === 'relation') {
      var other = entity(f.relation), rows = other ? load(other.id) : [], tf = other ? titleField(other) : '';
      node = el('select', common, [el('option', {value: '', text: 'Choose…'})].concat(rows.map(function (r) { return el('option', {value: r.id, text: r[tf], selected: r.id === value ? true : null}); })));
    } else if (f.type === 'textarea') {
      node = el('textarea', Object.assign({rows: 3}, common)); node.value = value || '';
    } else if (f.type === 'checkbox') {
      node = el('input', Object.assign({type: 'checkbox', checked: value ? true : null}, common));
    } else if (f.type === 'rating') {
      node = el('select', common, [0, 1, 2, 3, 4, 5].map(function (n) { return el('option', {value: n, text: n ? '★★★★★'.slice(0, n) : 'No rating', selected: Number(value) === n ? true : null}); }));
    } else {
      var type = {number: 'number', money: 'number', percent: 'number', date: 'date', email: 'email', phone: 'tel', url: 'url'}[f.type] || 'text';
      node = el('input', Object.assign({type: type, value: value === undefined || value === null ? '' : value, step: type === 'number' ? 'any' : null, min: f.type === 'money' ? '0' : null}, common));
    }
    return el('label', {class: 'kit-field' + (f.type === 'textarea' ? ' wide' : ''), for: id}, [el('span', {text: f.label + (f.required ? ' *' : '')}), node]);
  }
  function openForm(ent, record) {
    var editing = Boolean(record);
    var form = el('form', {class: 'kit-form', novalidate: true}, ent.fields.map(function (f) { return input(ent, f, record ? record[f.key] : (f.type === 'date' && f.key.indexOf('date') > -1 ? '' : undefined)); }));
    var error = el('p', {class: 'kit-error', role: 'alert'});
    form.appendChild(error);
    var close = modal((editing ? 'Edit ' : 'New ') + ent.singular.toLowerCase(), form, [
      el('button', {type: 'button', class: 'kit-btn', text: 'Cancel', onclick: function () { close(); }}),
      el('button', {type: 'button', class: 'kit-btn primary', text: editing ? 'Save changes' : 'Add ' + ent.singular.toLowerCase(), onclick: submit})]);
    form.addEventListener('submit', function (e) { e.preventDefault(); submit(); });
    function submit() {
      if (!form.checkValidity()) { var bad = form.querySelector(':invalid'); error.textContent = (bad && bad.closest('label').querySelector('span').textContent.replace(' *', '')) + ': ' + (bad ? bad.validationMessage : 'check this field'); if (bad) bad.focus(); return; }
      var rows = load(ent.id), data = record ? Object.assign({}, record) : {id: uid(), created: new Date().toISOString().slice(0, 10)};
      ent.fields.forEach(function (f) {
        var node = form.elements[f.key];
        data[f.key] = f.type === 'checkbox' ? node.checked : (['number', 'money', 'percent', 'rating'].indexOf(f.type) > -1 ? (node.value === '' ? '' : Number(node.value)) : node.value.trim());
      });
      if (record) rows = rows.map(function (r) { return r.id === record.id ? data : r; }); else rows.unshift(data);
      save(ent.id, rows); close(); toast(ent.singular + (editing ? ' updated' : ' added')); render();
    }
  }
  function remove(ent, record) {
    confirmBox('Delete “' + (record[titleField(ent)] || ent.singular) + '”? This cannot be undone.', function () {
      save(ent.id, load(ent.id).filter(function (r) { return r.id !== record.id; })); toast(ent.singular + ' deleted'); closeDrawer(); render();
    });
  }

  /* ------------------------------------------------------------------ drawer */
  function closeDrawer() { var d = $('.kit-drawer'); if (d) d.remove(); }
  function openDrawer(ent, record) {
    closeDrawer();
    var list = el('dl', {class: 'kit-details'});
    ent.fields.forEach(function (f) { list.appendChild(el('dt', {text: f.label})); list.appendChild(el('dd', null, [record[f.key] === undefined || record[f.key] === '' ? el('span', {class: 'kit-muted', text: '—'}) : cell(ent, f, record[f.key])])); });
    var related = [];
    ENTITIES.forEach(function (other) {
      other.fields.forEach(function (f) {
        if (f.type === 'relation' && f.relation === ent.id) {
          var rows = load(other.id).filter(function (r) { return r[f.key] === record.id; });
          if (rows.length) related.push(el('section', {class: 'kit-related'}, [el('h3', {text: other.name + ' (' + rows.length + ')'}),
            el('ul', null, rows.slice(0, 8).map(function (r) { return el('li', null, [el('button', {type: 'button', class: 'kit-link', text: r[titleField(other)], onclick: function () { openDrawer(other, r); }})]); }))]));
        }
      });
    });
    var drawer = el('aside', {class: 'kit-drawer', 'aria-label': ent.singular + ' details'}, [
      el('div', {class: 'kit-drawer-head'}, [el('div', null, [el('small', {text: ent.singular}), el('h2', {text: record[titleField(ent)] || ent.singular})]),
        el('button', {type: 'button', class: 'kit-icon-btn', 'aria-label': 'Close details', text: '×', onclick: closeDrawer})]),
      list].concat(related).concat([el('div', {class: 'kit-drawer-actions'}, [
        el('button', {type: 'button', class: 'kit-btn primary', text: 'Edit', onclick: function () { openForm(ent, record); }}),
        el('button', {type: 'button', class: 'kit-btn danger', text: 'Delete', onclick: function () { remove(ent, record); }})])]));
    document.body.appendChild(drawer);
  }

  /* ------------------------------------------------------------------ metrics + charts */
  function matches(r, filter) {
    if (!filter || !filter.field) return true;
    var v = r[filter.field];
    if (filter.equals !== undefined) return String(v) === String(filter.equals);
    if (filter.not !== undefined) return String(v) !== String(filter.not);
    return true;
  }
  function compute(m) {
    var ent = entity(m.entity); if (!ent) return {value: 0, text: '0'};
    var rows = load(ent.id).filter(function (r) { return matches(r, m.filter); });
    var f = m.field ? field(ent, m.field) : null, nums = rows.map(function (r) { return Number(r[m.field]) || 0; });
    var value = m.op === 'sum' ? nums.reduce(function (a, b) { return a + b; }, 0) : m.op === 'avg' ? (nums.length ? nums.reduce(function (a, b) { return a + b; }, 0) / nums.length : 0) : rows.length;
    return {value: value, text: f && f.type === 'money' && m.op !== 'count' ? moneyFmt.format(value) : numFmt.format(value) + (f && f.type === 'percent' && m.op !== 'count' ? '%' : '')};
  }
  function groups(c) {
    var ent = entity(c.entity); if (!ent) return [];
    var f = field(ent, c.groupBy), rows = load(ent.id), map = {};
    var order = f && f.options ? f.options.slice() : [];
    rows.forEach(function (r) {
      var key = r[c.groupBy];
      if (f && f.type === 'date') key = key ? String(key).slice(0, 7) : '';
      else if (f && f.type === 'relation') key = display(ent, f, key);
      key = key === undefined || key === '' ? 'Not set' : String(key);
      map[key] = (map[key] || 0) + (c.op === 'sum' ? (Number(r[c.field]) || 0) : 1);
    });
    var keys = Object.keys(map);
    if (f && f.type === 'date') keys.sort(); else keys.sort(function (a, b) { var ia = order.indexOf(a), ib = order.indexOf(b); return ia > -1 && ib > -1 ? ia - ib : map[b] - map[a]; });
    return keys.map(function (k) { return {label: f && f.type === 'date' && k !== 'Not set' ? new Date(k + '-01T00:00:00').toLocaleDateString(undefined, {month: 'short', year: '2-digit'}) : k, value: map[k]}; });
  }
  function chartValue(c, v) { var ent = entity(c.entity), f = ent && c.field ? field(ent, c.field) : null; return c.op === 'sum' && f && f.type === 'money' ? moneyFmt.format(v) : numFmt.format(v); }
  var NS = 'http://www.w3.org/2000/svg';
  function svg(tag, attrs) { var n = document.createElementNS(NS, tag); Object.keys(attrs).forEach(function (k) { n.setAttribute(k, attrs[k]); }); return n; }
  function chart(c) {
    var data = groups(c), body;
    if (!data.length) body = el('p', {class: 'kit-muted', text: 'No data yet.'});
    else if (c.type === 'donut') {
      var total = data.reduce(function (a, d) { return a + d.value; }, 0) || 1, s = svg('svg', {viewBox: '0 0 42 42', class: 'kit-donut', role: 'img', 'aria-label': c.title}), offset = 25;
      s.appendChild(svg('circle', {cx: 21, cy: 21, r: 15.915, fill: 'none', 'stroke-width': 6, class: 'kit-donut-track'}));
      data.forEach(function (d) { var pct = 100 * d.value / total; s.appendChild(svg('circle', {cx: 21, cy: 21, r: 15.915, fill: 'none', 'stroke-width': 6, stroke: 'hsl(' + hue(d.label) + ' 70% 55%)', 'stroke-dasharray': pct + ' ' + (100 - pct), 'stroke-dashoffset': offset})); offset -= pct; });
      body = el('div', {class: 'kit-donut-wrap'}, [s, el('ul', {class: 'kit-legend'}, data.map(function (d) { return el('li', null, [el('i', {style: 'background:hsl(' + hue(d.label) + ' 70% 55%)'}), el('span', {text: d.label}), el('b', {text: chartValue(c, d.value)})]); }))]);
    } else if (c.type === 'line') {
      var max = Math.max.apply(null, data.map(function (d) { return d.value; })) || 1, w = 300, h = 120, step = data.length > 1 ? w / (data.length - 1) : w;
      var pts = data.map(function (d, i) { return [data.length > 1 ? i * step : w / 2, h - (d.value / max) * (h - 10) - 5]; });
      var line = svg('svg', {viewBox: '-6 0 ' + (w + 12) + ' ' + (h + 20), class: 'kit-line', role: 'img', 'aria-label': c.title});
      line.appendChild(svg('path', {d: 'M' + pts.map(function (p) { return p.join(','); }).join(' L') + ' L' + pts[pts.length - 1][0] + ',' + h + ' L0,' + h + ' Z', class: 'kit-line-area'}));
      line.appendChild(svg('polyline', {points: pts.map(function (p) { return p.join(','); }).join(' '), class: 'kit-line-stroke'}));
      pts.forEach(function (p, i) { line.appendChild(svg('circle', {cx: p[0], cy: p[1], r: 3, class: 'kit-line-dot'})); var t = svg('text', {x: p[0], y: h + 16, 'text-anchor': 'middle', class: 'kit-line-label'}); t.textContent = data[i].label; line.appendChild(t); });
      body = line;
    } else {
      var top = Math.max.apply(null, data.map(function (d) { return d.value; })) || 1;
      body = el('ul', {class: 'kit-bars'}, data.slice(0, 8).map(function (d) { return el('li', null, [el('span', {text: d.label}), el('div', {class: 'kit-bar'}, [el('i', {style: 'width:' + Math.max(2, 100 * d.value / top) + '%'})]), el('b', {text: chartValue(c, d.value)})]); }));
    }
    return el('section', {class: 'kit-card kit-chart'}, [el('h3', {text: c.title}), body]);
  }

  /* ------------------------------------------------------------------ pages */
  function dashboard() {
    var dash = SPEC.dashboard || {};
    var wrap = el('div', {class: 'kit-page'});
    wrap.appendChild(el('div', {class: 'kit-hero'}, [el('div', null, [el('h1', {text: SPEC.title}), el('p', {text: SPEC.tagline || ''})]),
      ENTITIES[0] ? el('button', {type: 'button', class: 'kit-btn primary', text: 'New ' + ENTITIES[0].singular.toLowerCase(), onclick: function () { openForm(ENTITIES[0]); }}) : null]));
    wrap.appendChild(el('div', {class: 'kit-metrics'}, (dash.metrics || []).map(function (m) {
      var r = compute(m), ent = entity(m.entity);
      return el('a', {class: 'kit-card kit-metric', href: '#/' + (ent ? ent.id : ''), style: '--h:' + hue(m.label)}, [el('span', {text: m.label}), el('strong', {text: r.text}), m.hint ? el('small', {text: m.hint}) : null]);
    })));
    wrap.appendChild(el('div', {class: 'kit-charts'}, (dash.charts || []).map(chart)));
    var recentEnt = ENTITIES[0];
    if (recentEnt) {
      var tf = titleField(recentEnt), rows = load(recentEnt.id).slice(0, 6), extra = recentEnt.fields.filter(function (f) { return f.key !== tf; }).slice(0, 2);
      wrap.appendChild(el('section', {class: 'kit-card'}, [el('div', {class: 'kit-card-head'}, [el('h3', {text: 'Latest ' + recentEnt.name.toLowerCase()}), el('a', {href: '#/' + recentEnt.id, text: 'View all'})]),
        rows.length ? el('ul', {class: 'kit-recent'}, rows.map(function (r) { return el('li', null, [el('button', {type: 'button', class: 'kit-link', text: r[tf] || recentEnt.singular, onclick: function () { openDrawer(recentEnt, r); }}),
          el('span', null, extra.map(function (f) { return el('span', {class: 'kit-recent-item'}, [cell(recentEnt, f, r[f.key])]); }))]); }))
          : el('p', {class: 'kit-muted', text: 'Nothing here yet.'})]));
    }
    return wrap;
  }

  function filtered(ent) {
    var q = (state.search[ent.id] || '').toLowerCase(), filters = state.filters[ent.id] || {};
    var rows = load(ent.id).filter(function (r) {
      if (q && !ent.fields.some(function (f) { return display(ent, f, r[f.key]).toLowerCase().indexOf(q) > -1; })) return false;
      return Object.keys(filters).every(function (k) { return !filters[k] || String(r[k]) === filters[k]; });
    });
    var s = state.sort[ent.id];
    if (s) { var f = field(ent, s.key), numeric = f && ['number', 'money', 'percent', 'rating'].indexOf(f.type) > -1;
      rows.sort(function (a, b) { var x = a[s.key], y = b[s.key]; var c = numeric ? (Number(x) || 0) - (Number(y) || 0) : String(display(ent, f, x)).localeCompare(String(display(ent, f, y))); return s.dir * c; }); }
    return rows;
  }
  function toCsv(ent, rows) {
    var q = function (v) { v = v === undefined || v === null ? '' : String(v); return /[",\n]/.test(v) ? '"' + v.replace(/"/g, '""') + '"' : v; };
    return [ent.fields.map(function (f) { return q(f.label); }).join(',')].concat(rows.map(function (r) { return ent.fields.map(function (f) { return q(f.type === 'relation' ? display(ent, f, r[f.key]) : r[f.key]); }).join(','); })).join('\n');
  }
  function parseCsv(text) {
    var rows = [], row = [], cur = '', quoted = false;
    for (var i = 0; i < text.length; i++) { var ch = text[i];
      if (quoted) { if (ch === '"' && text[i + 1] === '"') { cur += '"'; i++; } else if (ch === '"') quoted = false; else cur += ch; }
      else if (ch === '"') quoted = true; else if (ch === ',') { row.push(cur); cur = ''; } else if (ch === '\n' || ch === '\r') { if (ch === '\r' && text[i + 1] === '\n') i++; row.push(cur); rows.push(row); row = []; cur = ''; } else cur += ch; }
    if (cur || row.length) { row.push(cur); rows.push(row); }
    return rows.filter(function (r) { return r.some(function (c) { return c.trim(); }); });
  }
  function download(name, text, type) { var a = el('a', {href: URL.createObjectURL(new Blob([text], {type: type || 'text/csv'})), download: name}); document.body.appendChild(a); a.click(); a.remove(); }
  function importCsv(ent) {
    var picker = el('input', {type: 'file', accept: '.csv,text/csv'});
    picker.addEventListener('change', function () {
      var file = picker.files[0]; if (!file) return;
      file.text().then(function (text) {
        var rows = parseCsv(text); if (rows.length < 2) return toast('The file has no rows');
        var head = rows[0].map(function (h) { return h.trim().toLowerCase(); });
        var added = rows.slice(1).map(function (cells) { var r = {id: uid()}; ent.fields.forEach(function (f) { var i = head.indexOf(f.label.toLowerCase()); if (i < 0) i = head.indexOf(f.key); if (i > -1) r[f.key] = ['number', 'money', 'percent', 'rating'].indexOf(f.type) > -1 ? Number(cells[i]) || 0 : cells[i]; }); return r; });
        resolveRelations(ent, added); save(ent.id, added.concat(load(ent.id))); toast(added.length + ' ' + ent.name.toLowerCase() + ' imported'); render();
      });
    });
    picker.click();
  }

  function table(ent, rows) {
    var cols = ent.fields.filter(function (f) { return f.type !== 'textarea'; }).slice(0, 7);
    var page = Math.min(state.page[ent.id] || 0, Math.max(0, Math.ceil(rows.length / PAGE_SIZE) - 1));
    var s = state.sort[ent.id] || {};
    var head = el('tr', null, cols.map(function (f) {
      return el('th', {scope: 'col', 'aria-sort': s.key === f.key ? (s.dir > 0 ? 'ascending' : 'descending') : null}, [el('button', {type: 'button', class: 'kit-sort', text: f.label + (s.key === f.key ? (s.dir > 0 ? ' ↑' : ' ↓') : ''), onclick: function () {
        state.sort[ent.id] = {key: f.key, dir: s.key === f.key ? -s.dir : 1}; render(); }})]);
    }).concat([el('th', {scope: 'col'}, [el('span', {class: 'kit-sr', text: 'Actions'})])]));
    var body = el('tbody', null, rows.slice(page * PAGE_SIZE, page * PAGE_SIZE + PAGE_SIZE).map(function (r) {
      return el('tr', {tabindex: 0, onclick: function (e) { if (!e.target.closest('button,a')) openDrawer(ent, r); }, onkeydown: function (e) { if (e.key === 'Enter') openDrawer(ent, r); }},
        cols.map(function (f, i) { return el('td', {'data-label': f.label}, [i === 0 ? el('strong', null, [cell(ent, f, r[f.key])]) : cell(ent, f, r[f.key])]); }).concat([
          el('td', {class: 'kit-row-actions'}, [el('button', {type: 'button', class: 'kit-btn small', text: 'Edit', onclick: function () { openForm(ent, r); }}),
            el('button', {type: 'button', class: 'kit-icon-btn', 'aria-label': 'Delete', text: '🗑', onclick: function () { remove(ent, r); }})])]));
    }));
    var pages = Math.ceil(rows.length / PAGE_SIZE);
    return el('div', {class: 'kit-card kit-table-card'}, [
      rows.length ? el('div', {class: 'kit-table-scroll'}, [el('table', {class: 'kit-table'}, [el('thead', null, [head]), body])])
        : el('div', {class: 'kit-empty'}, [el('strong', {text: 'No ' + ent.name.toLowerCase() + ' found'}), el('p', {text: 'Try a different search, or add the first one.'}), el('button', {type: 'button', class: 'kit-btn primary', text: 'New ' + ent.singular.toLowerCase(), onclick: function () { openForm(ent); }})]),
      pages > 1 ? el('div', {class: 'kit-pager'}, [el('span', {text: 'Page ' + (page + 1) + ' of ' + pages + ' · ' + rows.length + ' total'}),
        el('button', {type: 'button', class: 'kit-btn small', text: 'Previous', disabled: page === 0 ? true : null, onclick: function () { state.page[ent.id] = page - 1; render(); }}),
        el('button', {type: 'button', class: 'kit-btn small', text: 'Next', disabled: page >= pages - 1 ? true : null, onclick: function () { state.page[ent.id] = page + 1; render(); }})]) : null]);
  }

  function board(ent, rows) {
    var f = field(ent, ent.board), tf = titleField(ent), sub = ent.fields.filter(function (x) { return x.key !== tf && x.key !== ent.board && x.type !== 'textarea'; }).slice(0, 2);
    return el('div', {class: 'kit-board'}, (f.options || []).map(function (option) {
      var items = rows.filter(function (r) { return r[ent.board] === option; });
      var col = el('section', {class: 'kit-column', 'aria-label': option}, [el('header', null, [el('span', {class: 'kit-badge', style: '--h:' + hue(option), text: option}), el('small', {text: String(items.length)})])].concat(items.map(function (r) {
        return el('article', {class: 'kit-tile', draggable: 'true', tabindex: 0, ondragstart: function (e) { e.dataTransfer.setData('text/plain', r.id); }, onclick: function () { openDrawer(ent, r); }, onkeydown: function (e) { if (e.key === 'Enter') openDrawer(ent, r); }},
          [el('strong', {text: r[tf] || ent.singular})].concat(sub.map(function (s) { return el('small', null, [cell(ent, s, r[s.key])]); })));
      })));
      col.addEventListener('dragover', function (e) { e.preventDefault(); col.classList.add('over'); });
      col.addEventListener('dragleave', function () { col.classList.remove('over'); });
      col.addEventListener('drop', function (e) { e.preventDefault(); var id = e.dataTransfer.getData('text/plain');
        save(ent.id, load(ent.id).map(function (r) { if (r.id === id) r[ent.board] = option; return r; })); toast('Moved to ' + option); render(); });
      return col;
    }));
  }

  function calendar(ent, rows) {
    var key = ent.calendar, now = state.month || new Date(), y = now.getFullYear(), m = now.getMonth();
    var first = new Date(y, m, 1), start = (first.getDay() + 6) % 7, days = new Date(y, m + 1, 0).getDate(), tf = titleField(ent);
    var grid = el('div', {class: 'kit-cal-grid'}, ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'].map(function (d) { return el('b', {text: d}); }));
    for (var i = 0; i < start; i++) grid.appendChild(el('div', {class: 'kit-cal-day empty'}));
    for (var d = 1; d <= days; d++) {
      var iso = y + '-' + String(m + 1).padStart(2, '0') + '-' + String(d).padStart(2, '0');
      var items = rows.filter(function (r) { return String(r[key] || '').slice(0, 10) === iso; });
      grid.appendChild(el('div', {class: 'kit-cal-day' + (iso === new Date().toISOString().slice(0, 10) ? ' today' : '')}, [el('span', {text: String(d)})].concat(items.slice(0, 3).map(function (r) {
        return el('button', {type: 'button', class: 'kit-cal-item', text: r[tf], onclick: function () { openDrawer(ent, r); }}); })).concat(items.length > 3 ? [el('small', {text: '+' + (items.length - 3) + ' more'})] : [])));
    }
    return el('div', {class: 'kit-card'}, [el('div', {class: 'kit-card-head'}, [
      el('button', {type: 'button', class: 'kit-btn small', text: '‹ Previous', onclick: function () { state.month = new Date(y, m - 1, 1); render(); }}),
      el('h3', {text: first.toLocaleDateString(undefined, {month: 'long', year: 'numeric'})}),
      el('button', {type: 'button', class: 'kit-btn small', text: 'Next ›', onclick: function () { state.month = new Date(y, m + 1, 1); render(); }})]), grid]);
  }

  function entityPage(ent) {
    var rows = filtered(ent), views = [['table', 'Table']];
    if (ent.board && field(ent, ent.board)) views.push(['board', 'Board']);
    if (ent.calendar && field(ent, ent.calendar)) views.push(['calendar', 'Calendar']);
    var view = state.view[ent.id] || (ent.board ? 'board' : 'table'); if (!views.some(function (v) { return v[0] === view; })) view = 'table';
    var search = el('input', {type: 'search', placeholder: 'Search ' + ent.name.toLowerCase(), value: state.search[ent.id] || '', 'aria-label': 'Search ' + ent.name.toLowerCase()});
    search.addEventListener('input', function () { state.search[ent.id] = search.value; state.page[ent.id] = 0; renderKeepFocus(); });
    var filterFields = ent.fields.filter(function (f) { return f.type === 'select'; }).slice(0, 2);
    var tools = el('div', {class: 'kit-tools'}, [search].concat(filterFields.map(function (f) {
      var s = el('select', {'aria-label': 'Filter by ' + f.label}, [el('option', {value: '', text: 'Any ' + f.label.toLowerCase()})].concat(f.options.map(function (o) { return el('option', {value: o, text: o, selected: (state.filters[ent.id] || {})[f.key] === o ? true : null}); })));
      s.addEventListener('change', function () { state.filters[ent.id] = Object.assign({}, state.filters[ent.id], (function () { var o = {}; o[f.key] = s.value; return o; })()); state.page[ent.id] = 0; render(); });
      return s;
    })).concat([views.length > 1 ? el('div', {class: 'kit-seg', role: 'group', 'aria-label': 'View'}, views.map(function (v) { return el('button', {type: 'button', 'aria-pressed': view === v[0] ? 'true' : 'false', text: v[1], onclick: function () { state.view[ent.id] = v[0]; render(); }}); })) : null,
      el('span', {class: 'kit-grow'}),
      el('button', {type: 'button', class: 'kit-btn', text: 'Import', onclick: function () { importCsv(ent); }}),
      el('button', {type: 'button', class: 'kit-btn', text: 'Export', onclick: function () { download(ent.id + '.csv', toCsv(ent, rows)); }}),
      el('button', {type: 'button', class: 'kit-btn primary', text: 'New ' + ent.singular.toLowerCase(), onclick: function () { openForm(ent); }})]));
    return el('div', {class: 'kit-page'}, [el('div', {class: 'kit-page-head'}, [el('div', null, [el('h1', {text: ent.name}), el('p', {text: ent.description || (load(ent.id).length + ' ' + ent.name.toLowerCase())})])]), tools,
      view === 'board' ? board(ent, rows) : view === 'calendar' ? calendar(ent, rows) : table(ent, rows)]);
  }

  function settings() {
    return el('div', {class: 'kit-page'}, [el('div', {class: 'kit-page-head'}, [el('div', null, [el('h1', {text: 'Settings'}), el('p', {text: 'Your data is stored in this browser.'})])]),
      el('section', {class: 'kit-card'}, [el('h3', {text: 'Data'}), el('p', {class: 'kit-muted', text: ENTITIES.map(function (e) { return load(e.id).length + ' ' + e.name.toLowerCase(); }).join(' · ')}),
        el('div', {class: 'kit-row'}, [
          el('button', {type: 'button', class: 'kit-btn', text: 'Download backup (JSON)', onclick: function () { var all = {}; ENTITIES.forEach(function (e) { all[e.id] = load(e.id); }); download((SPEC.id || 'app') + '-backup.json', JSON.stringify(all, null, 2), 'application/json'); }}),
          el('button', {type: 'button', class: 'kit-btn danger', text: 'Reset to sample data', onclick: function () { confirmBox('Replace all data with the sample data?', function () { ENTITIES.forEach(function (e) { localStorage.removeItem(STORE + e.id); }); toast('Sample data restored'); render(); }); }})])]),
      el('section', {class: 'kit-card'}, [el('h3', {text: 'About'}), el('p', {text: SPEC.tagline || SPEC.title}), el('p', {class: 'kit-muted', text: 'Built with Aadhi App Builder.'})])]);
  }

  /* ------------------------------------------------------------------ accounts
     Sign-up, sign-in, profile and log out. Accounts are kept in this browser; passwords are stored
     only as salted SHA-256 hashes. With accounts.private each person sees only their own records. */
  function users() { try { return JSON.parse(localStorage.getItem(BASE + 'users') || '[]'); } catch (e) { return []; } }
  function saveUsers(list) { localStorage.setItem(BASE + 'users', JSON.stringify(list)); }
  function hex(bytes) { return Array.prototype.map.call(new Uint8Array(bytes), function (b) { return ('0' + b.toString(16)).slice(-2); }).join(''); }
  function hashPassword(salt, password) {
    var text = salt + ':' + password;
    if (window.crypto && crypto.subtle && window.TextEncoder) return crypto.subtle.digest('SHA-256', new TextEncoder().encode(text)).then(hex);
    var h1 = 0x811c9dc5, h2 = 0x1b873593;
    for (var round = 0; round < 2000; round++) for (var i = 0; i < text.length; i++) { h1 = Math.imul(h1 ^ text.charCodeAt(i), 16777619) >>> 0; h2 = Math.imul(h2 ^ h1, 2246822507) >>> 0; }
    return Promise.resolve('f' + h1.toString(16) + h2.toString(16));
  }
  function signIn(user) {
    USER = user; localStorage.setItem(BASE + 'session', user.id);
    STORE = ACCOUNTS.private ? BASE + 'u:' + user.id + ':' : BASE;
  }
  function signOut() { localStorage.removeItem(BASE + 'session'); USER = null; STORE = BASE; closeDrawer(); if (location.hash && location.hash !== '#/') history.replaceState(null, '', '#/'); authScreen('signin'); toast('You have been logged out'); }
  function restoreSession() {
    var id = localStorage.getItem(BASE + 'session'); if (!id) return false;
    var user = users().filter(function (u) { return u.id === id; })[0]; if (!user) return false;
    signIn(user); return true;
  }
  function authField(label, name, type, extra) {
    var id = 'auth-' + name;
    return el('label', {class: 'kit-field wide', for: id}, [el('span', {text: label}), el('input', Object.assign({id: id, name: name, type: type, required: true}, extra || {}))]);
  }
  function authScreen(mode) {
    var initials = SPEC.title.split(/\s+/).map(function (w) { return w[0]; }).join('').slice(0, 2).toUpperCase();
    var registering = mode === 'register';
    var error = el('p', {class: 'kit-error', role: 'alert'});
    var fields = registering ? [authField('Full name', 'name', 'text', {autocomplete: 'name', maxlength: '80'}), authField('Email', 'email', 'email', {autocomplete: 'email'}),
      authField('Password (at least 8 characters)', 'password', 'password', {autocomplete: 'new-password', minlength: '8'}), authField('Confirm password', 'confirm', 'password', {autocomplete: 'new-password', minlength: '8'})]
      : [authField('Email', 'email', 'email', {autocomplete: 'email'}), authField('Password', 'password', 'password', {autocomplete: 'current-password'})];
    var button = el('button', {type: 'submit', class: 'kit-btn primary kit-auth-submit', text: registering ? 'Create account' : 'Sign in'});
    var form = el('form', {class: 'kit-form kit-auth-form', novalidate: true}, fields.concat([error, button]));
    form.addEventListener('submit', function (e) {
      e.preventDefault(); error.textContent = '';
      if (!form.checkValidity()) { var bad = form.querySelector(':invalid'); error.textContent = bad.closest('label').querySelector('span').textContent + ': ' + bad.validationMessage; bad.focus(); return; }
      var email = form.elements.email.value.trim().toLowerCase(), password = form.elements.password.value, list = users();
      var existing = list.filter(function (u) { return u.email === email; })[0];
      button.disabled = true;
      if (registering) {
        if (password !== form.elements.confirm.value) { button.disabled = false; error.textContent = 'The two passwords do not match.'; form.elements.confirm.focus(); return; }
        if (existing) { button.disabled = false; error.textContent = 'An account with this email already exists. Sign in instead.'; return; }
        var salt = uid() + uid();
        hashPassword(salt, password).then(function (hash) {
          var user = {id: uid(), name: form.elements.name.value.trim(), email: email, salt: salt, hash: hash, created: new Date().toISOString()};
          list.push(user); saveUsers(list); signIn(user); shell(); toast('Welcome, ' + user.name.split(' ')[0] + '! Your account is ready.');
        });
      } else {
        if (!existing) { button.disabled = false; error.textContent = 'Incorrect email or password.'; return; }
        hashPassword(existing.salt, password).then(function (hash) {
          if (hash !== existing.hash) { button.disabled = false; error.textContent = 'Incorrect email or password.'; return; }
          signIn(existing); shell(); toast('Welcome back, ' + existing.name.split(' ')[0]);
        });
      }
    });
    var tabs = el('div', {class: 'kit-seg kit-auth-tabs', role: 'group', 'aria-label': 'Account'}, [
      el('button', {type: 'button', 'aria-pressed': registering ? 'false' : 'true', text: 'Sign in', onclick: function () { authScreen('signin'); }}),
      el('button', {type: 'button', 'aria-pressed': registering ? 'true' : 'false', text: 'Create account', onclick: function () { authScreen('register'); }})]);
    document.title = (registering ? 'Create account · ' : 'Sign in · ') + SPEC.title;
    document.body.replaceChildren(el('main', {class: 'kit-auth', id: 'kit-main'}, [el('section', {class: 'kit-card kit-auth-card'}, [
      el('div', {class: 'kit-brand kit-auth-brand'}, [el('span', {class: 'kit-logo', text: initials}), el('span', {text: SPEC.title})]),
      el('h1', {text: registering ? 'Create your account' : 'Sign in to your account'}),
      el('p', {class: 'kit-muted', text: ACCOUNTS.welcome || SPEC.tagline || ''}), tabs, form,
      el('p', {class: 'kit-muted kit-auth-note', text: 'Your account is saved securely on this device.'})])]));
    var first = form.querySelector('input'); if (first) first.focus();
  }
  function profile() {
    var error = el('p', {class: 'kit-error', role: 'alert'});
    var nameForm = el('form', {class: 'kit-form', novalidate: true}, [
      el('label', {class: 'kit-field wide', for: 'profile-name'}, [el('span', {text: 'Full name'}), el('input', {id: 'profile-name', name: 'name', required: true, maxlength: '80', value: USER.name})]),
      el('label', {class: 'kit-field wide', for: 'profile-email'}, [el('span', {text: 'Email'}), el('input', {id: 'profile-email', type: 'email', value: USER.email, disabled: true})]),
      el('div', {class: 'kit-row wide'}, [el('button', {type: 'submit', class: 'kit-btn primary', text: 'Save profile'})])]);
    nameForm.addEventListener('submit', function (e) {
      e.preventDefault(); var name = nameForm.elements.name.value.trim(); if (!name) { toast('Please enter your name'); return; }
      var list = users().map(function (u) { if (u.id === USER.id) u.name = name; return u; }); saveUsers(list); USER.name = name; shell(); toast('Profile saved');
    });
    var pwForm = el('form', {class: 'kit-form', novalidate: true}, [
      authField('Current password', 'current', 'password', {autocomplete: 'current-password'}),
      authField('New password (at least 8 characters)', 'password', 'password', {autocomplete: 'new-password', minlength: '8'}),
      authField('Confirm new password', 'confirm', 'password', {autocomplete: 'new-password', minlength: '8'}), error,
      el('div', {class: 'kit-row wide'}, [el('button', {type: 'submit', class: 'kit-btn', text: 'Change password'})])]);
    pwForm.addEventListener('submit', function (e) {
      e.preventDefault(); error.textContent = '';
      if (!pwForm.checkValidity()) { var bad = pwForm.querySelector(':invalid'); error.textContent = bad.closest('label').querySelector('span').textContent + ': ' + bad.validationMessage; return; }
      if (pwForm.elements.password.value !== pwForm.elements.confirm.value) { error.textContent = 'The two new passwords do not match.'; return; }
      hashPassword(USER.salt, pwForm.elements.current.value).then(function (hash) {
        if (hash !== USER.hash) { error.textContent = 'Your current password is not correct.'; return; }
        var salt = uid() + uid();
        return hashPassword(salt, pwForm.elements.password.value).then(function (next) {
          var list = users().map(function (u) { if (u.id === USER.id) { u.salt = salt; u.hash = next; } return u; });
          saveUsers(list); USER.salt = salt; USER.hash = next; pwForm.reset(); toast('Password changed');
        });
      });
    });
    return el('div', {class: 'kit-page'}, [el('div', {class: 'kit-page-head'}, [el('div', null, [el('h1', {text: 'My profile'}), el('p', {text: 'Signed in as ' + USER.email})]),
      el('button', {type: 'button', class: 'kit-btn danger', text: 'Log out', onclick: signOut})]),
      el('section', {class: 'kit-card'}, [el('h3', {text: 'Your details'}), nameForm]),
      el('section', {class: 'kit-card'}, [el('h3', {text: 'Password'}), pwForm])]);
  }

  /* ------------------------------------------------------------------ shell */
  function renderKeepFocus() { var a = document.activeElement, pos = a && a.selectionStart, label = a && a.getAttribute('aria-label'); render(); if (label) { var n = document.querySelector('[aria-label="' + label.replace(/"/g, '') + '"]'); if (n) { n.focus(); try { n.setSelectionRange(pos, pos); } catch (e) { /* ignore */ } } } }
  function render() {
    var route = (location.hash || '#/').slice(2), main = $('#kit-main');
    state.route = route;
    document.querySelectorAll('.kit-nav a').forEach(function (a) { a.setAttribute('aria-current', a.getAttribute('href') === '#/' + route ? 'page' : 'false'); });
    var ent = entity(route), page = route === 'settings' ? settings() : route === 'profile' && USER ? profile() : ent ? entityPage(ent) : dashboard();
    main.replaceChildren(page);
    document.title = (ent ? ent.name + ' · ' : route === 'settings' ? 'Settings · ' : route === 'profile' ? 'My profile · ' : '') + SPEC.title;
    document.body.classList.remove('nav-open');
  }
  var listening = false;
  function shell() {
    var root = document.documentElement;
    if (SPEC.theme && /^#[0-9a-f]{6}$/i.test(SPEC.theme.accent || '')) root.style.setProperty('--accent', SPEC.theme.accent);
    var saved = localStorage.getItem(BASE + 'theme'); if (saved) root.dataset.theme = saved;
    if (ACCOUNTS && !USER && !restoreSession()) { authScreen(ACCOUNTS.start === 'register' ? 'register' : 'signin'); return; }
    var initials = SPEC.title.split(/\s+/).map(function (w) { return w[0]; }).join('').slice(0, 2).toUpperCase();
    var nav = el('nav', {class: 'kit-nav', 'aria-label': 'Main'}, [el('a', {href: '#/', text: 'Dashboard'})].concat(ENTITIES.map(function (e) { return el('a', {href: '#/' + e.id, text: e.name}); })).concat(USER ? [el('a', {href: '#/profile', text: 'My profile'})] : []).concat([el('a', {href: '#/settings', text: 'Settings'})]));
    var themeBtn = el('button', {type: 'button', class: 'kit-btn small', text: root.dataset.theme === 'dark' ? 'Light mode' : 'Dark mode', onclick: function () {
      root.dataset.theme = root.dataset.theme === 'dark' ? 'light' : 'dark'; localStorage.setItem(BASE + 'theme', root.dataset.theme); themeBtn.textContent = root.dataset.theme === 'dark' ? 'Light mode' : 'Dark mode'; }});
    document.body.replaceChildren(
      el('a', {class: 'kit-skip', href: '#kit-main', text: 'Skip to content'}),
      el('aside', {class: 'kit-side'}, [el('div', {class: 'kit-brand'}, [el('span', {class: 'kit-logo', text: initials}), el('span', {text: SPEC.title})]), nav]),
      el('div', {class: 'kit-body'}, [el('header', {class: 'kit-top'}, [
        el('button', {type: 'button', class: 'kit-icon-btn kit-menu', 'aria-label': 'Open menu', text: '☰', onclick: function () { document.body.classList.toggle('nav-open'); }}),
        el('span', {class: 'kit-top-title', text: SPEC.title}), el('span', {class: 'kit-grow'}), themeBtn].concat(USER ? [
          el('a', {class: 'kit-user', href: '#/profile', title: 'My profile'}, [el('span', {class: 'kit-avatar', style: '--h:' + hue(USER.email), text: USER.name.split(/\s+/).map(function (w) { return w[0]; }).join('').slice(0, 2).toUpperCase()}), el('span', {class: 'kit-user-name', text: USER.name})]),
          el('button', {type: 'button', class: 'kit-btn small', text: 'Log out', onclick: signOut})] : [])),
        el('main', {id: 'kit-main', tabindex: '-1'})]));
    if (!listening) { listening = true; window.addEventListener('hashchange', function () { if (!ACCOUNTS || USER) { closeDrawer(); render(); window.scrollTo(0, 0); } }); }
    render();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', shell); else shell();
})();
