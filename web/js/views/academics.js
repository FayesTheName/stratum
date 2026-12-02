// Curriculum map, LXD unit planner, gradebook, attendance, timetable.
import { get, post } from '../api.js';
import { badge, card, confirmDialog, empty, fdate, h, icon, modal, mount, pageHead, renderBlocks, state, table, title, toast } from '../ui.js';

const can = (p) => state.session.user.permissions.includes(p);

export async function curriculumMap(c) {
  const ay = state.query.get('ay');
  const d = await get('/api/academics/curriculum-map' + (ay ? '?ay=' + ay : ''));
  const sel = h('select', { 'aria-label': 'Academic year', onchange: (e) => { location.hash = '#/curriculum?ay=' + e.target.value; } },
    d.academic_years.map((y) => h('option', { value: y.id, selected: y.id === d.academic_year_id }, y.name)));
  const grid = h('div', { class: 'cmap', style: { gridTemplateColumns: `110px repeat(${d.subjects.length}, minmax(170px, 1fr))` } });
  grid.appendChild(h('div', {}));
  d.subjects.forEach((s) => grid.appendChild(h('div', { class: 'hdr' }, s)));
  for (const y of d.years) {
    grid.appendChild(h('div', { class: 'hdr' }, y));
    for (const s of d.subjects) {
      const m = d.maps.find((x) => x.year_level === y && x.subject === s);
      grid.appendChild(h('div', { class: 'cell' }, m ? m.units.map((u) => h('a', { class: 'unit ' + u.status, href: `#/curriculum/unit/${u.id}` },
        h('div', { style: { fontWeight: 600, fontSize: '12.5px' } }, u.title), h('div', { class: 'small muted' }, `${u.term || ''} · ${u.outcomes} outcomes · ${u.lessons} lessons · ${u.assessments} assessments`))) : h('span', { class: 'muted small' }, '—')));
    }
  }
  mount(c, pageHead('Curriculum map', 'Scope and sequence across year levels and subjects. Open a unit to plan with backward design, UDL and Gagné.',
    [sel, can('agent.academic') ? h('a', { class: 'btn', href: '#/terminal?cmd=' + encodeURIComponent('/academics gaps') }, icon('target'), 'Gap analysis') : null]),
  h('div', { class: 'legend', style: { marginBottom: '10px' } }, h('span', {}, h('i', { style: { background: 'var(--accent)' } }), 'In progress'), h('span', {}, h('i', { style: { background: 'var(--amber)' } }), 'Draft'), h('span', {}, h('i', { style: { background: 'var(--ink)' } }), 'Completed')),
  d.maps.length ? card(null, grid) : card(null, empty('No curriculum maps visible to you for this year.')));
}

export async function unitPlanner(c, id) {
  const d = await get(`/api/academics/units/${id}`);
  const u = d.unit;
  const staff = !state.session.user.roles.every((r) => ['student', 'parent'].includes(r));
  const reviewBox = h('div', {});
  const reviewBtn = can('agent.lxd') ? h('button', { class: 'btn primary', onclick: async () => {
    mount(reviewBox, card(null, empty('LXD agent reviewing…')));
    try { const r = await post('/api/agents/lxd/run', { tool: 'review_unit', args: { unit: u.id } }); mount(reviewBox, card(h('div', { class: 'row' }, icon('bot'), h('h3', {}, r.title), h('span', { class: 'badge violet' }, 'rule-based')), h('div', { class: 'stack' }, renderBlocks(r.blocks)))); }
    catch (e) { mount(reviewBox, h('div', { class: 'alert err' }, e.message)); }
  } }, icon('bot'), 'LXD-01 audit (preview)') : null;
  const testBtn = can('lxd.test') ? h('a', { class: 'btn', href: `#/lxd?unit=${u.id}` }, icon('target'), 'Controlled test run') : null;
  const genBtn = can('agent.lxd') && can('academics.plan') ? h('button', { class: 'btn', onclick: async () => {
    const r = await post('/api/agents/lxd/run', { tool: 'generate_lesson_plan', args: { unit: u.id } });
    modal(r.title, h('div', { class: 'stack' }, renderBlocks(r.blocks)), [{ label: 'Close', onClick: (x) => x() }, { label: 'Save as draft lesson', cls: 'primary', onClick: async (x) => {
      const s = await post('/api/agents/lxd/run', { tool: 'generate_lesson_plan', args: { unit: u.id, save: 'true' } }); x(); toast('Draft lesson saved', 'ok');
      const link = s.blocks.find((b) => b.type === 'link'); if (link) location.hash = link.href;
    } }]);
  } }, icon('spark'), 'Draft a lesson (LXD)') : null;

  const outcomeName = (oid) => { const i = d.outcomes.findIndex((o) => o.id === oid); return i >= 0 ? `LO${i + 1}` : '?'; };
  const alignment = h('div', { class: 'table-wrap align' }, h('table', {},
    h('thead', {}, h('tr', {}, h('th', {}, 'Outcome'), h('th', {}, 'Bloom'), h('th', {}, 'Standard'), d.lessons.map((l, i) => h('th', { title: l.title }, `L${i + 1}`)), d.assessments.map((a, i) => h('th', { title: a.title }, a.assessment_type === 'summative' ? `S${i + 1}` : `F${i + 1}`)))),
    h('tbody', {}, d.outcomes.map((o, oi) => h('tr', {}, h('td', {}, h('b', {}, `LO${oi + 1} `), o.statement), h('td', {}, badge(o.bloom_level)), h('td', {}, o.standard_code || h('span', { class: 'badge red' }, 'none')),
      d.lessons.map((l) => { const y = d.lesson_outcomes.some((x) => x.lesson_id === l.id && x.outcome_id === o.id); return h('td', { class: y ? 'y' : '' }, y ? '●' : ''); }),
      d.assessments.map((a) => { const y = d.assessment_outcomes.some((x) => x.assessment_id === a.id && x.outcome_id === o.id); return h('td', { class: y ? 'y' : 'n' }, y ? '●' : '—'); }))))));

  const field = (label, v) => h('div', {}, h('h4', {}, label), h('p', { style: { whiteSpace: 'pre-wrap' } }, v || h('span', { class: 'muted' }, 'Not yet planned')));
  const linkBtn = (kind, ownerId, selected, options, label) => can('academics.plan') && staff ? h('button', { class: 'btn sm', onclick: () => {
    const boxes = options.map((o) => ({ o, el: h('input', { type: 'checkbox', checked: selected.includes(o.id) }) }));
    modal(label, h('div', { class: 'stack' }, boxes.map(({ o, el }) => h('label', { class: 'check' }, el, o.label))), [{ label: 'Cancel', onClick: (x) => x() }, { label: 'Save links', cls: 'primary', onClick: async (x) => {
      try { await post(`/api/academics/links/${kind}/${ownerId}`, { ids: boxes.filter((b) => b.el.checked).map((b) => b.o.id) }); x(); toast('Alignment updated', 'ok'); unitPlanner(c, id); } catch (e) { toast(e.message, 'err'); }
    } }]);
  } }, 'Align') : null;
  const outOpts = d.outcomes.map((o, i) => ({ id: o.id, label: `LO${i + 1} — ${o.statement}` }));

  mount(c, pageHead(u.title, `${d.map.subject} · ${d.map.year_level} · ${u.term_id__label || ''}`, [reviewBtn, testBtn, genBtn,
    staff && can('academics.plan') ? h('a', { class: 'btn', href: `#/r/units/${u.id}` }, icon('edit'), 'Edit unit') : null], h('a', { href: '#/curriculum' }, 'Curriculum map')),
  reviewBox,
  h('div', { class: 'grid g3', style: { marginTop: '12px' } },
    card('Stage 1 · Desired results', h('div', { class: 'stack' }, field('Central idea / inquiry question', u.inquiry_question), field('Enduring understanding', u.enduring_understanding),
      h('div', {}, h('h4', {}, 'Standards'), d.standards.length ? h('ul', {}, d.standards.map((s) => h('li', {}, h('b', {}, s.code), ' ', s.description))) : h('span', { class: 'badge red' }, 'No standards mapped'),
        linkBtn('unit_standards', u.id, d.standards.map((s) => s.id), d.available_standards.map((s) => ({ id: s.id, label: `${s.code} — ${s.description}` })), 'Map standards')))),
    card('Learners', h('div', { class: 'stack' }, field('Learner profile', u.learner_profile), field('Prior knowledge', u.prior_knowledge), field('Differentiation', u.differentiation))),
    card('Universal Design for Learning', h('div', { class: 'stack' }, field('Representation', u.udl_representation), field('Engagement', u.udl_engagement), field('Action & expression', u.udl_expression)))),
  card('Alignment matrix · outcomes × lessons × assessments', h('div', { class: 'stack' }, alignment,
    h('p', { class: 'small muted' }, '● aligned. A red dash means an outcome has no assessment evidence for that task — backward design expects every outcome to be assessed somewhere.'))),
  h('div', { class: 'grid g2', style: { marginTop: '16px' } },
    card(`Lessons (${d.lessons.length})`, staff ? table([{ label: '#', render: (l) => `L${d.lessons.indexOf(l) + 1}` }, { label: 'Lesson', render: (l) => h('a', { href: `#/r/lessons/${l.id}` }, l.title) }, { label: 'Date', render: (l) => fdate(l.planned_date) }, { label: 'Status', render: (l) => badge(l.status) },
      { label: '', render: (l) => linkBtn('lesson_outcomes', l.id, d.lesson_outcomes.filter((x) => x.lesson_id === l.id).map((x) => x.outcome_id), outOpts, 'Outcomes taught in this lesson') }], d.lessons) : empty('—'),
    staff && can('academics.plan') ? h('a', { class: 'hint', href: `#/r/lessons/new?unit_id=${u.id}` }, '+ Lesson') : null),
    card(`Assessments (${d.assessments.length})`, table([{ label: 'Assessment', key: 'title' }, { label: 'Type', render: (a) => badge(a.assessment_type) }, { label: 'Due', render: (a) => fdate(a.due_date) },
      { label: '', render: (a) => linkBtn('assessment_outcomes', a.id, d.assessment_outcomes.filter((x) => x.assessment_id === a.id).map((x) => x.outcome_id), outOpts, 'Outcomes evidenced by this assessment') }], d.assessments),
    staff && can('academics.plan') ? h('a', { class: 'hint', href: `#/r/assessments/new?unit_id=${u.id}` }, '+ Assessment') : null)),
  h('div', { class: 'grid g2', style: { marginTop: '16px' } },
    card('Feedback & reflection', h('div', { class: 'stack' }, field('Feedback strategy', u.feedback_strategy), field('Reflection & improvement', u.reflection))),
    card('Resources', d.resources.length ? h('ul', { class: 'list' }, d.resources.map((r) => h('li', {}, h('div', {}, r.url ? h('a', { href: r.url, target: '_blank', rel: 'noopener noreferrer' }, r.title) : r.title, h('div', { class: 'small muted' }, r.udl_tags || '')), badge(r.resource_type)))) : empty('No resources yet.'))));
}

// ---------------------------------------------------------------- gradebook
export async function gradebook(c, ta) {
  const cls = await get('/api/academics/classes');
  if (!ta) {
    mount(c, pageHead('Gradebook', 'Choose a class.'), cls.classes.length ? h('div', { class: 'grid g3' }, cls.classes.map((x) => h('a', { class: 'card', href: `#/gradebook/${x.id}` }, h('h3', {}, `${x.class} · ${x.subject}`), h('div', { class: 'muted small' }, x.teacher)))) : card(null, empty('You have no teaching assignments.')));
    return;
  }
  const d = await get(`/api/academics/gradebook/${ta}`);
  const tsel = h('select', { onchange: (e) => { location.hash = '#/gradebook/' + e.target.value; } }, cls.classes.map((x) => h('option', { value: x.id, selected: String(x.id) === String(ta) }, `${x.class} · ${x.subject}`)));
  const gmap = {}; d.grades.forEach((g) => { gmap[`${g.assessment_id}:${g.student_id}`] = g; });
  const body = h('div', {});
  let active = d.assessments.find((a) => a.status !== 'planned') || d.assessments[0];
  const asel = h('select', { onchange: (e) => { active = d.assessments.find((a) => String(a.id) === e.target.value); renderEntry(); } }, d.assessments.map((a) => h('option', { value: a.id, selected: a === active }, `${a.title} (${a.assessment_type}, /${a.max_score})`)));
  const overview = h('div', { class: 'table-wrap gb' }, h('table', {}, h('thead', {}, h('tr', {}, h('th', {}, 'Student'), d.assessments.map((a) => h('th', { class: 'num', title: a.title }, `${a.assessment_type[0].toUpperCase()}: ${a.title.split('—')[0].slice(0, 16)}`)))),
    h('tbody', {}, d.students.map((s) => h('tr', {}, h('td', {}, h('a', { href: `#/r/students/${s.id}` }, `${s.last_name}, ${s.first_name}`)),
      d.assessments.map((a) => { const g = gmap[`${a.id}:${s.id}`]; return h('td', { class: 'num' }, g ? `${g.score}${g.released ? '' : '*'}` : '—'); }))))));
  function renderEntry() {
    if (!active) { mount(body, empty('No assessments for this class yet.')); return; }
    const inputs = d.students.map((s) => {
      const g = gmap[`${active.id}:${s.id}`] || {};
      return { s, score: h('input', { type: 'number', step: 'any', min: 0, max: active.max_score, value: g.score ?? '', 'aria-label': `Score for ${s.first_name}` }),
        fb: h('input', { value: g.feedback || '', placeholder: 'Feedback (what went well / next step)', style: { width: '100%' } }) };
    });
    const save = async (release) => {
      if (release && !await confirmDialog('Release results', 'Released scores and feedback become visible to students and families.')) return;
      try { const r = await post('/api/academics/grades', { assessment_id: active.id, teaching_assignment_id: parseInt(ta, 10), release, entries: inputs.map((i) => ({ student_id: i.s.id, score: i.score.value, feedback: i.fb.value })) });
        toast(`Saved ${r.saved} grade(s)${release ? ' and released' : ''}`, 'ok'); gradebook(c, ta); } catch (e) { toast(e.message, 'err'); }
    };
    mount(body, card(h('div', { class: 'row' }, h('h3', {}, 'Enter scores'), asel), h('div', { class: 'stack' },
      table([{ label: 'Student', render: (i) => `${i.s.last_name}, ${i.s.first_name}` }, { label: `Score /${active.max_score}`, render: (i) => i.score }, { label: 'Feedback', render: (i) => i.fb }], inputs),
      h('div', { class: 'btn-row' }, h('button', { class: 'btn', onclick: () => save(false) }, 'Save (unreleased)'), h('button', { class: 'btn primary', onclick: () => save(true) }, 'Save & release'),
        can('agent.teacher') ? h('a', { class: 'btn ghost', href: '#/terminal?cmd=' + encodeURIComponent('/teacher feedback score=14 max=20') }, icon('bot'), 'Feedback drafts') : null))));
  }
  mount(c, pageHead(`Gradebook · ${d.teaching_assignment.class} ${d.teaching_assignment.subject}`, `Current term: ${d.term ? d.term.name : '—'} · * = not yet released`, [tsel]),
    h('div', { class: 'stack' }, body, card('Overview', overview)));
  renderEntry();
}

// ---------------------------------------------------------------- attendance
export async function attendance(c, classId) {
  const cls = await get('/api/academics/classes');
  const list = cls.attendance_classes;
  if (!classId) {
    mount(c, pageHead('Take attendance', 'Choose a class register.'), list.length ? h('div', { class: 'chips' }, list.map((x) => h('a', { class: 'chip', href: `#/attendance/${x.id}` }, x.name))) : card(null, empty('No class registers available to you.')));
    return;
  }
  const date = state.query.get('date') || new Date().toISOString().slice(0, 10);
  const d = await get(`/api/academics/attendance/${classId}?date=${date}`);
  const states = {};
  const rows = d.students.map((s) => {
    states[s.student_id] = s.status || 'present';
    const grp = h('div', { class: 'att-btns', role: 'radiogroup', 'aria-label': `Attendance for ${s.first_name}` });
    const note = h('input', { value: s.note || '', placeholder: 'Note', style: { width: '100%' } });
    const paint = () => grp.querySelectorAll('button').forEach((b) => b.classList.toggle('on', b.dataset.v === states[s.student_id]));
    ['present', 'late', 'absent', 'excused'].forEach((v) => grp.appendChild(h('button', { class: v, 'data-v': v, type: 'button', role: 'radio', onclick: () => { states[s.student_id] = v; paint(); } }, title(v))));
    paint();
    return { s, grp, note };
  });
  const dateIn = h('input', { type: 'date', value: date, max: new Date().toISOString().slice(0, 10), onchange: (e) => { location.hash = `#/attendance/${classId}?date=${e.target.value}`; } });
  mount(c, pageHead(`Attendance · ${d.class.name}`, d.students.some((s) => s.status) ? 'Register already recorded — you can update it.' : 'Not yet recorded for this date.',
    [dateIn, h('select', { onchange: (e) => { location.hash = '#/attendance/' + e.target.value; } }, list.map((x) => h('option', { value: x.id, selected: String(x.id) === String(classId) }, x.name)))]),
  card(null, h('div', { class: 'stack' }, table([{ label: 'Student', render: (r) => `${r.s.last_name}, ${r.s.first_name}` }, { label: 'Status', render: (r) => r.grp }, { label: 'Note', render: (r) => r.note }], rows),
    h('div', { class: 'btn-row' }, h('button', { class: 'btn primary', onclick: async () => {
      try { const r = await post(`/api/academics/attendance/${classId}`, { date, entries: rows.map((x) => ({ student_id: x.s.student_id, status: states[x.s.student_id], note: x.note.value })) }); toast(`Saved ${r.saved} records`, 'ok'); }
      catch (e) { toast(e.message, 'err'); }
    } }, icon('check'), 'Save register'), h('span', { class: 'small muted' }, 'Patterns of absence are flagged by the Student Affairs agent for human review.')))));
}

// ---------------------------------------------------------------- timetable
function weekGrid(d) {
  const days = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri'];
  const grid = h('div', { class: 'tt' }, h('div', {}), days.map((x) => h('div', { class: 'h' }, x)));
  const periods = [...new Set(d.periods.map((p) => p.period_no))];
  for (const pn of periods) {
    const p0 = d.periods.find((p) => p.period_no === pn);
    grid.appendChild(h('div', { class: 'time' }, `P${pn}`, h('br'), `${p0.start_time}–${p0.end_time}`));
    for (let day = 1; day <= 5; day++) {
      const per = d.periods.find((p) => p.period_no === pn && p.day_of_week === day);
      const es = d.entries.filter((e) => e.period_id === per.id);
      grid.appendChild(h('div', { class: 'slot' + (es.length ? ' filled' : '') }, es.map((e) => h('div', {}, h('b', {}, e.subject), `${e.class} · ${e.teacher.split(' ').slice(-1)[0]} · ${e.room || ''}`))));
    }
  }
  return grid;
}

export async function timetable(c) {
  const q = state.query;
  const qs = new URLSearchParams();
  ['class_id', 'teacher_id', 'student_id'].forEach((k) => q.get(k) && qs.set(k, q.get(k)));
  const d = await get('/api/timetable?' + qs);
  const pickers = [];
  if (d.classes && d.classes.length) pickers.push(h('select', { onchange: (e) => { location.hash = '#/timetable?class_id=' + e.target.value; } }, h('option', { value: '' }, 'Class…'), d.classes.map((x) => h('option', { value: x.id, selected: q.get('class_id') === String(x.id) }, x.name))));
  if (d.teachers && d.teachers.length) pickers.push(h('select', { onchange: (e) => { location.hash = '#/timetable?teacher_id=' + e.target.value; } }, h('option', { value: '' }, 'Teacher…'), d.teachers.map((x) => h('option', { value: x.id, selected: q.get('teacher_id') === String(x.id) }, x.name))));
  mount(c, pageHead('Timetable', d.label, pickers), card(null, d.entries.length ? weekGrid(d) : empty('No timetable entries to show.')));
}

export async function timetableBuilder(c) {
  const conf = await get('/api/timetable/conflicts?status=published');
  const out = h('div', {});
  mount(c, pageHead('Timetable builder', 'The Timetabling agent generates a draft respecting teacher, class and room constraints, checks conflicts, and only publishes a conflict-free draft.',
    [h('button', { class: 'btn', onclick: async () => {
      mount(out, card(null, empty('Generating draft…')));
      try { const r = await post('/api/timetable/generate', { publish: false }); renderDraft(r); } catch (e) { mount(out, h('div', { class: 'alert err' }, e.message)); }
    } }, icon('bot'), 'Generate draft')]),
  h('div', { class: 'stats', style: { marginBottom: '16px' } }, h('div', { class: 'stat' }, h('div', { class: 'label' }, 'Published periods'), h('div', { class: 'value' }, conf.entries)),
    h('div', { class: 'stat' }, h('div', { class: 'label' }, 'Conflicts in live timetable'), h('div', { class: 'value' }, conf.conflicts.length))),
  out, card('Teacher load (published)', table([{ label: 'Teacher', key: 'teacher' }, { label: 'Periods', key: 'periods', num: true }, { label: 'Max', key: 'max_periods_per_week', num: true }], conf.loads)));
  async function renderDraft(r) {
    const d = await get('/api/timetable?status=draft&class_id=' + (state.query.get('class_id') || ''));
    mount(out, card(`Draft · ${r.placed} periods placed`, h('div', { class: 'stack' },
      r.conflicts.length ? h('div', { class: 'alert warn' }, `${r.conflicts.length} conflict(s) — resolve before publishing.`, h('ul', {}, r.conflicts.slice(0, 10).map((x) => h('li', {}, `${x.type}: ${x.detail}`)))) : h('div', { class: 'alert ok' }, 'No conflicts detected.'),
      h('div', { class: 'btn-row' }, h('button', { class: 'btn primary', disabled: !!r.conflicts.length, onclick: async () => {
        if (!await confirmDialog('Publish timetable', 'This replaces the live timetable for all students and staff.', { danger: true, label: 'Publish' })) return;
        try { await post('/api/timetable/generate', { publish: true, confirm: true }); toast('Timetable published', 'ok'); timetableBuilder(c); } catch (e) { toast(e.message, 'err'); }
      } }, 'Publish draft')),
      d.entries.length ? weekGrid(d) : h('p', { class: 'muted' }, 'Pick a class (?class_id=) to preview the draft grid.'))));
  }
}
