// Reports, notifications, settings (password, MFA), system & integrations, access matrix, safeguarding concern form.
import { get, post } from '../api.js';
import { badge, barChart, card, confirmDialog, empty, fdatetime, h, icon, lineChart, meter, money, mount, pageHead, pct, stat, state, table, title, toast } from '../ui.js';

const can = (p) => state.session.user.permissions.includes(p);

export async function reports(c) {
  const sections = [];
  const tryGet = (p) => get(p).catch(() => null);
  const yr = state.query.get('year') || '';
  const [att, acad, enr, adm, dec, fin, hr, proc] = await Promise.all([
    tryGet('/api/reports/attendance?days=15' + (yr ? '&year=' + yr : '')), tryGet('/api/reports/academic' + (yr ? '?year=' + yr : '')), tryGet('/api/reports/enrollment'),
    tryGet('/api/reports/admissions'), tryGet('/api/reports/declining'), tryGet('/api/reports/finance'), tryGet('/api/reports/hr'), tryGet('/api/reports/procurement')]);
  const yearSel = h('select', { onchange: (e) => { location.hash = '#/reports' + (e.target.value ? '?year=' + e.target.value : ''); } }, h('option', { value: '' }, 'All year levels'), [7, 8, 9, 10].map((y) => h('option', { value: y, selected: yr === String(y) }, 'Year ' + y)));
  if (att) sections.push(card(`Attendance · ${att.from} → ${att.to}`, h('div', { class: 'stack' }, h('div', { class: 'stats' }, stat('Rate', pct(att.rate)), stat('Absences', att.absences), stat('Late', att.late)),
    lineChart(att.by_day.map((d) => ({ label: d.date.slice(5), value: d.rate })), { unit: '%' }),
    table([{ label: 'Year', key: 'year_level' }, { label: 'Rate', render: (r) => pct(r.rate), num: true }, { label: 'Records', key: 'records', num: true }], att.by_year))));
  if (acad) sections.push(card('Academic performance', h('div', { class: 'stack' }, barChart(acad.by_subject.map((s) => ({ label: s.subject.split(' ')[0], value: s.avg_pct })), { unit: '%', max: 100 }),
    h('h4', {}, 'Trend across reporting periods'), lineChart(acad.by_term.map((t) => ({ label: t.term.replace(/ \d{4}–\d{4}/, ''), value: t.avg_pct })), { unit: '%' }))));
  if (dec) sections.push(card(`Students declining across two reporting periods (${dec.length})`, table([{ label: 'Student', render: (r) => h('a', { href: `#/r/students/${r.student_id}` }, r.student) }, { label: 'Year', key: 'year_level' },
    { label: 'P1', key: 'period_1', num: true }, { label: 'P2', key: 'period_2', num: true }, { label: 'P3', key: 'period_3', num: true }, { label: 'Drop', render: (r) => h('span', { class: 'down' }, '−' + r.total_drop), num: true }], dec, { emptyText: 'No students meet the decline rule.' })));
  if (enr) sections.push(card(`Enrollment · ${enr.current_year} vs ${enr.previous_year}`, h('div', { class: 'stack' }, h('div', { class: 'stats' }, stat(enr.current_year, enr.total_current), stat(enr.previous_year, enr.total_previous), stat('Change', pct(enr.change_pct))),
    barChart(enr.rows.map((r) => ({ label: r.year_level, value: r.current, value2: r.previous })), { series2: true }))));
  if (adm) sections.push(card('Admissions funnel', h('div', { class: 'stack' }, h('div', { class: 'stats' }, stat('Inquiries', adm.inquiries), stat('Applications', adm.applications), stat('Acceptance', pct(adm.acceptance_rate)), stat('Conversion', pct(adm.conversion_rate))),
    table([{ label: 'Status', render: (r) => badge(r[0]) }, { label: 'Applications', render: (r) => r[1], num: true }], Object.entries(adm.by_status)))));
  if (fin) sections.push(card(`Finance · ${fin.academic_year}`, h('div', { class: 'stack' }, h('div', { class: 'stats' }, stat('Revenue', money(fin.revenue_cents)), stat('Expenses', money(fin.expenses_cents)), stat('Receivables', money(fin.receivables_cents)), stat('Collection', pct(fin.collection_rate))),
    table([{ label: 'Department', key: 'department' }, { label: 'Allocated', render: (b) => money(b.allocated), num: true }, { label: 'Committed', render: (b) => money(b.committed), num: true }, { label: 'Spent', render: (b) => money(b.spent), num: true }, { label: 'Use', render: (b) => meter(b.committed + b.spent, b.allocated) }], fin.budgets))));
  if (hr) sections.push(card('Workforce', h('div', { class: 'stack' }, h('div', { class: 'stats' }, stat('Headcount', hr.headcount), stat('Turnover 12m', pct(hr.turnover_pct)), stat('Payroll / month', money(hr.payroll_monthly_commitment_cents))),
    table([{ label: 'Open position', key: 'title' }, { label: 'Dept', key: 'department' }, { label: 'Status', render: (p) => badge(p.status) }, { label: 'Applicants', key: 'applicants', num: true }, { label: 'Step', render: (p) => p.current_step || '—' }], hr.pipeline),
    table([{ label: 'Contract ending', key: 'employee' }, { label: 'Date', key: 'end_date' }], hr.contracts_expiring, { emptyText: 'No contracts ending in 90 days.' }))));
  if (proc) sections.push(card('Procurement & inventory', h('div', { class: 'stack' }, h('div', { class: 'stats' }, stat('Pending', proc.pending), stat('Awaiting finance', proc.awaiting_finance.length), stat('Stock alerts', proc.inventory_alerts.length)),
    table([{ label: 'Supplier', key: 'name' }, { label: 'Rating', key: 'rating', num: true }, { label: 'On-time %', key: 'on_time_delivery_pct', num: true }], proc.suppliers))));
  mount(c, pageHead('Reports', 'Live school intelligence from the shared database. Sections appear according to your report permissions.', [yearSel,
    can('terminal.use') ? h('a', { class: 'btn', href: '#/terminal?cmd=' + encodeURIComponent('/school dashboard') }, icon('terminal'), 'Ask the Reporting agent') : null]),
  sections.length ? h('div', { class: 'grid g2' }, sections) : card(null, empty('No reports are available to your role.')));
}

export async function notifications(c) {
  const d = await get('/api/notifications');
  mount(c, pageHead('Notifications', null, [h('button', { class: 'btn', onclick: async () => { await post('/api/notifications/read'); notifications(c); } }, 'Mark all read')]),
    card(null, d.items.length ? h('ul', { class: 'list' }, d.items.map((n) => h('li', {}, h('div', {}, h('a', { class: 'title', href: n.link || '#' }, n.title), n.body ? h('div', { class: 'small muted' }, n.body) : null),
      h('div', { class: 'small muted' }, badge(n.category), ' ', fdatetime(n.created_at), n.read_at ? '' : ' • new')))) : empty('No notifications.')));
}

export async function settings(c) {
  const s = await get('/api/auth/session');
  const u = s.user;
  const cur = h('input', { type: 'password', autocomplete: 'current-password' }); const np = h('input', { type: 'password', autocomplete: 'new-password' });
  const mfaBox = h('div', {});
  const renderMfa = (enabled) => mount(mfaBox, enabled ? h('div', { class: 'alert ok' }, 'Two-factor authentication is ON for your account.') : h('div', { class: 'stack' },
    h('p', {}, u.privileged ? 'Your role is privileged — two-factor authentication is strongly recommended (and can be enforced by the administrator).' : 'Add a second factor using any TOTP authenticator app.'),
    h('button', { class: 'btn primary', onclick: async () => {
      const r = await post('/api/auth/mfa/setup');
      const code = h('input', { inputmode: 'numeric', placeholder: '123456' });
      mount(mfaBox, h('div', { class: 'stack' }, h('p', {}, 'Add this key to your authenticator app (manual entry), then enter the 6-digit code it shows.'),
        h('pre', { class: 'draft-box mono' }, r.secret), h('p', { class: 'small muted' }, r.otpauth_uri),
        h('div', { class: 'row' }, code, h('button', { class: 'btn primary', onclick: async () => { try { await post('/api/auth/mfa/enable', { code: code.value }); toast('Two-factor enabled', 'ok'); renderMfa(true); } catch (e) { toast(e.message, 'err'); } } }, 'Verify & enable'))));
    } }, 'Set up two-factor authentication')));
  renderMfa(s.mfa_enabled);
  mount(c, pageHead('Account & settings'),
    h('div', { class: 'grid g2' },
      card('Profile', h('dl', { class: 'kv' }, h('dt', {}, 'Name'), h('dd', {}, u.display_name), h('dt', {}, 'Username'), h('dd', {}, u.username), h('dt', {}, 'Roles'), h('dd', {}, u.roles.map(title).join(', ')),
        h('dt', {}, 'Permissions'), h('dd', {}, h('details', {}, h('summary', {}, `${u.permissions.length} permissions`), h('div', { class: 'small mono' }, u.permissions.join('\n')))))),
      card('Two-factor authentication', mfaBox),
      card('Change password', h('form', { class: 'stack', onsubmit: async (e) => { e.preventDefault(); try { await post('/api/auth/password', { current_password: cur.value, new_password: np.value }); toast('Password changed; other sessions signed out', 'ok'); cur.value = np.value = ''; } catch (ex) { toast(ex.message, 'err'); } } },
        h('label', { class: 'field' }, 'Current password', cur), h('label', { class: 'field' }, 'New password', np, h('span', { class: 'help' }, '12+ characters with an uppercase letter and a number.')), h('button', { class: 'btn primary' }, 'Update password'))),
      card('Appearance', h('div', { class: 'btn-row' }, ['light', 'dark', 'system'].map((t) => h('button', { class: 'btn', onclick: () => {
        try { t === 'system' ? localStorage.removeItem('sos-theme') : localStorage.setItem('sos-theme', t); } catch (_) {}
        t === 'system' ? document.documentElement.removeAttribute('data-theme') : document.documentElement.setAttribute('data-theme', t);
      } }, title(t)))))));
}

export async function system(c) {
  const [health, st] = await Promise.all([get('/api/system/health').catch(() => null), get('/api/meta/status')]);
  const { renderBlocks } = await import('../ui.js');
  mount(c, pageHead('System & integrations', 'Health, integrations, backups and governance. Integrations that are not configured are shown honestly as such.', [
    can('it.backup') ? h('button', { class: 'btn primary', onclick: async () => { if (!await confirmDialog('Create backup', 'Write a consistent snapshot of the database to the server backup directory?')) return; try { const r = await post('/api/system/backup'); toast('Backup created: ' + r.file, 'ok'); } catch (e) { toast(e.message, 'err'); } } }, icon('archive'), 'Create backup') : null,
    h('a', { class: 'btn', href: '#/system/access' }, icon('key'), 'Access matrix'), h('a', { class: 'btn', href: '#/r/audit_logs' }, icon('list'), 'Audit log')]),
  h('div', { class: 'grid g2' },
    health ? card(health.title, h('div', { class: 'stack' }, renderBlocks(health.blocks))) : null,
    card('Workflow definitions', table([{ label: '', render: (w) => h('b', {}, w.letter) }, { label: 'Workflow', key: 'name' }, { label: 'Steps', render: (w) => w.steps.length, num: true },
      { label: 'Approvals', render: (w) => w.steps.filter((s) => s.approval).length, num: true }, { label: 'Agent steps', render: (w) => w.steps.filter((s) => s.automatic).length, num: true }], st.workflows)),
    card('Security posture', h('ul', {}, h('li', {}, 'Passwords: PBKDF2-SHA256, 310k iterations, per-user salt'), h('li', {}, 'Sessions: HttpOnly SameSite=Strict cookies; 30-min idle & 12-h absolute expiry'),
      h('li', {}, 'CSRF tokens on every write; strict Content-Security-Policy; no inline scripts'), h('li', {}, `MFA for privileged roles: ${st.mfa_enforced ? 'ENFORCED' : 'available, not enforced (set SOS_MFA_ENFORCE=1)'}`),
      h('li', {}, 'Rate limits on sign-in, API, terminal and agents; account lockout after 5 failures'), h('li', {}, 'Encryption at rest/in transit: provided by deployment (TLS proxy, encrypted volume) — not by this dev server')))));
}

export async function accessMatrix(c) {
  const d = await get('/api/meta/access-matrix');
  const scopeTxt = (o) => Object.entries(o || {}).map(([s, roles]) => h('div', { class: 'small' }, h('b', {}, s), ': ', roles.length > 12 ? `${roles.length} roles` : roles.map(title).join(', ')));
  mount(c, pageHead('Access matrix', 'Generated live from the resource registry and permission definitions — the same rules the server enforces.'),
    card('Roles', table([{ label: 'Role', key: 'name' }, { label: 'Category', render: (r) => title(r.category) }, { label: 'Privileged', render: (r) => r.privileged ? h('span', { class: 'badge red' }, 'yes') : '' }, { label: 'Description', key: 'description' }], d.roles)),
    h('div', { style: { height: '16px' } }),
    card('Named permissions', table([{ label: 'Permission', render: (p) => h('code', {}, p.code) }, { label: 'Description', key: 'description' }, { label: 'High impact', render: (p) => p.high_impact ? h('span', { class: 'badge red' }, 'confirm') : '' },
      { label: 'Roles', render: (p) => p.roles.length > 12 ? `${p.roles.length} roles (all staff)` : p.roles.map(title).join(', ') }], d.permissions)),
    h('div', { style: { height: '16px' } }),
    card('Records: read / write scopes', table([{ label: 'Module', key: 'group' }, { label: 'Record type', key: 'resource' }, { label: 'Read', render: (r) => [scopeTxt(r.read), r.inherit ? h('div', { class: 'small muted' }, 'inherits ' + r.inherit) : null] },
      { label: 'Write', render: (r) => scopeTxt(r.write) }, { label: 'Create', render: (r) => r.create.length > 12 ? `${r.create.length} roles` : r.create.map(title).join(', ') || '—' }, { label: 'Audited reads', render: (r) => r.audited_reads ? '✓' : '' }], d.resources)));
}

export async function safeguardingReport(c) {
  const pre = state.query.get('student_id');
  const q = h('input', { placeholder: 'Search student name…' });
  const sel = h('select', { required: true }, h('option', { value: '' }, 'Choose student'));
  const load = async () => { const r = await get('/api/students/lookup?q=' + encodeURIComponent(q.value)); mount(sel, h('option', { value: '' }, 'Choose student'), r.students.map((s) => h('option', { value: s.id, selected: String(s.id) === pre }, `${s.name} (${s.year_level})`))); };
  q.addEventListener('input', load); await load();
  if (pre && !sel.value) { const r = await get(`/api/r/students/${pre}`).catch(() => null); if (r) sel.appendChild(h('option', { value: pre, selected: true }, r.record._label)); }
  const cat = h('select', {}, ['Wellbeing', 'Physical harm', 'Emotional harm', 'Neglect', 'Online safety', 'Peer-on-peer', 'Other'].map((x) => h('option', {}, x)));
  const risk = h('select', {}, ['low', 'medium', 'high', 'urgent'].map((x) => h('option', { value: x, selected: x === 'medium' }, title(x))));
  const sum = h('textarea', { placeholder: 'Record facts: what you saw or heard, the student\'s own words, date/time, who was present. Do not investigate or promise confidentiality.', style: { minHeight: '140px' } });
  const msg = h('div', {});
  mount(c, pageHead('Report a safeguarding concern', 'Goes directly and only to the designated Safeguarding Lead(s). You will not be able to view the case afterwards — this protects the student.'),
    h('div', { class: 'alert warn', style: { marginBottom: '14px' } }, 'If a child is in immediate danger, act now: contact the Safeguarding Lead in person and emergency services. This form does not replace that.'),
    card(null, h('form', { class: 'stack', onsubmit: async (e) => {
      e.preventDefault();
      try { const r = await post('/api/safeguarding/report', { student_id: parseInt(sel.value, 10), category: cat.value, risk_level: risk.value, summary: sum.value }); mount(msg, h('div', { class: 'alert ok' }, r.message)); sum.value = ''; }
      catch (ex) { mount(msg, h('div', { class: 'alert err' }, ex.message)); }
    } }, msg, h('div', { class: 'form-grid' }, h('label', { class: 'field' }, 'Find student', q), h('label', { class: 'field' }, 'Student *', sel), h('label', { class: 'field' }, 'Category', cat), h('label', { class: 'field' }, 'Your assessment of urgency', risk),
      h('label', { class: 'field wide' }, 'What happened *', sum)), h('div', { class: 'btn-row' }, h('button', { class: 'btn primary' }, icon('shield'), 'Submit to Safeguarding Lead')))));
}
