// Workflows: list, instance timeline with step forms & approvals, my tasks, and workflow-starting forms.
import { get, post } from '../api.js';
import { badge, buildForm, card, confirmDialog, empty, fdate, fdatetime, h, icon, money, mount, pageHead, state, table, title, toast } from '../ui.js';
import { lookups } from './resource.js';

const can = (p) => state.session.user.permissions.includes(p);
const LETTER_COLORS = { A: 'blue', B: 'violet', C: 'amber', D: 'green', E: 'red' };

export async function workflowList(c) {
  const q = state.query;
  const d = await get('/api/workflows?' + new URLSearchParams([...q.entries()]));
  const statusSel = h('select', { onchange: (e) => { const p = new URLSearchParams(q); e.target.value ? p.set('status', e.target.value) : p.delete('status'); location.hash = '#/workflows?' + p; } },
    ['', 'active', 'completed', 'rejected', 'cancelled'].map((s) => h('option', { value: s, selected: (q.get('status') || '') === s }, s ? title(s) : 'All statuses')));
  const keySel = h('select', { onchange: (e) => { const p = new URLSearchParams(q); e.target.value ? p.set('key', e.target.value) : p.delete('key'); location.hash = '#/workflows?' + p; } },
    h('option', { value: '' }, 'All workflows'), d.definitions.map((w) => h('option', { value: w.key, selected: q.get('key') === w.key }, `${w.letter} · ${w.name}`)));
  mount(c, pageHead('Workflows', 'Cross-department processes with owners, timestamps, approvals and audit trails. You see workflows you initiated or can act on.', [statusSel, keySel]),
    h('div', { class: 'grid g3', style: { marginBottom: '16px' } }, d.definitions.map((w) => card(h('div', { class: 'row' }, h('span', { class: 'badge ' + (LETTER_COLORS[w.letter] || '') }, w.letter), h('h3', {}, w.name)),
      h('div', { class: 'stack' }, h('p', { class: 'small muted' }, w.description), h('div', { class: 'small' }, w.steps.map((s, i) => h('span', {}, i ? ' → ' : '', s.automatic ? h('i', {}, s.name) : s.name)))),
      startLink(w.key)))),
    card('Instances', table([{ label: '#', key: 'id' }, { label: 'Workflow', render: (r) => badge(r.workflow_key) }, { label: 'Title', key: 'title' }, { label: 'Status', render: (r) => badge(r.status) },
      { label: 'Current step', render: (r) => r.active_step || '—' }, { label: 'Started by', render: (r) => r.initiated_by_name || 'system' }, { label: 'Updated', render: (r) => fdatetime(r.updated_at) }],
    d.instances, { onRow: (r) => { location.hash = `#/workflows/${r.id}`; } })));
}

function startLink(key) {
  const map = { recruitment: ['staffing.request', '#/hr/staffing-request', 'Request staff'], procurement: ['procurement.request', '#/procurement/new', 'New purchase request'],
    payroll: ['finance.payroll.prepare', '#/finance/payroll', 'Run payroll'], admission: ['admissions.process', '#/r/admission_applications/new', 'New application'],
    intervention: ['intervention.raise', '#/r/students', 'From a student record'] };
  const m = map[key];
  return m && can(m[0]) ? h('a', { class: 'hint', href: m[1] }, m[2] + ' →') : null;
}

export async function workflowDetail(c, id) {
  const d = await get(`/api/workflows/${id}`);
  const i = d.instance;
  const steps = h('ol', { class: 'timeline' });
  for (const s of d.steps) {
    const who = s.is_automatic ? h('span', { class: 'badge violet' }, icon('bot'), ` ${s.agent_key} agent (automatic)`) : h('span', { class: 'small muted' }, `${title(s.owner_role || '')}${s.agent_key ? ' · supported by ' + s.agent_key + ' agent' : ''}`);
    const bodyEl = h('div', { class: 'step-card' },
      h('div', { class: 'row', style: { justifyContent: 'space-between' } }, h('div', {}, h('b', {}, s.name), ' ', s.is_approval ? h('span', { class: 'badge red' }, 'Approval') : null), badge(s.status)),
      h('div', { class: 'row small', style: { marginTop: '4px' } }, who, s.required_permission ? h('code', {}, s.required_permission) : null,
        s.completed_at ? h('span', { class: 'muted' }, `${s.status} by ${s.completed_by_name || s.completed_by_agent || '—'} · ${fdatetime(s.completed_at)}`) : s.due_at && s.status === 'active' ? h('span', { class: 'muted' }, 'due ' + fdate(s.due_at)) : null),
      s.describe ? h('p', { class: 'small muted', style: { marginTop: '6px' } }, s.describe) : null,
      s.approvals.map((a) => h('div', { class: 'small' }, `${title(a.decision)} by ${a.approver}${a.comment ? ' — “' + a.comment + '”' : ''}`)),
      s.result && Object.keys(s.result).length ? h('details', { class: 'small' }, h('summary', {}, 'Result'), h('pre', { class: 'mono' }, JSON.stringify(s.result, null, 2))) : null,
      s.status === 'active' && !s.is_automatic ? (s.can_complete ? await stepForm(s, id, c) : h('div', { class: 'alert info', style: { marginTop: '8px' } }, s.blocked_reason)) : null);
    steps.appendChild(h('li', { class: s.status }, h('span', { class: 'node' }, s.status === 'completed' ? '✓' : s.status === 'rejected' ? '✕' : s.seq), bodyEl));
  }
  const canCancel = i.status === 'active' && (i.initiated_by === state.session.user.id || state.session.user.roles.some((r) => ['director', 'principal'].includes(r)));
  mount(c, pageHead(i.title, `${i.workflow.letter ? 'Workflow ' + i.workflow.letter + ' · ' : ''}${i.workflow.name} · started by ${i.initiated_by_name || 'system'} via ${i.initiated_via} · ${fdatetime(i.created_at)}`,
    [badge(i.status), canCancel ? h('button', { class: 'btn danger sm', onclick: async () => { if (await confirmDialog('Cancel workflow', 'Remaining steps will be skipped.', { danger: true })) { await post(`/api/workflows/${id}/cancel`, { reason: 'Cancelled by user' }); workflowDetail(c, id); } } }, 'Cancel') : null],
    h('a', { href: '#/workflows' }, 'Workflows')),
  h('div', { class: 'grid', style: { gridTemplateColumns: 'minmax(0,2fr) minmax(0,1fr)' } },
    card('Steps', steps),
    h('div', { class: 'stack' },
      card('Expected results', h('ul', {}, i.workflow.expected.map((x) => h('li', {}, x)))),
      Object.keys(i.context || {}).length ? card('Context', h('pre', { class: 'mono small', style: { whiteSpace: 'pre-wrap' } }, JSON.stringify(i.context, null, 2))) : null,
      card('Agent handovers', d.agent_messages.length ? h('ul', { class: 'list' }, d.agent_messages.map((m) => h('li', {}, h('span', {}, h('b', {}, m.from_agent), ' → ', h('b', {}, m.to_agent), h('div', { class: 'small muted' }, title(m.message_type))), h('span', { class: 'small muted' }, fdatetime(m.created_at))))) : empty('No inter-agent messages.')),
      card('Event log', h('ul', { class: 'list small' }, d.events.map((e) => h('li', {}, h('code', {}, e.event_type), h('span', { class: 'muted' }, `${e.actor || (e.actor_agent ? 'agent:' + e.actor_agent : '')} · ${fdatetime(e.created_at)}`))))))));
}

async function stepForm(s, iid, c) {
  const form = await buildForm(s.form.map((f) => ({ ...f, create: true, type: f.type === 'int' && /supplier|employee|application/.test(f.name) ? 'fk' : f.type,
    ref: f.name.includes('supplier') ? 'suppliers' : f.name.includes('employee') ? 'employees' : f.name.includes('application') ? 'recruitment_applications' : null })), {}, { mode: 'create', lookups });
  const comment = h('textarea', { placeholder: 'Comment (recorded with the decision)' });
  const err = h('div', { class: 'alert err', hidden: true });
  const submit = async (decision) => {
    err.hidden = true;
    const data = form.read();
    if (s.is_approval) {
      if (decision === 'reject' && !comment.value.trim()) { err.textContent = 'Give a reason when rejecting.'; err.hidden = false; return; }
      const ok = await confirmDialog(decision === 'approve' ? `Approve: ${s.name}` : `Reject: ${s.name}`,
        `This is a high-impact decision recorded under your name in the audit log${decision === 'approve' ? '' : ' and will stop the workflow'}.`, { danger: decision === 'reject', label: decision === 'approve' ? 'I am authorised — approve' : 'Reject' });
      if (!ok) return;
      Object.assign(data, { decision, confirm: true, comment: comment.value });
    }
    try { await post(`/api/workflows/steps/${s.id}/complete`, data); toast('Step recorded', 'ok'); workflowDetail(c, iid); }
    catch (e) { err.textContent = e.message; err.hidden = false; form.showErrors(e.fields); }
  };
  return h('div', { class: 'stack', style: { marginTop: '10px' } }, err, s.form.length ? form.el : null,
    s.is_approval ? h('label', { class: 'field' }, 'Comment', comment) : null,
    h('div', { class: 'btn-row' }, s.is_approval ? [h('button', { class: 'btn primary', onclick: () => submit('approve') }, 'Approve'), h('button', { class: 'btn danger', onclick: () => submit('reject') }, 'Reject')]
      : h('button', { class: 'btn primary', onclick: () => submit() }, 'Complete step')));
}

export async function tasks(c) {
  const d = await get('/api/tasks');
  mount(c, pageHead('My tasks & approvals', 'Workflow steps waiting on a role you hold, and onboarding checklist items.'),
    card(`Workflow steps (${d.workflow_steps.length})`, table([{ label: 'Workflow', render: (t) => h('a', { href: `#/workflows/${t.instance_id}` }, t.title) }, { label: 'Step', key: 'name' },
      { label: 'Type', render: (t) => t.is_approval ? h('span', { class: 'badge red' }, 'Approval') : h('span', { class: 'badge amber' }, 'Action') }, { label: 'Due', render: (t) => fdate(t.due_at) },
      { label: 'Status', render: (t) => t.blocked_reason ? h('span', { class: 'small muted' }, t.blocked_reason) : h('span', { class: 'badge green' }, 'Ready') }], d.workflow_steps,
    { onRow: (t) => { location.hash = `#/workflows/${t.instance_id}`; }, emptyText: 'Nothing is waiting for you.' })),
    h('div', { style: { height: '16px' } }),
    card(`Onboarding checklist (${d.onboarding.length})`, table([{ label: 'Task', key: 'task' }, { label: 'For', render: (t) => h('a', { href: `#/r/${t.subject_type === 'student' ? 'students' : 'employees'}/${t.subject_id}` }, `${t.subject_type} #${t.subject_id}`) },
      { label: 'Due', render: (t) => fdate(t.due_date) }, { label: '', render: (t) => h('button', { class: 'btn sm', onclick: async (e) => { e.stopPropagation(); await post(`/api/tasks/onboarding/${t.id}/done`); toast('Done', 'ok'); tasks(c); } }, 'Mark done') }], d.onboarding)));
}

export async function staffingRequest(c) {
  const depts = await lookups('departments');
  const fields = [{ name: 'title', type: 'text', label: 'Position title', required: true }, { name: 'department_id', type: 'fk', ref: 'departments', label: 'Department', required: true },
    { name: 'employment_type', type: 'enum', label: 'Employment type', options: ['full_time', 'part_time', 'contract'] },
    { name: 'budgeted_salary_cents', type: 'money', label: 'Budgeted annual salary', required: true }, { name: 'justification', type: 'textarea', label: 'Justification (need, impact, timing)', required: true }];
  const form = await buildForm(fields, { department_id: state.session.user.department_id, employment_type: 'full_time' }, { lookups: async () => depts });
  const err = h('div', { class: 'alert err', hidden: true });
  mount(c, pageHead('Request staff', 'Starts Workflow B: Finance checks and reserves the staffing budget → Principal/Director approves → HR recruits → Director issues the contract → IT & Payroll onboard.'),
    card(null, h('form', { onsubmit: async (e) => {
      e.preventDefault(); err.hidden = true;
      try { const r = await post('/api/workflows/start', { workflow: 'recruitment', payload: form.read() }); toast('Staffing request submitted', 'ok'); location.hash = `#/workflows/${r.instance.id}`; }
      catch (ex) { err.textContent = ex.message; err.hidden = false; form.showErrors(ex.fields); }
    } }, err, form.el, h('div', { class: 'btn-row', style: { marginTop: '14px' } }, h('button', { class: 'btn primary', type: 'submit' }, 'Submit request')))));
}

export async function procurementNew(c) {
  const sups = await lookups('suppliers');
  const items = [];
  const itemsBox = h('div', { class: 'stack' });
  const total = h('b', {}, money(0));
  const recalc = () => { total.textContent = money(items.reduce((s, it) => s + (parseFloat(it.q.value) || 0) * Math.round((parseFloat(it.c.value) || 0) * 100), 0)); };
  const addItem = () => {
    const it = { d: h('input', { placeholder: 'Description', required: true }), q: h('input', { type: 'number', min: 1, value: 1, oninput: recalc, style: { width: '90px' } }), c: h('input', { type: 'number', step: '0.01', min: 0, placeholder: 'Unit cost', oninput: recalc, style: { width: '130px' } }) };
    items.push(it);
    const row = h('div', { class: 'row' }, it.d, it.q, it.c, h('button', { class: 'btn sm ghost', type: 'button', onclick: () => { items.splice(items.indexOf(it), 1); row.remove(); recalc(); } }, icon('x')));
    itemsBox.appendChild(row);
  };
  addItem();
  const t = h('input', { required: true }); const j = h('textarea', { required: true, placeholder: 'Learning or operational need this purchase meets' });
  const sup = h('select', {}, h('option', { value: '' }, 'No preference'), (sups || []).map((s) => h('option', { value: s.id }, s.label)));
  const cat = h('select', {}, ['resources', 'operations', 'capital'].map((x) => h('option', { value: x }, title(x))));
  const err = h('div', { class: 'alert err', hidden: true });
  mount(c, pageHead('New purchase request', 'Starts Workflow C: Procurement review → Finance budget validation & reservation → approval (threshold-based, never by the requester) → purchase order → receipt → 3-way invoice match → payment record.'),
    card(null, h('form', { onsubmit: async (e) => {
      e.preventDefault(); err.hidden = true;
      try {
        const r = await post('/api/procurement/requests', { title: t.value, justification: j.value, supplier_id: sup.value ? parseInt(sup.value, 10) : null, budget_category: cat.value,
          items: items.map((it) => ({ description: it.d.value, quantity: parseInt(it.q.value, 10), unit_cost_cents: Math.round(parseFloat(it.c.value || '0') * 100) })) });
        toast('Purchase request submitted', 'ok'); location.hash = `#/workflows/${r.instance.id}`;
      } catch (ex) { err.textContent = ex.message + (ex.fields ? ' ' + Object.values(ex.fields).join('; ') : ''); err.hidden = false; }
    } }, h('div', { class: 'stack' }, err,
      h('div', { class: 'form-grid' }, h('label', { class: 'field' }, 'Title *', t), h('label', { class: 'field' }, 'Preferred supplier', sup), h('label', { class: 'field' }, 'Budget line', cat), h('label', { class: 'field wide' }, 'Justification *', j)),
      h('h4', {}, 'Items'), itemsBox, h('div', { class: 'row', style: { justifyContent: 'space-between' } }, h('button', { class: 'btn sm', type: 'button', onclick: addItem }, icon('plus'), 'Add item'), h('span', {}, 'Estimated total: ', total)),
      h('div', { class: 'btn-row' }, h('button', { class: 'btn primary', type: 'submit' }, 'Submit request'))))));
}

export async function payroll(c) {
  const runs = await get('/api/r/payroll_runs?per_page=24');
  const period = h('input', { type: 'month', value: new Date().toISOString().slice(0, 7) });
  const preview = h('div', {});
  mount(c, pageHead('Payroll', 'Workflow E — compiled by the Finance agent from ACTIVE contracts and approved unpaid leave; reviewed by a different finance officer; approved by the Director; disbursement recorded. HR cannot edit payroll.'),
    card('Run payroll', h('div', { class: 'stack' }, h('div', { class: 'row' }, h('label', { class: 'field' }, 'Period', period),
      h('button', { class: 'btn', onclick: async () => {
        const r = await post('/api/agents/finance/run', { tool: 'payroll_preview', args: { period: period.value } });
        const { renderBlocks } = await import('../ui.js'); mount(preview, h('div', { class: 'stack' }, renderBlocks(r.blocks)));
      } }, 'Preview (no save)'),
      h('button', { class: 'btn primary', onclick: async () => {
        if (!await confirmDialog('Start payroll', `Start the payroll workflow for ${period.value}? The Finance agent will compile lines immediately; a second finance officer must review.`)) return;
        try { const r = await post('/api/workflows/start', { workflow: 'payroll', payload: { period: period.value } }); location.hash = `#/workflows/${r.instance.id}`; } catch (e) { toast(e.message, 'err'); }
      } }, 'Start payroll workflow')), preview)),
    h('div', { style: { height: '16px' } }),
    card('Payroll runs', table([{ label: 'Period', key: 'period' }, { label: 'Status', render: (r) => badge(r.status) }, { label: 'Employees', key: 'employee_count', num: true },
      { label: 'Gross', render: (r) => money(r.total_gross_cents), num: true }, { label: 'Net', render: (r) => money(r.total_net_cents), num: true },
      { label: '', render: (r) => r.workflow_instance_id ? h('a', { href: `#/workflows/${r.workflow_instance_id}` }, 'Workflow') : '' }], runs.rows, { onRow: (r) => { location.hash = `#/r/payroll_runs/${r.id}`; } })));
}
