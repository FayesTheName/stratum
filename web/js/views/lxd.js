// LXD controlled release (LXD-IMTR-0.1-LOCKED): release hub, test-run workspace (OL-03 routes A/B/C), tester feedback, release-owner review.
import { get, post } from '../api.js';
import { badge, card, confirmDialog, empty, fdate, fdatetime, h, icon, modal, mount, pageHead, state, table, title, toast } from '../ui.js';

const RES = { PASS: 'green', COVERED: 'green', KEEP: 'green', match: 'green', PARTIAL: 'amber', REFINE: 'amber', VERIFY: 'blue', ADD: 'violet', 'N/A': '', FAIL: 'red', UNREPRESENTED: 'red', REMOVE: 'red', mismatch: 'red', missing: 'red',
  BLOCKER: 'red', MAJOR: 'red', MODERATE: 'amber', MINOR: 'blue', IDEA: '', PENDING: 'amber', EVIDENCE_AVAILABLE: 'green' };
const pill = (v) => h('span', { class: 'badge ' + (RES[v] || '') }, v || '—');
const lockBanner = () => h('div', { class: 'alert warn', style: { marginBottom: '14px' } }, h('b', {}, 'LOCKED release. '),
  'Stratum applies LXD-00 v0.1, LXD-01 v1.0 and OL-03 v0.5.2 as issued. It cannot edit, fork or re-issue the architecture. Test outputs are test samples; feedback is advisory and does not authorise changes.');

export async function lxdHub(c) {
  const [rel, runs] = await Promise.all([get('/api/lxd/release'), get('/api/lxd/runs')]);
  const units = await get('/api/r/units?per_page=500').catch(() => ({ rows: [] }));
  const preUnit = state.query.get('unit');
  const unitSel = h('select', { 'aria-label': 'Unit to test' }, units.rows.map((u) => h('option', { value: u.id, selected: String(u.id) === preUnit }, `${u._label} · ${u.curriculum_map_id__label || ''}`)));
  const routeSel = h('select', { 'aria-label': 'Route' }, Object.entries(rel.routes).map(([k, r]) => h('option', { value: k }, `Route ${k} — ${r.name}`)));
  const stageHint = h('div', { class: 'small muted' });
  const showStages = () => { stageHint.textContent = rel.routes[routeSel.value].stages.join(' › '); };
  routeSel.addEventListener('change', showStages); showStages();

  const owner = rel.can_manage ? ownerPanel(rel, c) : null;
  mount(c, pageHead('LXD controlled manual test', `${rel.title} · kit ${rel.kit_version} · issued ${fdate(rel.issued_on)}`, [h('a', { class: 'btn', href: '#/lxd/feedback' }, icon('pen'), 'Feedback')]),
    lockBanner(),
    !rel.distribution_ready ? h('div', { class: 'alert info', style: { marginBottom: '14px' } }, 'Before distribution the release owner must set one feedback destination and a testing window. Stratum does not create an inbox, survey or shared folder.') : null,
    h('div', { class: 'grid g2' },
      card('Release', h('div', { class: 'stack' },
        table([{ label: 'Baseline', key: 'k' }, { label: 'Version', key: 'v' }], Object.entries(rel.baselines).map(([k, v]) => ({ k, v }))),
        h('dl', { class: 'kv' }, h('dt', {}, 'Release owner'), h('dd', {}, rel.release_owner || 'Not assigned'), h('dt', {}, 'Feedback destination'), h('dd', {}, rel.feedback_destination || h('span', { class: 'badge amber' }, 'not set')),
          h('dt', {}, 'Testing window'), h('dd', {}, rel.window_start || rel.window_end ? `${rel.window_start || '?'} → ${rel.window_end || '?'}` : h('span', { class: 'badge amber' }, 'not set'))))),
      card('Start a test run', h('div', { class: 'stack' },
        h('p', { class: 'small muted' }, 'Route A (audit an existing resource) is the recommended first test. Apply the workflow to a real resource from your own practice.'),
        h('label', { class: 'field' }, 'Unit / resource', unitSel), h('label', { class: 'field' }, 'Route', routeSel), stageHint,
        h('div', { class: 'btn-row' }, h('button', { class: 'btn primary', onclick: async () => {
          try { const r = await post('/api/lxd/runs', { unit_id: parseInt(unitSel.value, 10), route: routeSel.value }); location.hash = `#/lxd/runs/${r.id}`; } catch (e) { toast(e.message, 'err'); }
        } }, icon('target'), 'Start test run'))))),
    h('div', { style: { height: '16px' } }),
    card(rel.can_manage ? 'All test runs' : 'My test runs', table([{ label: 'Test ID', key: 'test_id' }, { label: 'Unit', key: 'unit_title' }, { label: 'Route', key: 'route' },
      { label: 'Tester', key: 'tester' }, { label: 'Status', render: (r) => badge(r.status) }, { label: 'Classroom follow-up', render: (r) => pill(r.classroom_followup) },
      { label: 'Feedback', render: (r) => r.has_feedback ? '✓' : '—' }, { label: 'Started', render: (r) => fdatetime(r.created_at) }], runs.runs,
    { onRow: (r) => { location.hash = `#/lxd/runs/${r.id}`; }, emptyText: 'No test runs yet.' })),
    owner ? h('div', { style: { height: '16px' } }) : null, owner);
}

function ownerPanel(rel, c) {
  const dest = h('input', { value: rel.feedback_destination || '', placeholder: 'e.g. Stratum LXD feedback queue, or an address supplied by the release coordinator' });
  const ws = h('input', { type: 'date', value: rel.window_start || '' }); const we = h('input', { type: 'date', value: rel.window_end || '' });
  const notes = h('textarea', {}, rel.notes || '');
  const verifyOut = h('div', {});
  return card('Release owner', h('div', { class: 'stack' },
    h('p', { class: 'small muted' }, 'Only distribution settings can be set here. Architecture identifiers are fixed by the release.'),
    h('div', { class: 'form-grid' }, h('label', { class: 'field wide' }, 'Feedback destination', dest), h('label', { class: 'field' }, 'Window start', ws), h('label', { class: 'field' }, 'Window end (deadline)', we),
      h('label', { class: 'field wide' }, 'Notes', notes)),
    h('div', { class: 'btn-row' },
      h('button', { class: 'btn primary', onclick: async () => { try { await post('/api/lxd/release', { feedback_destination: dest.value, window_start: ws.value, window_end: we.value, notes: notes.value }); toast('Distribution settings saved', 'ok'); lxdHub(c); } catch (e) { toast(e.message, 'err'); } } }, 'Save settings'),
      !rel.release_owner ? h('button', { class: 'btn', onclick: async () => { await post('/api/lxd/release', { claim_ownership: true }); lxdHub(c); } }, 'Record me as release owner') : null),
    h('h4', {}, 'Kit integrity (SHA-256)'),
    table([{ label: 'File', key: 'filename' }, { label: 'Purpose', key: 'purpose' }, { label: 'Issued hash', render: (f) => h('code', { title: f.sha256 }, f.sha256.slice(0, 16) + '…') },
      { label: 'Last check', render: (f) => f.last_verified_result ? [pill(f.last_verified_result), ' ', h('span', { class: 'small muted' }, fdatetime(f.last_verified_at))] : 'not verified' }], rel.files),
    h('div', { class: 'btn-row' }, h('button', { class: 'btn', onclick: async () => {
      try { const r = await post('/api/lxd/release/verify'); toast(r.all_match ? 'All kit files match the issued checksums' : 'Some files do not match', r.all_match ? 'ok' : 'err'); lxdHub(c); }
      catch (e) { mount(verifyOut, h('div', { class: 'alert info' }, e.message)); }
    } }, icon('shield'), 'Verify local kit files'), h('span', { class: 'small muted' }, rel.kit_dir_configured ? 'Kit folder configured on the server.' : 'Set SOS_LXD_KIT_DIR on the server to enable verification.')),
    verifyOut, h('p', { class: 'small muted' }, 'A checksum match shows a file is the issued copy; it does not prevent copying or derivatives. The official manual stays with the release owner — Stratum does not store or redistribute it.')));
}

export async function lxdRun(c, id) {
  const [run, rel] = await Promise.all([get(`/api/lxd/runs/${id}`), get('/api/lxd/release')]);
  const r = run.result;
  const mine = run.tester_user_id === state.session.user.id;
  const editable = mine && run.status === 'in_progress';
  const sec = (t, body, extra) => card(t, body, extra);

  const moduleRows = Object.entries(r.modules).map(([code, m]) => {
    const stateSel = h('select', { disabled: !editable, 'aria-label': `${m.name} state` }, ['AUTO', 'ON', 'OFF'].map((s) => h('option', { value: s, selected: (m.source === 'MANUAL' ? m.state : 'AUTO') === s }, s)));
    const intens = h('select', { disabled: !editable, 'aria-label': `${m.name} intensity` }, ['LIGHT', 'STANDARD', 'ADVANCED'].map((s) => h('option', { value: s, selected: m.intensity === s }, s)));
    const reason = h('input', { disabled: !editable, value: m.source === 'MANUAL' ? m.reason : '', placeholder: 'Reason (required for ON/OFF)', style: { width: '100%' } });
    const save = editable ? h('button', { class: 'btn sm', onclick: async () => {
      try { await post(`/api/lxd/runs/${id}/override`, { module: code, state: stateSel.value, reason: reason.value, intensity: stateSel.value === 'ON' ? intens.value : null }); toast('Configuration updated; checks re-run', 'ok'); lxdRun(c, id); }
      catch (e) { toast(e.message, 'err'); }
    } }, 'Apply') : null;
    return { code, m, stateSel, intens, reason, save };
  });

  const feedback = run.feedback ? sec('Tester feedback (submitted)', h('div', { class: 'stack' }, h('div', { class: 'alert info' }, rel.feedback_header),
    h('dl', { class: 'kv' }, ...[['Test ID', run.feedback.test_id], ['Date', run.feedback.form_date], ['Resource / workflow tested', run.feedback.resource_tested], ['Role', run.feedback.role_label || '—'],
      ['1 · What problem did you notice?', run.feedback.q1_problem], ['2 · Where did it happen?', run.feedback.q2_where], ['3 · Why does it matter?', run.feedback.q3_why],
      ['4 · What would you suggest to improve it?', run.feedback.q4_suggestion], ['5 · What needs further development?', run.feedback.q5_development],
      ['Review status', run.feedback.status + (run.feedback.review_outcome ? ' · ' + title(run.feedback.review_outcome) : '')]].map(([k, v]) => [h('dt', {}, k), h('dd', {}, v)]))))
    : mine ? feedbackForm(run, rel, c) : null;

  mount(c, pageHead(`${run.test_id} · ${run.unit_title}`, `Route ${r.route} — ${r.route_name} · tester ${run.tester} · ${fdatetime(run.created_at)}`,
    [badge(run.status), editable ? h('button', { class: 'btn', onclick: async () => { if (await confirmDialog('Complete test run', 'Configuration will be frozen. You can still submit the feedback form.')) { await post(`/api/lxd/runs/${id}/complete`); lxdRun(c, id); } } }, 'Complete run') : null,
      h('a', { class: 'btn', href: `#/curriculum/unit/${run.unit_id}` }, 'Open unit')], h('a', { href: '#/lxd' }, 'LXD test release')),
  h('div', { class: 'alert warn', style: { marginBottom: '14px' } }, h('b', {}, r.label), ' Generated ', r.generated_at, '.'),
  h('div', { class: 'stack' },
    h('div', { class: 'stack' },
      sec(`Route ${r.route} stages`, h('ol', { class: 'timeline' }, r.stages.map((s, i) => h('li', { class: s.manual ? 'pending' : 'completed' }, h('span', { class: 'node' }, s.manual ? i + 1 : '✓'),
        h('div', { class: 'step-card' }, h('b', {}, s.stage), s.manual ? h('span', { class: 'badge', style: { marginLeft: '6px' } }, 'manual') : null, h('div', { class: 'small muted' }, s.note)))))),
      sec('Core Kernel', table([{ label: 'Component', render: (x) => title(x[0]).replace('Feasibility validity safety', 'Feasibility / Validity / Safety') }, { label: '', render: (x) => x[1] ? pill('PASS') : pill('FAIL') }], Object.entries(r.kernel))),
      sec('Configuration — AUTO suggests, the designer decides', h('div', { class: 'stack' },
        r.pending_module_decisions.length && editable ? h('div', { class: 'alert info' }, `AUTO suggests activating: ${r.pending_module_decisions.map((m) => r.modules[m].name).join(', ')}. Nothing is activated until you decide. `,
          h('button', { class: 'btn sm primary', onclick: async () => { try { await post(`/api/lxd/runs/${id}/accept-auto`); lxdRun(c, id); } catch (e) { toast(e.message, 'err'); } } }, 'Accept all suggestions (recorded with AUTO reasons)')) : null,
        table([{ label: 'Module', render: (x) => h('div', {}, h('b', {}, x.m.name), h('div', { class: 'small muted' }, x.code)) },
          { label: 'AUTO', render: (x) => h('div', {}, pill(x.m.auto), h('div', { class: 'small muted' }, x.m.auto_reason)) },
          { label: 'Effective', render: (x) => h('div', {}, pill(x.m.state), x.m.state === 'ON' ? h('div', { class: 'small' }, x.m.intensity) : null, h('div', { class: 'small muted' }, x.m.source)) },
          { label: 'Decision', render: (x) => editable ? h('div', { class: 'stack', style: { gap: '4px', minWidth: '220px' } }, h('div', { class: 'row' }, x.stateSel, x.intens, x.save), x.reason) : (x.m.source === 'MANUAL' ? x.m.reason : '—') }], moduleRows))),
      sec('Dependency check', table([{ label: 'Module', key: 'name' }, { label: 'Result', render: (d) => pill(d.result) }, { label: 'Detail', key: 'detail' }], r.dependencies, { emptyText: 'No active modules — only the Core Kernel applies.' })),
      sec('Outcome coverage', table([{ label: 'Outcome (original wording)', key: 'outcome' }, { label: 'Learning', render: (x) => pill(x.learning) }, { label: 'Evidence', render: (x) => pill(x.evidence) },
        { label: 'Assessment', render: (x) => pill(x.assessment) }], r.coverage)),
      sec('Outcome → learner action → evidence → response', table([{ label: 'Outcome', key: 'outcome' }, { label: 'Learner action', render: (x) => x.action || pill('UNREPRESENTED') },
        { label: 'Evidence', render: (x) => x.evidence || pill('UNREPRESENTED') }, { label: 'Response', render: (x) => x.response || pill('UNREPRESENTED') }], r.chains)),
      sec('Decisions — KEEP / REFINE / ADD / REMOVE / VERIFY', table([{ label: 'Component', key: 'component' }, { label: 'Decision', render: (x) => pill(x.decision) }, { label: 'Note', key: 'note' }], r.decisions)),
      sec('Acceptance checks', table([{ label: 'Check', key: 'check' }, { label: 'Result', render: (x) => pill(x.result) }, { label: 'Reason', key: 'reason' }], r.acceptance)),
      sec('Findings', table([{ label: 'Priority', render: (f) => pill(f.priority) }, { label: 'Location', key: 'location' }, { label: 'Observed', key: 'observed' }, { label: 'Evidence', key: 'evidence' },
        { label: 'Impact', key: 'impact' }, { label: 'Type', key: 'type' }, { label: 'Proposed response', key: 'proposed_response' }], r.findings, { emptyText: 'No findings.' }),
      h('span', { class: 'hint' }, 'A possible architecture gap is not a confirmed defect until rules, modules, configuration and guidance are ruled out.')),
      r.changes.length ? sec('Changes since previous run (Route C)', table([{ label: 'Check', key: 'check' }, { label: 'Before', render: (x) => pill(x.before) }, { label: 'After', render: (x) => pill(x.after) }], r.changes)) : null,
      feedback),
    h('div', { class: 'grid g2' },
      sec('Deployment preview', h('dl', { class: 'kv', style: { gridTemplateColumns: '1fr' } },
        h('dt', {}, 'Architecture class'), h('dd', {}, pill(r.preview.class)), h('dt', {}, 'Scope'), h('dd', {}, r.scope),
        h('dt', {}, 'Primary capability (candidate)'), h('dd', {}, r.primary_capability ? `${r.primary_capability.action} + ${r.primary_capability.quality} + ${r.primary_capability.context}` : '—', h('div', { class: 'small muted' }, r.primary_capability ? r.primary_capability.status : '')),
        h('dt', {}, 'Active modules'), h('dd', {}, r.preview.active_modules.join(', ') || 'Core Kernel only'),
        h('dt', {}, 'AUTO suggestions awaiting your decision'), h('dd', {}, (r.preview.awaiting_decision || []).join(', ') || '—'),
        h('dt', {}, 'Considered and switched OFF'), h('dd', {}, r.preview.considered_rejected.join(', ') || '—'),
        h('dt', {}, 'Unresolved risks'), h('dd', {}, r.preview.unresolved_risks.length ? h('ul', {}, r.preview.unresolved_risks.map((x) => h('li', {}, x))) : '—'))),
      sec('Validation', table([{ label: 'Check', key: 'check' }, { label: '', render: (x) => pill(x.result) }], r.validation)),
      sec('Quality integrity', table([{ label: 'Check', key: 'check' }, { label: '', render: (x) => pill(x.result) }, { label: 'Detail', key: 'detail' }], r.quality_integrity)),
      sec('Observed learner evidence (kept separate)', h('div', { class: 'stack' }, pill(r.observed.status),
        h('dl', { class: 'kv', style: { gridTemplateColumns: '1fr 1fr' } }, h('dt', {}, 'Delivered lessons'), h('dd', {}, String(r.observed.delivered_lessons)), h('dt', {}, 'Released results'), h('dd', {}, String(r.observed.released_grades)),
          h('dt', {}, 'Average %'), h('dd', {}, r.observed.average_pct ?? '—')), h('p', { class: 'small muted' }, r.observed.note))),
      sec('Final Design Contract (draft)', h('pre', { class: 'draft-box' }, r.contract)),
      sec('Intake', h('dl', { class: 'kv', style: { gridTemplateColumns: '1fr' } }, Object.entries(r.intake).map(([k, v]) => [h('dt', {}, title(k)), h('dd', {}, String(v))]))))));
}

function feedbackForm(run, rel, c) {
  const q = (n, label) => ({ n, label, el: h('textarea', { placeholder: 'In your own words' }) });
  const qs = [q('q1_problem', '1 · What problem did you notice?'), q('q2_where', '2 · Where did it happen?'), q('q3_why', '3 · Why does it matter?'),
    q('q4_suggestion', '4 · What would you suggest to improve it?'), q('q5_development', '5 · What needs further development?')];
  const role = h('input', { placeholder: 'Optional, e.g. Year 8 science teacher' });
  const att = h('textarea', { placeholder: 'Optional: describe an anonymised attachment (no learner names)' });
  const err = h('div', { class: 'alert err', hidden: true });
  return card('Feedback form v0.2 — one per test run', h('form', { class: 'stack', onsubmit: async (e) => {
    e.preventDefault(); err.hidden = true;
    try {
      const body = { role_label: role.value, attachment_note: att.value }; qs.forEach((x) => { body[x.n] = x.el.value; });
      await post(`/api/lxd/runs/${run.id}/feedback`, body); toast('Feedback submitted to the release owner', 'ok'); lxdRun(c, run.id);
    } catch (ex) { err.textContent = ex.message; err.hidden = false; }
  } },
  h('div', { class: 'alert info' }, h('b', {}, rel.feedback_header)),
  h('p', { class: 'small muted' }, `Test ID ${run.test_id} · resource ${run.unit_title}. Observations before suggestions. Don't include identifiable learner information. Feedback goes to: ${rel.feedback_destination || 'destination not yet set by the release owner'}${rel.window_end ? ' · deadline ' + rel.window_end : ''}.`),
  err, h('label', { class: 'field' }, 'Role (optional)', role), qs.map((x) => h('label', { class: 'field' }, x.label, x.el)), h('label', { class: 'field' }, 'Attachment note', att),
  h('div', { class: 'btn-row' }, h('button', { class: 'btn primary' }, 'Submit feedback'))));
}

export async function lxdFeedback(c) {
  const d = await get('/api/lxd/feedback');
  mount(c, pageHead('LXD test feedback', d.can_manage ? 'Release-owner review queue. Review in order: source defect → operator error → configuration → existing rule → only then a repeated structural gap.' : 'Your submitted feedback forms.',
    d.can_manage ? [h('a', { class: 'btn', href: '/api/lxd/feedback/export.csv' }, icon('download'), 'Export CSV')] : null, h('a', { href: '#/lxd' }, 'LXD test release')),
  lockBanner(),
  d.feedback.length ? h('div', { class: 'stack' }, d.feedback.map((f) => card(h('div', { class: 'row' }, h('h3', {}, f.test_id), badge(f.status), f.review_outcome ? h('span', { class: 'badge blue' }, title(f.review_outcome)) : null),
    h('div', { class: 'stack' }, h('div', { class: 'small muted' }, `${f.resource_tested} · ${f.form_date}${d.can_manage ? ' · ' + f.tester : ''}${f.role_label ? ' · ' + f.role_label : ''}`),
      h('dl', { class: 'kv' }, [['Problem', f.q1_problem], ['Where', f.q2_where], ['Why it matters', f.q3_why], ['Suggestion', f.q4_suggestion], ['Further development', f.q5_development]].map(([k, v]) => [h('dt', {}, k), h('dd', {}, v)])),
      f.owner_notes ? h('div', { class: 'alert info' }, h('b', {}, 'Owner notes: '), f.owner_notes) : null,
      d.can_manage ? reviewControls(f, d.review_order, c) : null),
    h('a', { class: 'hint', href: `#/lxd/runs/${f.test_run_id}` }, 'Open test run →')))) : card(null, empty('No feedback yet.')));
}

function reviewControls(f, order, c) {
  const sel = h('select', {}, order.map((o) => h('option', { value: o.key, selected: f.review_outcome === o.key }, o.label)));
  const st = h('select', {}, ['under_review', 'reviewed'].map((s) => h('option', { value: s, selected: f.status === s }, title(s))));
  const notes = h('textarea', { placeholder: 'Owner notes (required for a possible structural gap: show rules, modules, configuration and guidance were ruled out)' }, f.owner_notes || '');
  return h('div', { class: 'stack' }, h('div', { class: 'row' }, sel, st), notes,
    h('div', { class: 'btn-row' }, h('button', { class: 'btn primary sm', onclick: async () => {
      try { await post(`/api/lxd/feedback/${f.id}/review`, { review_outcome: sel.value, owner_notes: notes.value, status: st.value }); toast('Review recorded (no architecture change is made by Stratum)', 'ok'); lxdFeedback(c); }
      catch (e) { toast(e.message, 'err'); }
    } }, 'Record review')));
}
