// Stratum component kit: DOM builder, icons, formatting, tables, forms, modals, toasts, charts, result blocks.
export const state = { session: null, meta: null, currency: 'USD' };

export function h(tag, attrs = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === 'class') el.className = v;
    else if (k === 'style' && typeof v === 'object') Object.assign(el.style, v);
    else if (k.startsWith('on') && typeof v === 'function') el.addEventListener(k.slice(2).toLowerCase(), v);
    else if (k === 'html') el.innerHTML = v; // only used with trusted static strings
    else if (v === true) el.setAttribute(k, '');
    else el.setAttribute(k, v);
  }
  append(el, kids);
  return el;
}
function append(el, kids) {
  for (const k of kids.flat(Infinity)) {
    if (k === null || k === undefined || k === false) continue;
    el.appendChild(k instanceof Node ? k : document.createTextNode(String(k)));
  }
}
export const frag = (...k) => { const f = document.createDocumentFragment(); append(f, k); return f; };
export function mount(target, ...kids) { target.replaceChildren(); append(target, kids); }

const P = {
  home: 'M3 11l9-7 9 7v9a1 1 0 0 1-1 1h-5v-6h-6v6H4a1 1 0 0 1-1-1z', inbox: 'M3 13h5l2 3h4l2-3h5M5 5h14l2 8v6H3v-6z',
  terminal: 'M4 5h16v14H4zM8 10l3 2-3 2M13 15h3', bot: 'M5 9h14v10H5zM12 5v4M9 13h.01M15 13h.01M8 19v2M16 19v2', flow: 'M5 6h6v4H5zM13 14h6v4h-6zM8 10v4h5',
  chart: 'M4 20V10M10 20V4M16 20v-7M22 20H2', spark: 'M12 3l2 5 5 2-5 2-2 5-2-5-5-2 5-2z', clock: 'M12 7v5l3 2M12 21a9 9 0 1 1 0-18 9 9 0 0 1 0 18z',
  map: 'M9 4l-6 3v13l6-3 6 3 6-3V4l-6 3zM9 4v13M15 7v13', unit: 'M4 5h16v4H4zM4 11h16v8H4z', lesson: 'M5 4h11l3 3v13H5zM9 10h7M9 14h7',
  check: 'M5 12l4 4 10-10', task: 'M9 6h11M9 12h11M9 18h11M4 6h.01M4 12h.01M4 18h.01', upload: 'M12 16V4M7 9l5-5 5 5M4 20h16',
  star: 'M12 3l2.8 5.7 6.2.9-4.5 4.4 1.1 6.2L12 17.3 6.4 20.2l1.1-6.2L3 9.6l6.2-.9z', folder: 'M3 6h6l2 2h10v11H3z', link: 'M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1',
  grid: 'M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z', target: 'M12 21a9 9 0 1 1 0-18 9 9 0 0 1 0 18zM12 16a4 4 0 1 1 0-8 4 4 0 0 1 0 8z',
  student: 'M12 4l9 4-9 4-9-4zM7 10v5c3 2 7 2 10 0v-5', family: 'M8 11a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM17 12a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5zM3 20c0-3 2-5 5-5s5 2 5 5M14 20c0-2 1.5-4 3-4s3 2 3 4',
  users: 'M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM2 21c0-4 3-6 7-6s7 2 7 6M17 7a3 3 0 0 1 0 6M22 21c0-3-2-5-4-5.5', note: 'M5 4h14v12l-4 4H5zM15 20v-4h4',
  hand: 'M8 13V5a1.5 1.5 0 0 1 3 0v6M11 11V4a1.5 1.5 0 0 1 3 0v7M14 11V6a1.5 1.5 0 0 1 3 0v8c0 4-3 7-7 7s-6-3-7-6l-1-3a1.5 1.5 0 0 1 2.7-1.2L8 13',
  route: 'M6 19a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM18 9a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM6 15V9a4 4 0 0 1 4-4h6M18 9v6a4 4 0 0 1-4 4H8',
  heart: 'M12 20s-7-4.5-7-10a4 4 0 0 1 7-2.6A4 4 0 0 1 19 10c0 5.5-7 10-7 10z', flag: 'M5 21V4h11l-2 4 2 4H5', shield: 'M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z',
  growth: 'M4 20l6-6 4 4 6-8M14 10h6v6', eye: 'M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12zM12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z', badge: 'M12 3l3 3h4v4l3 3-3 3v4h-4l-3 3-3-3H5v-4l-3-3 3-3V6h4z',
  'user-plus': 'M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM2 21c0-4 3-6 7-6 2 0 3.5.5 4.5 1.3M19 14v6M16 17h6', briefcase: 'M4 8h16v11H4zM9 8V5h6v3M4 13h16',
  contract: 'M6 3h9l3 3v15H6zM9 9h6M9 13h6M9 17h3', plane: 'M2 15l20-8-6 14-4-6zM12 15l4-4', tag: 'M3 12V4h8l10 10-8 8zM7.5 8.5h.01',
  wallet: 'M3 7h16v12H3zM3 7l12-3v3M16 13h.01', receipt: 'M6 3h12v18l-3-2-3 2-3-2-3 2zM9 8h6M9 12h6', cash: 'M3 7h18v10H3zM12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z',
  pie: 'M12 3v9h9a9 9 0 1 1-9-9zM15 3.5A9 9 0 0 1 20.5 9H15z', truck: 'M2 6h12v10H2zM14 10h4l3 3v3h-7M6 19a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM17 19a2 2 0 1 0 0-4 2 2 0 0 0 0 4z',
  cart: 'M3 4h2l2.5 11h11L21 8H6.5M9 20h.01M17 20h.01', doc: 'M6 3h9l4 4v14H6zM14 3v5h5', box: 'M3 8l9-5 9 5v8l-9 5-9-5zM3 8l9 5 9-5M12 13v8',
  laptop: 'M5 5h14v10H5zM2 19h20', wrench: 'M14 6a4 4 0 0 0 5 5l-9 9a2 2 0 0 1-3-3z', door: 'M6 3h12v18H6zM14 12h.01', calendar: 'M4 6h16v15H4zM4 10h16M9 3v4M15 3v4',
  layers: 'M12 3l9 5-9 5-9-5zM3 13l9 5 9-5', building: 'M4 21V5h10v16M14 9h6v12M8 9h2M8 13h2M8 17h2', swap: 'M7 4L3 8l4 4M3 8h14M17 12l4 4-4 4M21 16H7',
  megaphone: 'M3 10v4h4l7 4V6L7 10zM17 9a4 4 0 0 1 0 6', mail: 'M3 5h18v14H3zM3 6l9 7 9-7', pen: 'M4 20l4-1 11-11-3-3L5 16zM14 6l3 3',
  key: 'M14 10a5 5 0 1 1-1.5-3.5M12.5 6.5L21 15v3h-3v-2h-2v-2h-2', list: 'M8 6h12M8 12h12M8 18h12M4 6h.01M4 12h.01M4 18h.01', scale: 'M12 4v16M5 20h14M6 8l-3 6h6zM18 8l-3 6h6zM6 8h12',
  archive: 'M3 4h18v4H3zM5 8v12h14V8M10 12h4', server: 'M4 4h16v6H4zM4 14h16v6H4zM8 7h.01M8 17h.01', search: 'M11 18a7 7 0 1 1 0-14 7 7 0 0 1 0 14zM21 21l-5-5',
  bell: 'M6 16V11a6 6 0 0 1 12 0v5l2 2H4zM10 20a2 2 0 0 0 4 0', menu: 'M4 6h16M4 12h16M4 18h16', x: 'M6 6l12 12M18 6L6 18', plus: 'M12 5v14M5 12h14',
  download: 'M12 4v12M7 11l5 5 5-5M4 20h16', logout: 'M15 4h4v16h-4M10 8l-4 4 4 4M6 12h10', sun: 'M12 17a5 5 0 1 0 0-10 5 5 0 0 0 0 10zM12 1v2M12 21v2M4 4l1.5 1.5M18.5 18.5L20 20M1 12h2M21 12h2M4 20l1.5-1.5M18.5 5.5L20 4',
  chevron: 'M9 6l6 6-6 6', edit: 'M4 20h4L19 9l-4-4L4 16zM13 7l4 4', arrow: 'M5 12h14M13 6l6 6-6 6', collapse: 'M15 6l-6 6 6 6',
};
export function icon(name, cls = 'icon') {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('viewBox', '0 0 24 24'); svg.setAttribute('class', cls); svg.setAttribute('aria-hidden', 'true');
  const p = document.createElementNS('http://www.w3.org/2000/svg', 'path');
  p.setAttribute('d', P[name] || P.doc); svg.appendChild(p); return svg;
}
export function brandMark(size = 28) {
  const ns = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(ns, 'svg'); svg.setAttribute('viewBox', '0 0 32 32'); svg.setAttribute('class', 'brand-mark'); svg.setAttribute('width', size); svg.setAttribute('height', size);
  [[7, 8, 18, '#3cc2ad'], [5, 14.4, 22, '#9fb3ff'], [9, 20.8, 14, '#e0a04a']].forEach(([x, y, w, c]) => {
    const r = document.createElementNS(ns, 'rect'); r.setAttribute('x', x); r.setAttribute('y', y); r.setAttribute('width', w); r.setAttribute('height', 3.2); r.setAttribute('rx', 1.6); r.setAttribute('fill', c); svg.appendChild(r);
  });
  return svg;
}

// ---------- formatting
export const money = (c) => (c === null || c === undefined || c === '') ? '—' : `${state.currency} ${(c / 100).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
export const fdate = (s) => { if (!s) return '—'; const d = new Date(String(s).replace(' ', 'T')); return isNaN(d) ? s : d.toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' }); };
export const fdatetime = (s) => { if (!s) return '—'; const d = new Date(String(s).replace(' ', 'T') + (String(s).endsWith('Z') ? '' : '')); return isNaN(d) ? s : d.toLocaleString(undefined, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }); };
export const pct = (v) => (v === null || v === undefined) ? '—' : `${v}%`;
export const title = (s) => String(s || '').replace(/_/g, ' ').replace(/^\w/, (c) => c.toUpperCase());
export const initials = (n) => String(n || '?').split(/\s+/).map((x) => x[0]).slice(0, 2).join('').toUpperCase();

const GREEN = ['present', 'completed', 'paid', 'approved', 'active', 'enrolled', 'sent', 'published', 'delivered', 'released', 'matched', 'in_service', 'done', 'resolved', 'granted', 'filled', 'disbursed', 'closed_ok', 'reviewed', 'in_progress', 'open_slot'];
const AMBER = ['pending', 'pending_approval', 'draft', 'submitted', 'late', 'partially_paid', 'planned', 'onboarding', 'requested', 'monitoring', 'review', 'new', 'medium', 'received', 'shortlisted', 'interview', 'prepared', 'open', 'ordered', 'issued'];
const RED = ['absent', 'rejected', 'denied', 'error', 'overdue', 'urgent', 'high', 'cancelled', 'mismatch', 'terminated', 'withdrawn', 'escalated', 'declined', 'void'];
export function badge(v) {
  if (v === null || v === undefined || v === '') return h('span', { class: 'muted' }, '—');
  const s = String(v);
  const cls = GREEN.includes(s) ? 'green' : RED.includes(s) ? 'red' : AMBER.includes(s) ? 'amber' : '';
  return h('span', { class: 'badge ' + cls }, title(s));
}

// ---------- toast & modal
export function toast(msg, kind = '') {
  const t = h('div', { class: 'toast ' + kind }, msg);
  document.getElementById('toasts').appendChild(t);
  setTimeout(() => t.remove(), kind === 'err' ? 6000 : 3500);
}
export function modal(titleText, body, actions = []) {
  const root = document.getElementById('modals');
  const close = () => { ov.remove(); document.removeEventListener('keydown', esc); };
  const esc = (e) => { if (e.key === 'Escape') close(); };
  const ov = h('div', { class: 'overlay', onclick: (e) => { if (e.target === ov) close(); } },
    h('div', { class: 'modal', role: 'dialog', 'aria-modal': 'true', 'aria-label': titleText },
      h('header', {}, h('h2', {}, titleText), h('button', { class: 'icon-btn', 'aria-label': 'Close', onclick: close }, icon('x'))),
      body, actions.length ? h('footer', {}, actions.map((a) => h('button', { class: 'btn ' + (a.cls || ''), onclick: () => a.onClick(close) }, a.label))) : null));
  document.addEventListener('keydown', esc);
  root.appendChild(ov);
  const f = ov.querySelector('input,select,textarea,button.primary'); if (f) setTimeout(() => f.focus(), 30);
  return close;
}
export function confirmDialog(titleText, message, { danger = false, label = 'Confirm' } = {}) {
  return new Promise((resolve) => {
    modal(titleText, h('div', {}, h('div', { class: 'alert warn' }, message)), [
      { label: 'Cancel', onClick: (c) => { c(); resolve(false); } },
      { label, cls: danger ? 'danger' : 'primary', onClick: (c) => { c(); resolve(true); } }]);
  });
}

// ---------- layout helpers
export const card = (heading, body, extra) => h('section', { class: 'card' }, heading ? h('header', {}, typeof heading === 'string' ? h('h3', {}, heading) : heading, extra || null) : null, body);
export function stat(label, value, opts = {}) {
  const v = h('div', { class: 'value' }, value ?? '—');
  return h('div', { class: 'stat' }, h('div', { class: 'label' }, label), opts.href ? h('a', { href: opts.href }, v) : v, opts.trend ? h('div', { class: 'trend ' + (opts.trendCls || '') }, opts.trend) : null);
}
export const empty = (msg) => h('div', { class: 'empty' }, msg);
export function pageHead(t, sub, actions, crumbs) {
  return h('div', { class: 'page-head' }, h('div', {}, crumbs ? h('div', { class: 'crumbs' }, crumbs) : null, h('h1', {}, t), sub ? h('div', { class: 'sub' }, sub) : null),
    actions ? h('div', { class: 'btn-row' }, actions) : null);
}
export function meter(value, max = 100) {
  const p = Math.max(0, Math.min(100, max ? (value / max) * 100 : 0));
  return h('div', { class: 'meter ' + (p > 95 ? 'bad' : p > 80 ? 'warn' : '') }, h('span', { style: { width: p + '%' } }));
}

// ---------- table
export function table(columns, rows, { onRow, emptyText = 'Nothing here yet.', sort, onSort } = {}) {
  if (!rows || !rows.length) return h('div', { class: 'table-wrap' }, empty(emptyText));
  return h('div', { class: 'table-wrap' }, h('table', {},
    h('thead', {}, h('tr', {}, columns.map((c) => h('th', {
      class: (c.num ? 'num ' : '') + (onSort && c.key ? 'sortable' : ''), scope: 'col',
      onclick: onSort && c.key ? () => onSort(c.key) : null,
    }, c.label, sort && c.key && sort.replace('-', '') === c.key ? (sort.startsWith('-') ? ' ↓' : ' ↑') : '')))),
    h('tbody', {}, rows.map((r) => h('tr', { class: onRow ? 'click' : '', onclick: onRow ? () => onRow(r) : null, tabindex: onRow ? 0 : null, onkeydown: onRow ? (e) => { if (e.key === 'Enter') onRow(r); } : null },
      columns.map((c) => h('td', { class: c.num ? 'num' : '' }, c.render ? c.render(r) : (r[c.key] ?? '—'))))))));
}

// ---------- charts (SVG, no libraries)
export function barChart(data, { height = 180, unit = '', max, series2 } = {}) {
  const ns = 'http://www.w3.org/2000/svg';
  const W = Math.max(320, data.length * 56), H = height, pad = 28, bw = Math.min(36, (W - pad * 2) / Math.max(data.length, 1) * 0.6);
  const vmax = max || Math.max(1, ...data.map((d) => Math.max(d.value || 0, series2 ? (d.value2 || 0) : 0))) * 1.1;
  const svg = document.createElementNS(ns, 'svg'); svg.setAttribute('viewBox', `0 0 ${W} ${H}`); svg.setAttribute('class', 'chart'); svg.setAttribute('role', 'img');
  const mk = (t, a) => { const e = document.createElementNS(ns, t); Object.entries(a).forEach(([k, v]) => e.setAttribute(k, v)); svg.appendChild(e); return e; };
  for (let i = 0; i <= 4; i++) { const y = pad + (H - pad * 2) * i / 4; mk('line', { x1: pad, x2: W - 8, y1: y, y2: y, class: 'grid-line' }); }
  const step = (W - pad * 2) / Math.max(data.length, 1);
  data.forEach((d, i) => {
    const x = pad + step * i + step / 2;
    const bh = ((d.value || 0) / vmax) * (H - pad * 2);
    if (series2) {
      const bh2 = ((d.value2 || 0) / vmax) * (H - pad * 2);
      mk('rect', { x: x - bw / 2, y: H - pad - bh2, width: bw / 2 - 1, height: Math.max(bh2, 0), class: 'bar alt', rx: 2 });
      mk('rect', { x: x, y: H - pad - bh, width: bw / 2 - 1, height: Math.max(bh, 0), class: 'bar', rx: 2 });
    } else {
      const r = mk('rect', { x: x - bw / 2, y: H - pad - bh, width: bw, height: Math.max(bh, 0), class: 'bar', rx: 3 });
      const t = document.createElementNS(ns, 'title'); t.textContent = `${d.label}: ${d.value}${unit}`; r.appendChild(t);
    }
    const lt = mk('text', { x, y: H - 8, 'text-anchor': 'middle' }); lt.textContent = String(d.label).slice(0, 12);
    if (!series2) { const vt = mk('text', { x, y: H - pad - bh - 4, 'text-anchor': 'middle' }); vt.textContent = d.value === null || d.value === undefined ? '' : `${d.value}${unit}`; }
  });
  return svg;
}
export function lineChart(data, { height = 160, unit = '', min = null } = {}) {
  const ns = 'http://www.w3.org/2000/svg';
  const W = Math.max(320, data.length * 40), H = height, pad = 28;
  const vals = data.map((d) => d.value ?? 0);
  const lo = min ?? Math.max(0, Math.min(...vals) - 5), hi = Math.max(...vals, lo + 1) + 2;
  const svg = document.createElementNS(ns, 'svg'); svg.setAttribute('viewBox', `0 0 ${W} ${H}`); svg.setAttribute('class', 'chart');
  const mk = (t, a) => { const e = document.createElementNS(ns, t); Object.entries(a).forEach(([k, v]) => e.setAttribute(k, v)); svg.appendChild(e); return e; };
  const X = (i) => pad + (W - pad * 2) * (data.length > 1 ? i / (data.length - 1) : .5);
  const Y = (v) => H - pad - ((v - lo) / (hi - lo)) * (H - pad * 2);
  for (let i = 0; i <= 3; i++) { const y = pad + (H - pad * 2) * i / 3; mk('line', { x1: pad, x2: W - 8, y1: y, y2: y, class: 'grid-line' }); }
  mk('path', { d: data.map((d, i) => `${i ? 'L' : 'M'}${X(i)},${Y(d.value ?? lo)}`).join(' '), class: 'line' });
  data.forEach((d, i) => {
    const c = mk('circle', { cx: X(i), cy: Y(d.value ?? lo), r: 3, fill: 'var(--sky)' });
    const t = document.createElementNS(ns, 'title'); t.textContent = `${d.label}: ${d.value}${unit}`; c.appendChild(t);
    if (data.length <= 16 || i % 2 === 0) { const lt = mk('text', { x: X(i), y: H - 8, 'text-anchor': 'middle' }); lt.textContent = String(d.label).slice(0, 10); }
  });
  return svg;
}

// ---------- agent/terminal result blocks
export function renderBlocks(blocks = []) {
  return blocks.map((b) => {
    switch (b.type) {
      case 'text': return h('p', {}, b.text);
      case 'warning': return h('div', { class: 'alert warn' }, b.text);
      case 'stats': return h('div', { class: 'stats' }, b.items.map((i) => stat(i.label, String(i.value))));
      case 'table': return table(b.columns.map((c, i) => ({ label: c, key: i, render: (r) => cellValue(r[i]) })), b.rows, { emptyText: 'No matching records.' });
      case 'list': return h('div', {}, b.title ? h('h4', { style: { margin: '6px 0' } }, b.title) : null, h('ul', {}, b.items.map((i) => h('li', {}, i))));
      case 'draft': return h('div', {}, h('div', { class: 'row', style: { justifyContent: 'space-between', margin: '4px 0' } }, h('b', {}, b.title),
        h('button', { class: 'btn sm', onclick: () => navigator.clipboard?.writeText(b.body).then(() => toast('Copied to clipboard')) }, 'Copy')), h('pre', { class: 'draft-box' }, b.body));
      case 'chart': return h('div', {}, h('div', { class: 'small muted' }, b.title), barChart(b.data, { unit: b.unit || '' }));
      case 'link': return h('p', {}, h('a', { href: b.href }, b.label, ' →'));
      default: return null;
    }
  });
}
function cellValue(v) {
  if (v === null || v === undefined) return '—';
  if (typeof v === 'string' && v.startsWith('#/')) return h('a', { href: v }, 'Open');
  if (['completed', 'active', 'pending', 'rejected', 'approved', 'draft', 'present', 'absent', 'late', 'new', 'open', 'closed', 'skipped', 'in_progress', 'enrolled', 'submitted'].includes(v)) return badge(v);
  return String(v);
}

// ---------- forms (driven by field metadata from /api/meta/resources or workflow step specs)
export async function buildForm(fields, values = {}, { mode = 'create', lookups } = {}) {
  const inputs = {};
  const grid = h('div', { class: 'form-grid' });
  for (const f of fields) {
    if (mode === 'create' && f.create === false) continue;
    if (mode === 'edit' && f.editable === false) continue;
    let v = values[f.name];
    let input;
    const id = 'f_' + f.name + '_' + Math.random().toString(36).slice(2, 7);
    if (f.type === 'bool') {
      input = h('input', { type: 'checkbox', id, checked: !!v });
      const lab = h('label', { class: 'check wide', for: id }, input, f.label + (f.required ? ' *' : ''));
      inputs[f.name] = { el: input, f, wrap: lab };
      grid.appendChild(lab);
      continue;
    }
    if (f.type === 'enum') {
      input = h('select', { id }, h('option', { value: '' }, '—'), (f.options || []).map((o) => h('option', { value: o, selected: v === o }, title(o))));
    } else if (f.type === 'fk' && lookups) {
      const opts = await lookups(f.ref, f);
      if (opts) input = h('select', { id }, h('option', { value: '' }, '—'), opts.map((o) => h('option', { value: o.id, selected: String(v) === String(o.id) }, o.label)));
    }
    if (!input) {
      const type = { int: 'number', real: 'number', money: 'number', date: 'date', datetime: 'datetime-local', email: 'email', url: 'url', fk: 'number' }[f.type] || 'text';
      if (f.type === 'textarea' || f.type === 'json') input = h('textarea', { id }, v === undefined || v === null ? '' : (typeof v === 'object' ? JSON.stringify(v) : v));
      else {
        if (f.type === 'money' && v !== undefined && v !== null && v !== '') v = (v / 100).toFixed(2);
        if (f.type === 'datetime' && v) v = String(v).replace(' ', 'T').slice(0, 16);
        input = h('input', { id, type, value: v ?? '', step: f.type === 'money' ? '0.01' : f.type === 'real' ? 'any' : null });
      }
    }
    const err = h('span', { class: 'err' });
    const wrap = h('label', { class: 'field' + (f.type === 'textarea' || f.type === 'json' ? ' wide' : ''), for: id },
      f.label + (f.required ? ' *' : '') + (f.type === 'money' ? ` (${state.currency})` : ''), input, f.help ? h('span', { class: 'help' }, f.help) : null, err);
    inputs[f.name] = { el: input, f, err, wrap };
    grid.appendChild(wrap);
  }
  const read = () => {
    const out = {};
    for (const [name, { el, f }] of Object.entries(inputs)) {
      if (f.type === 'bool') { out[name] = el.checked; continue; }
      let v = el.value;
      if (v === '') { out[name] = null; continue; }
      if (f.type === 'money') v = Math.round(parseFloat(v) * 100);
      else if (['int', 'fk'].includes(f.type)) v = parseInt(v, 10);
      else if (f.type === 'real') v = parseFloat(v);
      else if (f.type === 'datetime') v = v.replace('T', ' ');
      out[name] = v;
    }
    return out;
  };
  const showErrors = (fieldsErr = {}) => {
    for (const [n, x] of Object.entries(inputs)) if (x.err) x.err.textContent = fieldsErr[n] || '';
  };
  return { el: grid, read, showErrors, inputs };
}
