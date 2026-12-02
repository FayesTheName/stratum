import { get } from '../api.js';
import { badge, barChart, card, empty, fdate, h, lineChart, meter, money, mount, pageHead, pct, stat, state, table, title } from '../ui.js';

const greet = () => { const hr = new Date().getHours(); return hr < 12 ? 'Good morning' : hr < 18 ? 'Good afternoon' : 'Good evening'; };

export async function dashboard(c) {
  const d = await get('/api/dashboard');
  const u = state.session.user;
  const first = u.display_name.split(' ')[0];
  const parts = [pageHead(`${greet()}, ${first}`, new Date().toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' }),
    u.permissions.includes('terminal.use') ? [h('a', { class: 'btn', href: '#/terminal' }, 'Open terminal'), h('a', { class: 'btn primary', href: '#/tasks' }, `My tasks (${d.tasks.length})`)] : null)];
  if (d.role_view === 'student') parts.push(studentView(d));
  else if (d.role_view === 'parent') parts.push(parentView(d));
  else {
    if (d.executive) parts.push(executiveView(d.executive));
    if (d.teacher) parts.push(teacherView(d.teacher));
    if (d.department && d.department.length) parts.push(h('div', { class: 'grid g3' }, d.department.map(deptCard)));
  }
  parts.push(h('div', { class: 'grid g3', style: { marginTop: '16px' } },
    d.role_view !== 'student' && d.role_view !== 'parent' ? card('My tasks & approvals', tasksList(d.tasks), h('a', { href: '#/tasks', class: 'hint' }, 'All →')) : null,
    card('Announcements', d.announcements.length ? h('ul', { class: 'list' }, d.announcements.map((a) => h('li', {}, h('div', {}, h('a', { class: 'title', href: `#/r/communications/${a.id}` }, a.title), h('div', { class: 'small muted' }, fdate(a.sent_at)))))) : empty('No announcements.')),
    card('Upcoming', d.events.length ? h('ul', { class: 'list' }, d.events.map((e) => h('li', {}, h('div', {}, h('div', { class: 'title' }, e.title), h('div', { class: 'small muted' }, fdate(e.starts_at), e.location ? ' · ' + e.location : '')), badge(e.event_type)))) : empty('Nothing scheduled.'))));
  mount(c, ...parts);
}

function tasksList(tasks) {
  if (!tasks.length) return empty('Nothing waiting for you.');
  return h('ul', { class: 'list' }, tasks.map((t) => h('li', {}, h('div', {}, h('a', { class: 'title', href: `#/workflows/${t.instance_id}` }, t.name), h('div', { class: 'small muted' }, t.title)),
    t.is_approval ? h('span', { class: 'badge red' }, 'Approval') : h('span', { class: 'badge amber' }, 'Action'))));
}

function deptCard(cd) {
  return card(cd.title, h('div', { class: 'stats' }, cd.stats.map(([l, v, kind]) => stat(l, kind === 'money' ? money(v) : String(v), { href: cd.link }))), h('a', { class: 'hint', href: cd.link }, 'Open →'));
}

function executiveView(x) {
  const e = x.enrollment, a = x.admissions, att = x.attendance, ac = x.academic;
  const rows = [
    h('h4', { style: { margin: '6px 0 10px' } }, 'Academic'),
    h('div', { class: 'stats' },
      stat('Students enrolled', e.total_current, { href: '#/r/students', trend: `${e.change_pct >= 0 ? '▲' : '▼'} ${Math.abs(e.change_pct)}% vs ${e.previous_year}`, trendCls: e.change_pct >= 0 ? 'up' : 'down' }),
      stat('Attendance (10 days)', pct(att.rate), { href: '#/reports' }), stat('Assessment completion', pct(x.assessment_completion.rate), { href: '#/reports' }),
      stat('Declining students', x.declining, { href: '#/reports' }), stat('Active interventions', (x.interventions.find((i) => i.status === 'active') || {}).n || 0, { href: '#/r/intervention_plans' })),
    h('div', { class: 'grid g3', style: { marginTop: '14px' } },
      card('Enrollment by year level', barChart(e.rows.map((r) => ({ label: r.year_level, value: r.current, value2: r.previous })), { series2: true }),
        h('div', { class: 'legend' }, h('span', {}, h('i', { style: { background: 'var(--accent)' } }), e.current_year), h('span', {}, h('i', { style: { background: 'var(--ink)', opacity: .55 } }), e.previous_year))),
      card('Daily attendance %', lineChart(att.by_day.map((d) => ({ label: d.date.slice(5), value: d.rate })), { unit: '%' })),
      card('Average by subject', barChart(ac.by_subject.map((s) => ({ label: s.subject.split(' ')[0], value: s.avg_pct })), { unit: '%', max: 100 }))),
  ];
  rows.push(h('h4', { style: { margin: '20px 0 10px' } }, 'Admissions & student affairs'),
    h('div', { class: 'stats' }, stat('Open inquiries', a.inquiries_open, { href: '#/r/admission_inquiries' }), stat('Applications in progress', a.pending, { href: '#/r/admission_applications' }),
      stat('Acceptance rate', pct(a.acceptance_rate)), stat('Enrollment conversion', pct(a.conversion_rate)),
      stat('Places available', a.places.reduce((s, p) => s + p.available, 0)), stat('New concern flags', x.student_affairs.flags_new, { href: '#/r/concern_flags' })));
  if (x.hr) rows.push(h('h4', { style: { margin: '20px 0 10px' } }, 'Human resources'), h('div', { class: 'stats' },
    stat('Employees', x.hr.headcount, { href: '#/r/employees' }), stat('Recruitment pipeline', x.hr.pipeline.length, { href: '#/r/job_positions' }),
    stat('Turnover (12m)', pct(x.hr.turnover_pct)), stat('Payroll / month', money(x.hr.payroll_monthly_commitment_cents), { href: '#/r/payroll_runs' }),
    stat('Contracts expiring (90d)', x.hr.contracts_expiring.length, { href: '#/r/employee_contracts' }), stat('Leave days used', x.hr.leave_days.reduce((s, l) => s + l.days, 0))));
  if (x.finance) {
    const f = x.finance;
    rows.push(h('h4', { style: { margin: '20px 0 10px' } }, `Finance · ${f.academic_year}`), h('div', { class: 'stats' },
      stat('Revenue YTD', money(f.revenue_cents), { href: '#/r/payments' }), stat('Expenses YTD', money(f.expenses_cents)), stat('Payroll YTD', money(f.payroll_cents)),
      stat('Tuition collection', pct(f.collection_rate), { href: '#/r/invoices' }), stat('Receivables', money(f.receivables_cents), { href: '#/r/invoices' }), stat('Overdue', money(f.overdue_cents))),
    h('div', { class: 'grid g2', style: { marginTop: '14px' } },
      card('Cash flow by month', barChart(f.cash_flow.map((m) => ({ label: m.month.slice(2), value: Math.round(m.cash_in / 100), value2: Math.round(m.cash_out / 100) })), { series2: true }),
        h('div', { class: 'legend' }, h('span', {}, h('i', { style: { background: 'var(--accent)' } }), 'In'), h('span', {}, h('i', { style: { background: 'var(--ink)', opacity: .55 } }), 'Out'))),
      card('Budget utilisation', table([{ label: 'Department', key: 'department' }, { label: 'Allocated', render: (r) => money(r.allocated), num: true },
        { label: 'Used', render: (r) => h('div', { style: { minWidth: '90px' } }, meter(r.committed + r.spent, r.allocated), h('span', { class: 'small muted' }, pct(r.utilisation_pct))) }], f.budgets))));
  }
  if (x.procurement) {
    const p = x.procurement;
    rows.push(h('h4', { style: { margin: '20px 0 10px' } }, 'Procurement & inventory'), h('div', { class: 'stats' },
      stat('Pending requests', p.pending, { href: '#/r/purchase_requests' }), stat('Awaiting approval', p.pending_approvals.length, { href: '#/r/purchase_requests' }),
      stat('Approved orders', p.approved_orders, { href: '#/r/purchase_orders' }), stat('Outstanding deliveries', p.outstanding_deliveries.length),
      stat('Inventory alerts', p.inventory_alerts.length, { href: '#/r/inventory_items' }), stat('Top supplier', p.suppliers[0] ? p.suppliers[0].name.replace(' (demo)', '') : '—')));
  }
  return h('div', { class: 'stack' }, card(null, h('div', {}, rows)));
}

function teacherView(t) {
  return h('div', { class: 'grid g3', style: { marginBottom: '16px' } },
    card("Today's timetable", t.timetable_today.length ? table([{ label: 'Time', render: (r) => `${r.start}` }, { label: 'Class', key: 'class' }, { label: 'Subject', key: 'subject' }, { label: 'Room', key: 'room' }], t.timetable_today) : empty('No lessons today.'), h('a', { class: 'hint', href: '#/timetable' }, 'Week →')),
    card('Attendance to take', t.attendance_todo.length ? h('div', { class: 'chips' }, t.attendance_todo.map((c) => h('a', { class: 'chip', href: `#/attendance/${c.id}` }, c.name))) : h('div', { class: 'alert ok' }, 'All registers taken today.'),
      h('a', { class: 'hint', href: '#/attendance' }, 'Attendance →')),
    card('Pending marking', t.pending_marking.length ? h('ul', { class: 'list' }, t.pending_marking.map((p) => h('li', {}, h('a', { href: `#/r/assignments/${p.id}` }, p.title), h('span', { class: 'badge amber' }, `${p.unmarked} to mark`)))) : empty('All caught up.')),
    card('Upcoming lessons', t.upcoming_lessons.length ? h('ul', { class: 'list' }, t.upcoming_lessons.map((l) => h('li', {}, h('div', {}, h('a', { class: 'title', href: `#/r/lessons/${l.id}` }, l.title), h('div', { class: 'small muted' }, fdate(l.planned_date))), badge(l.status)))) : empty('No upcoming lessons.'),
      t.incomplete_lessons ? h('span', { class: 'badge amber' }, `${t.incomplete_lessons} incomplete this week`) : null),
    card('My classes', h('div', { class: 'chips' }, t.classes.map((c) => h('a', { class: 'chip', href: `#/gradebook/${c.id}` }, `${c.class} · ${c.subject}`))), h('a', { class: 'hint', href: '#/gradebook' }, 'Gradebook →')),
    card('Homeroom concerns', t.homeroom_concerns.length ? h('ul', { class: 'list' }, t.homeroom_concerns.map((f) => h('li', {}, h('div', {}, h('div', { class: 'title' }, f.student), h('div', { class: 'small muted' }, f.detail))))) : empty('No new flags for your homeroom.')));
}

function childCard(ch) {
  const s = ch.student;
  return card(`${s.first_name} ${s.last_name}`, h('div', { class: 'stack' },
    h('div', { class: 'stats' }, stat('Class', ch.class ? ch.class.name : '—'), stat('Attendance', pct(ch.attendance.rate), { href: '#/r/attendance_records' }),
      ch.outstanding_balance_cents !== null && ch.outstanding_balance_cents !== undefined ? stat('Balance due', money(ch.outstanding_balance_cents), { href: '#/r/invoices' }) : null),
    h('div', {}, h('h4', {}, 'Recent feedback'), ch.recent_feedback.length ? table([{ label: 'Subject', key: 'subject' }, { label: 'Task', key: 'title' },
      { label: 'Score', render: (g) => `${g.score}/${g.max_score}`, num: true }, { label: 'Feedback', render: (g) => g.feedback || '—' }], ch.recent_feedback) : empty('No released results yet.')),
    h('div', {}, h('h4', {}, 'Coming up'), ch.upcoming_tasks.length ? h('ul', { class: 'list' }, ch.upcoming_tasks.map((t) => h('li', {}, h('div', {}, h('div', { class: 'title' }, t.title), h('div', { class: 'small muted' }, `${t.subject} · due ${fdate(t.due_date)}`)), t.submission ? badge(t.submission) : h('span', { class: 'badge amber' }, 'To do')))) : empty('No upcoming tasks.')),
    ch.current_units.length ? h('div', {}, h('h4', {}, 'Current units of inquiry'), h('div', { class: 'chips' }, ch.current_units.map((u) => h('a', { class: 'chip', href: `#/curriculum/unit/${u.id}` }, `${u.subject}: ${u.title}`)))) : null));
}

function studentView(d) {
  const s = d.student;
  return h('div', { class: 'stack' },
    h('div', { class: 'grid g3' },
      card("Today's timetable", d.timetable_today.length ? table([{ label: 'Time', key: 'start' }, { label: 'Subject', key: 'subject' }, { label: 'Teacher', key: 'teacher' }, { label: 'Room', key: 'room' }], d.timetable_today) : empty('No lessons today.'), h('a', { class: 'hint', href: '#/timetable' }, 'Week →')),
      card('My learning assistant', h('div', {}, h('p', { class: 'muted' }, 'Get help planning, reflecting and practising — it won\'t do graded work for you.'), h('a', { class: 'btn primary', href: '#/assistant' }, 'Open assistant'))),
      card('My portfolio', h('div', {}, h('p', { class: 'muted' }, 'Collect evidence of learning and reflect on growth.'), h('a', { class: 'btn', href: '#/r/portfolio_entries/new' }, 'Add evidence')))),
    childCard(s));
}

function parentView(d) {
  return h('div', { class: 'stack' },
    d.consent_pending.length ? h('div', { class: 'alert warn' }, h('b', {}, 'Permission needed: '), d.consent_pending.map((f) => h('a', { href: `#/r/consent_forms/${f.id}`, style: { marginRight: '10px' } }, f.title))) : null,
    h('div', { class: 'grid g2' }, d.children.length ? d.children.map(childCard) : card('Children', empty('No verified children linked to your account. Please contact the registrar.'))),
    d.unread_messages ? h('div', { class: 'alert info' }, `You have ${d.unread_messages} unread message(s). `, h('a', { href: '#/r/messages' }, 'Open messages')) : null);
}
