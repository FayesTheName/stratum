// AI agent directory, agent console, student learning assistant, and the command terminal.
import { get, post } from '../api.js';
import { badge, card, empty, fdatetime, h, icon, mount, pageHead, renderBlocks, state, table, title } from '../ui.js';

const IMPL = { rule_based: ['green', 'Rule-based · operational'], rule_based_llm_optional: ['blue', 'Rule-based · AI optional'], llm_required: ['amber', 'Needs AI provider'] };

export async function agents(c) {
  const d = await get('/api/agents');
  mount(c, pageHead('AI agents', 'Fourteen departmental agents with explicit scope, tools, escalation rules and human-approval requirements. Every tool call runs with your permissions and is logged.'),
    h('div', { class: 'alert ' + (d.ai.status === 'configured' ? 'ok' : 'info'), style: { marginBottom: '16px' } }, h('b', {}, 'AI provider: '), d.ai.detail),
    h('div', { class: 'grid g3' }, d.agents.map((a) => h('a', { class: 'card agent-card', href: `#/agents/${a.key}`, style: { color: 'inherit', textDecoration: 'none', opacity: a.can_use ? 1 : .62 } },
      h('div', { class: 'row', style: { justifyContent: 'space-between' } }, h('span', { class: 'code' }, a.code), h('span', { class: 'badge impl ' + IMPL[a.implementation][0] }, IMPL[a.implementation][1])),
      h('h3', {}, a.name), h('p', { class: 'small muted' }, a.purpose),
      h('div', { class: 'row small' }, h('span', {}, `${a.tools_detail.length} tools`), h('span', { class: 'muted' }, `· ${a.stats.tasks_7d} runs (7d) · ${a.stats.handovers} handovers`),
        a.can_use ? h('span', { class: 'badge green' }, 'Available to you') : h('span', { class: 'badge' }, 'Not in your role'))))));
}

export async function agentDetail(c, key) {
  const a = await get(`/api/agents/${key}`);
  const out = h('div', {});
  const ask = h('input', { placeholder: `Ask the ${a.name.replace(' Agent', '')} agent…`, style: { flex: 1 } });
  const runTool = async (tool, args = {}) => {
    mount(out, card(null, empty('Running…')));
    try { const r = await post(`/api/agents/${key}/run`, { tool, args }); show(r); } catch (e) { mount(out, h('div', { class: 'alert err' }, e.message)); }
  };
  const show = (r) => mount(out, card(h('div', { class: 'row' }, icon('bot'), h('h3', {}, r.title), r.kind ? h('span', { class: 'kind ' + r.kind }, r.kind) : null), h('div', { class: 'stack' }, renderBlocks(r.blocks),
    r.engine ? h('div', { class: 'small muted' }, 'Engine: ' + r.engine) : null)));
  const sec = (t, items) => h('div', {}, h('h4', { style: { margin: '10px 0 4px' } }, t), Array.isArray(items) ? (items.length ? h('ul', {}, items.map((x) => h('li', {}, x))) : h('p', { class: 'muted' }, '—')) : h('p', {}, items));
  mount(c, pageHead(a.name, a.purpose, [h('span', { class: 'badge ' + IMPL[a.implementation][0] }, IMPL[a.implementation][1]), a.dashboard ? h('a', { class: 'btn', href: a.dashboard }, 'Dashboard') : null], h('span', {}, h('a', { href: '#/agents' }, 'Agents'), ' / ', a.code)),
    h('div', { class: 'grid', style: { gridTemplateColumns: 'minmax(0,1.4fr) minmax(0,1fr)' } },
      h('div', { class: 'stack' },
        a.can_use ? card('Tools', h('div', { class: 'stack' }, a.tools_detail.map((t) => h('div', { class: 'row', style: { justifyContent: 'space-between', borderBottom: '1px solid var(--border)', paddingBottom: '8px' } },
          h('div', {}, h('b', {}, title(t.name)), ' ', h('span', { class: 'kind ' + t.kind }, t.kind), h('div', { class: 'small muted' }, t.desc, t.args ? h('code', { style: { marginLeft: '6px' } }, t.args) : null)),
          h('button', { class: 'btn sm', onclick: () => runTool(t.name) }, 'Run'))),
        h('form', { class: 'row', onsubmit: async (e) => { e.preventDefault(); mount(out, card(null, empty('Thinking…')));
          try { show(await post(`/api/agents/${key}/ask`, { question: ask.value })); } catch (ex) { mount(out, h('div', { class: 'alert err' }, ex.message)); } } }, ask, h('button', { class: 'btn primary' }, 'Ask')))) :
          h('div', { class: 'alert warn' }, 'Your role does not have access to this agent. The specification below is shown for transparency.'),
        out,
        card('Recent activity', table([{ label: 'When', render: (r) => fdatetime(r.created_at) }, { label: 'Tool', key: 'tool' }, { label: 'Status', render: (r) => badge(r.status) }, { label: 'Engine', key: 'engine' }, { label: 'Summary', key: 'output_summary' }], a.recent))),
      h('div', { class: 'stack' }, card('Specification', h('div', {}, sec('Data access', a.data), sec('Knowledge base', a.knowledge), sec('Workflows', a.workflows), sec('Escalation', a.escalation),
        sec('Human approval required for', a.approvals), sec('Limitations', a.limits), sec('Audit', 'Every tool run, denial and handover is written to the audit log and agent activity.'))),
      card('Inter-agent handovers', a.handovers.length ? h('ul', { class: 'list' }, a.handovers.map((m) => h('li', {}, h('span', {}, h('b', {}, m.from_agent), ' → ', h('b', {}, m.to_agent), h('div', { class: 'small muted' }, title(m.message_type))),
        m.workflow_instance_id ? h('a', { class: 'small', href: `#/workflows/${m.workflow_instance_id}` }, 'Workflow') : null))) : empty('No handovers yet.')))));
}

export async function assistant(c) {
  const chat = h('div', { class: 'chat', 'aria-live': 'polite' });
  const say = (who, nodes) => { chat.appendChild(h('div', { class: 'bubble ' + who }, nodes)); chat.scrollTop = chat.scrollHeight; };
  const input = h('input', { placeholder: 'Ask for a study plan, reflection prompts, or help practising…', style: { flex: 1 }, 'aria-label': 'Message the learning assistant' });
  const send = async (text) => {
    if (!text.trim()) return;
    say('me', text); input.value = '';
    try { const r = await post('/api/agents/student/ask', { question: text }); say('bot', [h('b', {}, r.title), ...renderBlocks(r.blocks)]); }
    catch (e) { say('bot', h('span', { class: 'down' }, e.message)); }
  };
  const quick = async (tool, label) => { say('me', label); try { const r = await post('/api/agents/student/run', { tool }); say('bot', [h('b', {}, r.title), ...renderBlocks(r.blocks)]); } catch (e) { say('bot', e.message); } };
  say('bot', [h('b', {}, 'Hi! I\'m your learning assistant.'), h('p', {}, 'I can show your progress, plan your study, and give reflection prompts. I won\'t do graded work for you — but I\'ll help you learn to do it yourself. If something is worrying you, tell me or a trusted adult.')]);
  mount(c, pageHead('Learning assistant', 'Student Learning Agent (AG-04) — sees only your own released results, tasks and resources.'),
    card(null, h('div', { class: 'stack' },
      h('div', { class: 'chips' }, h('button', { class: 'chip', onclick: () => quick('my_progress', 'How am I doing?') }, 'How am I doing?'), h('button', { class: 'chip', onclick: () => quick('study_plan', 'Plan my week') }, 'Plan my week'),
        h('button', { class: 'chip', onclick: () => quick('reflection_prompts', 'Help me reflect') }, 'Help me reflect'), h('button', { class: 'chip', onclick: () => send('practice forces') }, 'Practise forces')),
      chat, h('form', { class: 'row', onsubmit: (e) => { e.preventDefault(); send(input.value); } }, input, h('button', { class: 'btn primary' }, 'Send')))));
}

// ------------------------------------------------------------------ terminal
let termHistory = [];
export async function terminal(c) {
  const meta = await get('/api/terminal/commands');
  const hist = await get('/api/terminal/history');
  termHistory = hist.history.map((x) => x.input).filter((x) => !x.startsWith('['));
  let hIdx = -1;
  const out = h('div', { class: 'term-out', role: 'log', 'aria-label': 'Terminal output' });
  const input = h('input', { 'aria-label': 'Command', placeholder: 'Type a /command or ask in plain English…  (Tab to complete, ↑ for history)', autocomplete: 'off', spellcheck: 'false' });
  const ac = h('div', { class: 'ac', hidden: true });
  const agentSel = h('select', { 'aria-label': 'Route to agent' }, h('option', { value: '' }, 'Auto-route'), meta.agents.map((a) => h('option', { value: a.key }, a.name)));
  const log = h('ul', { class: 'list small' });
  const user = state.session.user;
  let acSel = 0, acItems = [];

  const entry = (text) => { const e = h('div', { class: 'entry' }, h('div', { class: 'prompt' }, h('span', { class: 'u' }, user.username), '@stratum $ ', h('span', { style: { color: '#fff' } }, text))); out.appendChild(e); out.scrollTop = out.scrollHeight; return e; };
  const addLog = (text, kind) => { log.prepend(h('li', {}, h('span', {}, text.slice(0, 48)), h('span', { class: 'kind ' + kind }, kind))); };
  const renderResult = (e, r) => {
    const res = h('div', { class: 'res' }, h('h3', {}, r.title, h('span', { class: 'kind ' + (r.kind || 'read') }, r.kind || 'read'), r.agent ? h('span', { class: 'small', style: { color: '#8b97b8' } }, 'agent: ' + r.agent) : null), ...renderBlocks(r.blocks));
    if (r.interpreted) e.appendChild(h('div', { class: 'interp' }, '↳ interpreted as ', h('code', {}, r.interpreted)));
    if (r.requires_confirmation) {
      const btns = h('div', { class: 'btn-row', style: { marginTop: '10px' } },
        h('button', { class: 'btn primary', onclick: async () => { btns.remove(); await confirm(r.confirmation_token, false); } }, 'Confirm & execute'),
        h('button', { class: 'btn', onclick: async () => { btns.remove(); await confirm(r.confirmation_token, true); } }, 'Cancel'),
        h('span', { class: 'small', style: { color: '#8b97b8' } }, 'Expires in 5 minutes'));
      res.appendChild(btns);
    }
    e.appendChild(res); out.scrollTop = out.scrollHeight;
  };
  const confirm = async (token, decline) => {
    const e = entry(decline ? '[cancel]' : '[confirm]');
    try { const r = await post('/api/terminal/confirm', { token, decline }); renderResult(e, r); addLog(r.title, r.kind || 'completed'); }
    catch (ex) { e.appendChild(h('div', { class: 'err' }, '✕ ' + ex.message)); addLog(ex.message, 'error'); }
  };
  const run = async (text) => {
    text = text.trim(); if (!text) return;
    if (text === 'clear' || text === '/clear') { out.replaceChildren(); return; }
    termHistory.unshift(text); hIdx = -1; ac.hidden = true;
    const e = entry(text);
    try {
      const r = await post('/api/terminal', { input: text, agent: agentSel.value || undefined });
      renderResult(e, r); addLog(text, r.requires_confirmation ? r.kind : (r.kind || 'read'));
    } catch (ex) { e.appendChild(h('div', { class: 'err' }, (ex.status === 403 ? '⛔ Permission denied: ' : '✕ ') + ex.message)); addLog(text, 'error'); }
  };
  const showAc = () => {
    const v = input.value.trim().toLowerCase();
    if (!v.startsWith('/')) { ac.hidden = true; return; }
    acItems = meta.commands.filter((x) => x.command.startsWith(v) || x.command.includes(v.slice(1))).slice(0, 12);
    acSel = 0;
    mount(ac, acItems.map((x, i) => h('div', { class: i === acSel ? 'sel' : '', onmousedown: (e) => { e.preventDefault(); input.value = x.command + ' '; ac.hidden = true; input.focus(); } }, x.command, h('span', {}, x.description))));
    ac.hidden = !acItems.length;
  };
  input.addEventListener('input', showAc);
  input.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') { e.preventDefault(); if (!ac.hidden && acItems.length && input.value.trim() !== acItems[acSel].command) { input.value = acItems[acSel].command + ' '; ac.hidden = true; return; } const t = input.value; input.value = ''; run(t); }
    else if (e.key === 'Tab') { e.preventDefault(); if (acItems.length) { input.value = acItems[acSel].command + ' '; ac.hidden = true; } }
    else if (e.key === 'ArrowUp') { e.preventDefault(); if (!ac.hidden) { acSel = Math.max(0, acSel - 1); showSel(); } else if (termHistory.length) { hIdx = Math.min(termHistory.length - 1, hIdx + 1); input.value = termHistory[hIdx]; } }
    else if (e.key === 'ArrowDown') { e.preventDefault(); if (!ac.hidden) { acSel = Math.min(acItems.length - 1, acSel + 1); showSel(); } else { hIdx = Math.max(-1, hIdx - 1); input.value = hIdx >= 0 ? termHistory[hIdx] : ''; } }
    else if (e.key === 'Escape') ac.hidden = true;
  });
  const showSel = () => [...ac.children].forEach((d, i) => d.classList.toggle('sel', i === acSel));
  const suggestions = ['Show me all pending admissions applications.', 'Which teachers have incomplete lesson plans this week?', 'Generate a report of Year 8 attendance.',
    'Show all procurement requests awaiting finance approval.', 'Prepare the payroll preview for this month.', 'Find students whose academic performance has declined across two reporting periods.',
    "Compare this year's enrollment with last year's.", 'Ask the LXD agent to review the alignment of the Year 7 science unit.', 'Create a staffing request for an additional science teacher.', '/tasks', '/school dashboard', '/help'];
  mount(c, pageHead('Command terminal', 'Structured commands or natural language → validated, permission-checked, routed to the right agent. Workflow-initiating and approval actions always require confirmation. Every command is logged.'),
    h('div', { class: 'term' },
      h('div', { class: 'term-main' },
        h('div', { class: 'term-bar' }, icon('terminal'), h('span', {}, `stratum · ${user.roles.join(', ')}`), h('span', { style: { flex: 1 } }), 'Route to', agentSel),
        out, h('div', { class: 'term-in' }, ac, input, h('button', { class: 'btn primary', onclick: () => { const t = input.value; input.value = ''; run(t); } }, 'Run'))),
      h('div', { class: 'term-side' },
        card('Try', h('div', { class: 'chips' }, suggestions.map((s) => h('button', { class: 'chip', onclick: () => run(s) }, s.length > 46 ? s.slice(0, 44) + '…' : s)))),
        card('Action kinds', h('div', { class: 'stack small' }, [['read', 'Read-only query — runs immediately'], ['draft', 'Generates a draft — never sent or published'], ['workflow', 'Starts a workflow — needs confirmation'],
          ['approval', 'High-impact decision — needs confirmation'], ['completed', 'Confirmed action executed']].map(([k, d]) => h('div', { class: 'row' }, h('span', { class: 'kind ' + k }, k), d)))),
        card('Execution log', log))));
  out.appendChild(h('div', { class: 'interp' }, `Stratum terminal · ${meta.commands.length} commands available to your role · type /help`));
  const pre = state.query.get('cmd');
  input.focus();
  if (pre) run(pre);
}
