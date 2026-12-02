// Generic, metadata-driven record views: list (search, filter, sort, paginate, export), detail (related, history, actions), create/edit.
import { ApiError, get, patch, post } from '../api.js';
import { badge, buildForm, card, confirmDialog, empty, fdate, fdatetime, h, icon, modal, money, mount, pageHead, state, table, title, toast } from '../ui.js';

const lookupCache = {};
export async function lookups(ref) {
  if (!ref || !state.meta[ref]) return null;
  if (!lookupCache[ref]) lookupCache[ref] = get(`/api/r/${ref}?per_page=500`).then((r) => r.rows.map((x) => ({ id: x.id, label: x._label || ('#' + x.id) }))).catch(() => null);
  return lookupCache[ref];
}
export const clearLookups = () => Object.keys(lookupCache).forEach((k) => delete lookupCache[k]);

function meta(res) {
  const m = state.meta[res];
  if (!m) throw new ApiError(403, { error: { message: 'You do not have access to this module.' } });
  return m;
}

export function cell(f, r) {
  const v = r[f.name];
  if (f.type === 'fk') {
    const lbl = r[f.name + '__label'];
    if (v === null || v === undefined) return '—';
    return state.meta[f.ref] ? h('a', { href: `#/r/${f.ref}/${v}`, onclick: (e) => e.stopPropagation() }, lbl || '#' + v) : (lbl || '#' + v);
  }
  if (f.type === 'money') return money(v);
  if (f.type === 'date') return fdate(v);
  if (f.type === 'datetime') return fdatetime(v);
  if (f.type === 'bool') return v ? '✓' : '—';
  if (f.type === 'enum' || f.name === 'status') return badge(v);
  if (f.type === 'json') return v === null || v === undefined ? '—' : h('code', {}, typeof v === 'string' ? v.slice(0, 80) : JSON.stringify(v).slice(0, 80));
  if (v === null || v === undefined || v === '') return '—';
  const s = String(v);
  return s.length > 90 ? s.slice(0, 88) + '…' : s;
}

// ------------------------------------------------------------------ list
export async function resourceList(c, res) {
  const m = meta(res);
  const q = state.query;
  const params = new URLSearchParams();
  for (const [k, v] of q.entries()) params.set(k, v);
  let page = 1;
  const listCols = m.fields.filter((f) => f.list).slice(0, 8);
  const filterFields = m.fields.filter((f) => f.filter);
  const body = h('div', {});
  const search = h('input', { type: 'search', placeholder: m.searchable ? `Search ${m.label.toLowerCase()}…` : 'Search', value: q.get('q') || '', 'aria-label': 'Search' });
  const filters = h('div', { class: 'row' });
  for (const f of filterFields) {
    let opts = null;
    if (f.type === 'enum') opts = f.options.map((o) => ({ id: o, label: title(o) }));
    else if (f.type === 'bool') opts = [{ id: '1', label: 'Yes' }, { id: '0', label: 'No' }];
    else if (f.type === 'fk') opts = await lookups(f.ref);
    if (!opts) continue;
    const sel = h('select', { 'aria-label': f.label, onchange: (e) => { e.target.value ? params.set('f.' + f.name, e.target.value) : params.delete('f.' + f.name); page = 1; load(); } },
      h('option', { value: '' }, `${f.label}: all`), opts.map((o) => h('option', { value: o.id, selected: String(q.get('f.' + f.name)) === String(o.id) }, o.label)));
    filters.appendChild(sel);
  }
  const vf = [...q.keys()].filter((k) => k.startsWith('v.'));
  let timer;
  search.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(() => { search.value ? params.set('q', search.value) : params.delete('q'); page = 1; load(); }, 250); });
  const exportLink = h('a', { class: 'btn', href: '#', onclick: (e) => { e.preventDefault(); window.location.href = `/api/r/${res}/export.csv?${params.toString()}`; } }, icon('download'), 'Export CSV');
  const newBtn = m.can_create ? h('a', { class: 'btn primary', href: res === 'purchase_requests' ? '#/procurement/new' : `#/r/${res}/new` }, icon('plus'), `New ${m.singular.toLowerCase()}`)
    : res === 'purchase_requests' && state.session.user.permissions.includes('procurement.request') ? h('a', { class: 'btn primary', href: '#/procurement/new' }, icon('plus'), 'New purchase request') : null;

  async function load() {
    params.set('page', page);
    params.set('per_page', 25);
    mount(body, empty('Loading…'));
    const r = await get(`/api/r/${res}?${params.toString()}`);
    const pages = Math.max(1, Math.ceil(r.total / r.per_page));
    mount(body,
      table(listCols.map((f) => ({ label: f.label, key: f.name, num: ['money', 'int', 'real'].includes(f.type), render: (row) => cell(f, row) })), r.rows,
        { onRow: (row) => { location.hash = `#/r/${res}/${row.id}`; }, emptyText: q.get('q') ? 'No matching records.' : `No ${m.label.toLowerCase()} you can access yet.`,
          sort: params.get('sort'), onSort: (k) => { const s = params.get('sort'); params.set('sort', s === k ? '-' + k : k); load(); } }),
      h('div', { class: 'row', style: { justifyContent: 'space-between', marginTop: '10px' } },
        h('span', { class: 'muted small' }, `${r.total} record${r.total === 1 ? '' : 's'}`),
        h('div', { class: 'btn-row' }, h('button', { class: 'btn sm', disabled: page <= 1, onclick: () => { page--; load(); } }, '← Prev'),
          h('span', { class: 'small muted' }, `Page ${page} of ${pages}`), h('button', { class: 'btn sm', disabled: page >= pages, onclick: () => { page++; load(); } }, 'Next →'))));
  }
  mount(c, pageHead(m.label, m.desc || null, [exportLink, newBtn], h('span', {}, m.group)),
    vf.length ? h('div', { class: 'alert info', style: { marginBottom: '10px' } }, 'Filtered view. ', h('a', { href: `#/r/${res}` }, 'Clear filter')) : null,
    h('div', { class: 'toolbar' }, search, filters), body);
  await load();
}

// ------------------------------------------------------------------ create
export async function resourceNew(c, res) {
  const m = meta(res);
  if (!m.can_create) throw new ApiError(403, { error: { message: `You cannot create ${m.label.toLowerCase()}.` } });
  const preset = Object.fromEntries([...state.query.entries()]);
  const form = await buildForm(m.fields, preset, { mode: 'create', lookups });
  const err = h('div', { class: 'alert err', hidden: true });
  const save = h('button', { class: 'btn primary', type: 'submit' }, 'Save');
  mount(c, pageHead(`New ${m.singular.toLowerCase()}`, m.desc || null, null, h('a', { href: `#/r/${res}` }, m.label)),
    card(null, h('form', { onsubmit: async (e) => {
      e.preventDefault(); err.hidden = true; save.disabled = true;
      try {
        const data = form.read(); Object.keys(data).forEach((k) => data[k] === null && delete data[k]);
        const r = await post(`/api/r/${res}`, data);
        clearLookups(); toast(`${m.singular} saved`, 'ok'); location.hash = `#/r/${res}/${r.id}`;
      } catch (ex) { err.textContent = ex.message; err.hidden = false; form.showErrors(ex.fields); } finally { save.disabled = false; }
    } }, err, form.el, h('div', { class: 'btn-row', style: { marginTop: '16px' } }, save, h('a', { class: 'btn ghost', href: `#/r/${res}` }, 'Cancel')))));
}

// ------------------------------------------------------------------ detail
export async function resourceDetail(c, res, id) {
  const m = meta(res);
  const d = await get(`/api/r/${res}/${id}`);
  const r = d.record;
  const label = r._label || `${m.singular} #${r.id}`;
  const actions = [];
  if (d.can_edit && m.fields.some((f) => f.editable !== false)) actions.push(h('button', { class: 'btn', onclick: () => editModal(res, m, r) }, icon('edit'), 'Edit'));
  actions.push(...specialActions(res, r, m));
  const kv = h('dl', { class: 'kv' }, m.fields.map((f) => [h('dt', {}, f.label), h('dd', {}, cell(f, r))]));
  const tabs = h('div', { class: 'tabs', role: 'tablist' });
  const panel = h('div', {});
  const tabDefs = [{ key: 'details', label: 'Details', render: () => card(null, kv) }];
  for (const rel of d.related) tabDefs.push({ key: rel.resource, label: rel.label, render: () => relatedPanel(rel) });
  if (d.versions.length) tabDefs.push({ key: 'history', label: `History (${d.versions.length})`, render: () => card('Version history', table([{ label: 'Version', key: 'version' }, { label: 'Changed by', key: 'changed_by' }, { label: 'When', render: (v) => fdatetime(v.changed_at) }], d.versions)) });
  const show = async (t) => {
    tabs.querySelectorAll('button').forEach((b) => b.classList.toggle('on', b.dataset.k === t.key));
    mount(panel, empty('Loading…'));
    mount(panel, await t.render());
  };
  tabDefs.forEach((t) => tabs.appendChild(h('button', { 'data-k': t.key, role: 'tab', onclick: () => show(t) }, t.label)));
  mount(c, pageHead(label, null, actions, h('span', {}, h('a', { href: `#/r/${res}` }, m.label), ' / #', r.id)),
    m.desc && res === 'safeguarding_cases' ? h('div', { class: 'alert warn', style: { marginBottom: '12px' } }, m.desc) : null,
    tabs, panel);
  show(tabDefs[0]);
  if (res === 'messages' && r.recipient_user_id === state.session.user.id && !r.read_at) post(`/api/messages/${r.id}/read`).catch(() => {});
}

async function relatedPanel(rel) {
  const m = state.meta[rel.resource];
  const qs = new URLSearchParams(rel.filter); qs.set('per_page', 50);
  const r = await get(`/api/r/${rel.resource}?${qs}`);
  const cols = m.fields.filter((f) => f.list).slice(0, 7);
  const fkey = Object.keys(rel.filter)[0];
  const newLink = m.can_create && fkey.startsWith('f.') ? h('a', { class: 'btn sm', href: `#/r/${rel.resource}/new?${fkey.slice(2)}=${rel.filter[fkey]}` }, icon('plus'), 'Add') : null;
  return card(`${rel.label} (${r.total})`, table(cols.map((f) => ({ label: f.label, num: ['money', 'int', 'real'].includes(f.type), render: (row) => cell(f, row) })), r.rows,
    { onRow: (row) => { location.hash = `#/r/${rel.resource}/${row.id}`; } }), h('div', { class: 'btn-row' }, newLink, h('a', { class: 'hint', href: `#/r/${rel.resource}?${new URLSearchParams(rel.filter)}` }, 'Open list →')));
}

async function editModal(res, m, r) {
  const form = await buildForm(m.fields, r, { mode: 'edit', lookups });
  const err = h('div', { class: 'alert err', hidden: true });
  modal(`Edit ${m.singular.toLowerCase()}`, h('div', {}, err, form.el), [
    { label: 'Cancel', onClick: (close) => close() },
    { label: 'Save changes', cls: 'primary', onClick: async (close) => {
      const data = form.read();
      const changed = {};
      for (const [k, v] of Object.entries(data)) { const old = r[k]; if (!(old === v || (old === null && v === null) || (typeof old === 'boolean' && old === !!v))) changed[k] = v; }
      try { await saveWithConfirm(res, r.id, changed); close(); clearLookups(); toast('Saved', 'ok'); dispatchEvent(new HashChangeEvent('hashchange')); }
      catch (ex) { err.textContent = ex.message; err.hidden = false; form.showErrors(ex.fields); }
    } }]);
}

async function saveWithConfirm(res, id, data) {
  try { return await patch(`/api/r/${res}/${id}`, data); }
  catch (ex) {
    if (ex.status === 428) {
      const ok = await confirmDialog('High-impact change', ex.message + ' This will be recorded in the audit log under your name.', { danger: true, label: 'I am authorised — confirm' });
      if (!ok) throw new ApiError(400, { error: { message: 'Cancelled — nothing was changed.' } });
      return patch(`/api/r/${res}/${id}`, { ...data, _confirm: true });
    }
    throw ex;
  }
}

function specialActions(res, r, m) {
  const perms = state.session.user.permissions;
  const me = state.session.user.id;
  const out = [];
  const reload = () => dispatchEvent(new HashChangeEvent('hashchange'));
  if (r.workflow_instance_id) out.push(h('a', { class: 'btn', href: `#/workflows/${r.workflow_instance_id}` }, icon('flow'), 'Workflow'));
  if (res === 'communications') {
    if (['draft', 'rejected'].includes(r.status) && r.author_user_id === me) out.push(h('button', { class: 'btn primary', onclick: async () => { await post(`/api/communications/${r.id}/submit`); toast('Submitted for approval', 'ok'); reload(); } }, 'Submit for approval'));
    if (r.status === 'pending_approval' && perms.includes('comms.approve')) {
      out.push(h('button', { class: 'btn primary', onclick: async () => { if (await confirmDialog('Approve and send', `Send "${r.title}" to ${r.audience}?`)) { try { await post(`/api/communications/${r.id}/approve_send`); toast('Sent', 'ok'); reload(); } catch (e) { toast(e.message, 'err'); } } } }, 'Approve & send'));
      out.push(h('button', { class: 'btn danger', onclick: async () => { try { await post(`/api/communications/${r.id}/reject`); reload(); } catch (e) { toast(e.message, 'err'); } } }, 'Reject'));
    }
  }
  if (res === 'invoices' && perms.includes('finance.billing') && ['issued', 'partially_paid'].includes(r.status)) out.push(h('button', { class: 'btn primary', onclick: () => paymentModal(r, reload) }, icon('cash'), 'Record payment'));
  if (res === 'users' && perms.includes('it.users.manage')) {
    out.push(h('button', { class: 'btn', onclick: () => tokenModal(r, r.status === 'pending' ? 'activation' : 'reset') }, icon('key'), r.status === 'pending' ? 'Issue activation code' : 'Issue reset code'));
    out.push(h('button', { class: 'btn', onclick: () => rolesModal(r, reload) }, icon('badge'), 'Roles'));
  }
  if (res === 'meeting_slots' && r.status === 'open' && state.session.user.roles.includes('parent')) out.push(h('button', { class: 'btn primary', onclick: () => bookModal(r, reload) }, 'Book this slot'));
  if (res === 'messages') out.push(h('a', { class: 'btn', href: `#/r/messages/new?recipient_user_id=${r.sender_user_id === me ? r.recipient_user_id : r.sender_user_id}&subject=${encodeURIComponent('Re: ' + r.subject)}` }, 'Reply'));
  if (res === 'students') {
    if (perms.includes('intervention.raise')) out.push(h('button', { class: 'btn', onclick: () => concernModal(r) }, icon('route'), 'Raise academic concern'));
    if (perms.includes('safeguarding.report')) out.push(h('a', { class: 'btn', href: `#/safeguarding/report?student_id=${r.id}` }, icon('shield'), 'Report a concern'));
    out.push(h('a', { class: 'btn', href: `#/timetable?student_id=${r.id}` }, icon('clock'), 'Timetable'));
  }
  if (res === 'units') {
    out.push(h('a', { class: 'btn primary', href: `#/curriculum/unit/${r.id}` }, icon('unit'), 'Open unit planner'));
  }
  if (res === 'teaching_assignments' && perms.includes('academics.grade')) out.push(h('a', { class: 'btn', href: `#/gradebook/${r.id}` }, 'Gradebook'));
  if (res === 'consent_forms' && state.session.user.roles.includes('parent')) out.push(h('a', { class: 'btn primary', href: `#/r/consent_responses/new?form_id=${r.id}` }, 'Respond'));
  return out;
}

function paymentModal(inv, reload) {
  const amt = h('input', { type: 'number', step: '0.01', value: ((inv.amount_cents - inv.paid_cents) / 100).toFixed(2) });
  const ref = h('input', {}); const method = h('select', {}, ['bank_transfer', 'aba_pay', 'gcash', 'card', 'cash'].map((x) => h('option', { value: x }, title(x))));
  const err = h('div', { class: 'alert err', hidden: true });
  modal(`Record payment · ${inv.invoice_number}`, h('div', { class: 'stack' }, h('div', { class: 'alert info' }, 'This records a payment received. No payment gateway is connected; no money is moved by Stratum.'), err,
    h('div', { class: 'form-grid' }, h('label', { class: 'field' }, `Amount (${state.currency})`, amt), h('label', { class: 'field' }, 'Method', method), h('label', { class: 'field wide' }, 'Reference', ref))), [
    { label: 'Cancel', onClick: (c) => c() },
    { label: 'Record payment', cls: 'primary', onClick: async (c) => {
      try { await post('/api/finance/payments', { invoice_id: inv.id, amount_cents: Math.round(parseFloat(amt.value) * 100), reference: ref.value, method: method.value }); c(); toast('Payment recorded', 'ok'); reload(); }
      catch (e) { err.textContent = e.message; err.hidden = false; }
    } }]);
}

async function tokenModal(u, purpose) {
  if (!await confirmDialog(`Issue ${purpose} code`, `A one-time ${purpose} code will be generated for ${u.display_name}. Any previous unused code is revoked. Deliver it through a verified channel.`)) return;
  try {
    const r = await post(`/api/users/${u.id}/token`, { purpose });
    modal('One-time code (shown once)', h('div', { class: 'stack' }, h('pre', { class: 'draft-box mono' }, r.token), h('p', { class: 'small muted' }, r.note),
      h('p', { class: 'small' }, `The account holder enters it at ${location.origin}/#/activate (valid ${r.expires_in_days} days).`)), [{ label: 'Done', cls: 'primary', onClick: (c) => c() }]);
  } catch (e) { toast(e.message, 'err'); }
}

async function rolesModal(u, reload) {
  const d = await get(`/api/users/${u.id}/roles`);
  const boxes = d.all_roles.map((r) => ({ r, el: h('input', { type: 'checkbox', checked: d.roles.includes(r.key), disabled: !d.can_change }) }));
  const err = h('div', { class: 'alert err', hidden: true });
  modal(`Roles · ${u.display_name}`, h('div', { class: 'stack' }, d.can_change ? h('div', { class: 'alert warn' }, 'Privilege changes are high-impact: they require confirmation, sign the user out, and are audited.') :
    h('div', { class: 'alert info' }, 'Read-only: only a Super Administrator can change privileges.'), err,
  h('div', { class: 'form-grid' }, boxes.map(({ r, el }) => h('label', { class: 'check' }, el, r.name, r.privileged ? h('span', { class: 'badge red' }, 'privileged') : null)))),
  d.can_change ? [{ label: 'Cancel', onClick: (c) => c() }, { label: 'Save roles', cls: 'primary', onClick: async (c) => {
    if (!await confirmDialog('Confirm privilege change', `Change roles for ${u.display_name}?`, { danger: true })) return;
    try { await post(`/api/users/${u.id}/roles`, { roles: boxes.filter((b) => b.el.checked).map((b) => b.r.key), confirm: true }); c(); toast('Roles updated', 'ok'); reload(); }
    catch (e) { err.textContent = e.message; err.hidden = false; }
  } }] : [{ label: 'Close', onClick: (c) => c() }]);
}

async function bookModal(slot, reload) {
  const kids = await get('/api/r/students?per_page=20');
  const sel = h('select', {}, kids.rows.map((k) => h('option', { value: k.id }, k._label)));
  modal('Book meeting', h('label', { class: 'field' }, 'Which child is this about?', sel), [{ label: 'Cancel', onClick: (c) => c() }, { label: 'Book', cls: 'primary', onClick: async (c) => {
    try { await post(`/api/meetings/${slot.id}/book`, { student_id: parseInt(sel.value, 10) }); c(); toast('Meeting booked', 'ok'); reload(); } catch (e) { toast(e.message, 'err'); }
  } }]);
}

async function concernModal(st) {
  const subjects = await lookups('subjects');
  const sub = h('select', {}, h('option', { value: '' }, 'General'), (subjects || []).map((s) => h('option', { value: s.id }, s.label)));
  const txt = h('textarea', { placeholder: 'What have you observed? Include evidence (scores, work samples, attendance).' });
  const err = h('div', { class: 'alert err', hidden: true });
  modal(`Raise academic concern · ${st._label}`, h('div', { class: 'stack' }, h('p', { class: 'muted' }, 'Starts Workflow D: the Academic agent attaches trend evidence; the Academic Coordinator recommends an intervention; Student Affairs assigns an owner and review date.'),
    err, h('label', { class: 'field' }, 'Subject', sub), h('label', { class: 'field' }, 'Concern', txt)), [{ label: 'Cancel', onClick: (c) => c() }, { label: 'Start intervention workflow', cls: 'primary', onClick: async (c) => {
    try { const r = await post('/api/workflows/start', { workflow: 'intervention', payload: { student_id: st.id, subject_id: sub.value ? parseInt(sub.value, 10) : null, concern: txt.value } }); c(); location.hash = `#/workflows/${r.instance.id}`; }
    catch (e) { err.textContent = e.message; err.hidden = false; }
  } }]);
}
