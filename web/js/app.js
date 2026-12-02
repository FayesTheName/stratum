// Stratum SPA: boot, session, shell (sidebar, global search, notifications), hash router.
import { api, get, post, setCsrf } from './api.js';
import { brandMark, fdatetime, h, icon, initials, mount, state, title, toast } from './ui.js';
import * as V from './views/index.js';

const root = document.getElementById('root');
let shell = null;

const ROUTES = [
  [/^#\/dashboard$/, V.dashboard], [/^#\/r\/(\w+)\/new$/, V.resourceNew], [/^#\/r\/(\w+)\/(\d+)$/, V.resourceDetail], [/^#\/r\/(\w+)$/, V.resourceList],
  [/^#\/curriculum$/, V.curriculumMap], [/^#\/curriculum\/unit\/(\d+)$/, V.unitPlanner], [/^#\/gradebook(?:\/(\d+))?$/, V.gradebook],
  [/^#\/attendance(?:\/(\d+))?$/, V.attendance], [/^#\/timetable$/, V.timetable], [/^#\/timetable\/builder$/, V.timetableBuilder],
  [/^#\/workflows$/, V.workflowList], [/^#\/workflows\/(\d+)$/, V.workflowDetail], [/^#\/tasks$/, V.tasks], [/^#\/agents$/, V.agents],
  [/^#\/agents\/(\w+)$/, V.agentDetail], [/^#\/assistant$/, V.assistant], [/^#\/terminal$/, V.terminal], [/^#\/reports$/, V.reports],
  [/^#\/notifications$/, V.notifications], [/^#\/settings$/, V.settings], [/^#\/system$/, V.system], [/^#\/system\/access$/, V.accessMatrix],
  [/^#\/safeguarding\/report$/, V.safeguardingReport], [/^#\/hr\/staffing-request$/, V.staffingRequest], [/^#\/procurement\/new$/, V.procurementNew],
  [/^#\/finance\/payroll$/, V.payroll], [/^#\/lxd$/, V.lxdHub], [/^#\/lxd\/runs\/(\d+)$/, V.lxdRun], [/^#\/lxd\/feedback$/, V.lxdFeedback], [/^#\/activate$/, null],
];

async function boot() {
  let s;
  try { s = await get('/api/auth/session'); } catch (e) { mount(root, h('div', { class: 'content' }, h('div', { class: 'alert err' }, 'Cannot reach the Stratum server. ' + e.message))); return; }
  state.school = s.school;
  state.currency = (s.school && s.school.currency) || 'USD';
  if (!s.authenticated) { shell = null; return V.login(root, onLogin); }
  state.session = s; setCsrf(s.csrf);
  try { state.meta = await get('/api/meta/resources'); } catch (_) { state.meta = {}; }
  renderShell();
  route();
}
function onLogin() { boot(); }
window.addEventListener('sos:unauth', () => { state.session = null; boot(); });
window.addEventListener('hashchange', () => { if (state.session) route(); });

function applyTheme() {
  let t = null; try { t = localStorage.getItem('sos-theme'); } catch (_) {}
  if (t) document.documentElement.setAttribute('data-theme', t); else document.documentElement.removeAttribute('data-theme');
}
applyTheme();

function renderShell() {
  const s = state.session;
  const u = s.user;
  let collapsed = false; try { collapsed = localStorage.getItem('sos-collapsed') === '1'; } catch (_) {}
  const navEl = h('nav', { class: 'nav', 'aria-label': 'Main' }, s.nav.map((g) => {
    const grp = h('div', { class: 'nav-group' },
      h('button', { 'aria-expanded': 'true', onclick: (e) => { grp.classList.toggle('closed'); e.currentTarget.setAttribute('aria-expanded', String(!grp.classList.contains('closed'))); } }, g.group, h('span', {}, '▾')),
      h('ul', {}, g.items.map((it) => h('li', {}, h('a', { href: it.route, 'data-route': it.route, title: it.label }, icon(it.icon), h('span', {}, it.label))))));
    return grp;
  }));
  const results = h('div', { class: 'search-results', hidden: true });
  let timer;
  const searchInput = h('input', { type: 'search', placeholder: 'Search students, staff, records… ( / )', 'aria-label': 'Global search',
    oninput: (e) => { clearTimeout(timer); timer = setTimeout(() => doSearch(e.target.value, results), 220); },
    onkeydown: (e) => { if (e.key === 'Escape') { results.hidden = true; e.target.blur(); } if (e.key === 'Enter') { const a = results.querySelector('a'); if (a) { location.hash = a.getAttribute('href'); results.hidden = true; } } },
    onblur: () => setTimeout(() => { results.hidden = true; }, 200) });
  const bell = h('button', { class: 'icon-btn', 'aria-label': 'Notifications', onclick: () => toggleNotifications(bell) }, icon('bell'), s.unread ? h('span', { class: 'dot' }, String(Math.min(s.unread, 99))) : null);
  const primaryRole = u.roles.map(title).join(', ');
  const userMenu = h('button', { class: 'user-chip', onclick: () => { location.hash = '#/settings'; }, 'aria-label': 'Account settings' },
    h('span', { class: 'avatar' }, initials(u.display_name)), h('span', { class: 'who' }, h('div', {}, u.display_name), h('div', { class: 'role' }, primaryRole)));
  const content = h('main', { class: 'content', id: 'content', tabindex: '-1' });
  const app = h('div', { class: 'app' + (collapsed ? ' collapsed' : '') },
    h('aside', { class: 'sidebar' },
      h('a', { class: 'brand', href: '#/dashboard' }, brandMark(), h('span', { class: 'brand-text' }, 'Stratum', h('small', {}, (s.school && s.school.name) || 'School OS'))),
      navEl,
      h('div', { class: 'sidebar-foot' }, h('button', { class: 'icon-btn', style: { color: 'inherit' }, 'aria-label': 'Collapse sidebar', onclick: () => {
        app.classList.toggle('collapsed'); try { localStorage.setItem('sos-collapsed', app.classList.contains('collapsed') ? '1' : '0'); } catch (_) {} } }, icon('collapse')),
      h('span', {}, s.user.privileged ? 'Privileged session' : 'Standard session'))),
    h('div', { class: 'main' },
      h('header', { class: 'topbar' },
        h('button', { class: 'icon-btn mobile-only', 'aria-label': 'Open menu', onclick: () => app.classList.toggle('mobile-open') }, icon('menu')),
        h('div', { class: 'search' }, icon('search'), searchInput, results),
        h('div', { class: 'spacer' }),
        u.permissions.includes('terminal.use') ? h('a', { class: 'icon-btn', href: '#/terminal', title: 'Command terminal', 'aria-label': 'Command terminal' }, icon('terminal')) : null,
        h('button', { class: 'icon-btn', 'aria-label': 'Toggle theme', title: 'Toggle light/dark', onclick: toggleTheme }, icon('sun')),
        bell, userMenu,
        h('button', { class: 'icon-btn', 'aria-label': 'Sign out', title: 'Sign out', onclick: async () => { await post('/api/auth/logout'); state.session = null; location.hash = '#/dashboard'; boot(); } }, icon('logout'))),
      s.school && s.school.is_demo ? h('div', { class: 'demo-banner', role: 'note' }, h('b', {}, 'DEMONSTRATION DATA'),
        'All people, figures and records shown are fictional. Payments are recorded only — no money moves. AI agents are rule-based unless an AI provider is configured.') : null,
      content));
  mount(root, app);
  shell = { app, content, navEl, bell, searchInput };
  document.addEventListener('keydown', (e) => { if (e.key === '/' && !['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement.tagName)) { e.preventDefault(); searchInput.focus(); } });
}

function toggleTheme() {
  const cur = document.documentElement.getAttribute('data-theme') || (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light');
  const next = cur === 'dark' ? 'light' : 'dark';
  try { localStorage.setItem('sos-theme', next); } catch (_) {}
  document.documentElement.setAttribute('data-theme', next);
}

async function doSearch(q, box) {
  if (!q || q.trim().length < 2) { box.hidden = true; return; }
  try {
    const r = await get('/api/search?q=' + encodeURIComponent(q.trim()));
    mount(box, r.groups.length ? r.groups.map((g) => [h('div', { class: 'grp' }, `${g.label} (${g.total})`),
      g.items.map((i) => h('a', { href: `#/r/${g.resource}/${i.id}` }, i.label || ('#' + i.id)))]) : h('div', { class: 'empty' }, 'No matches you have access to.'));
    box.hidden = false;
  } catch (e) { mount(box, h('div', { class: 'empty' }, e.message)); box.hidden = false; }
}

async function toggleNotifications(anchor) {
  const ex = document.querySelector('.drawer'); if (ex) { ex.remove(); return; }
  const d = h('div', { class: 'drawer', role: 'dialog', 'aria-label': 'Notifications' }, h('div', { class: 'empty' }, 'Loading…'));
  anchor.parentElement.appendChild(d);
  const r = await get('/api/notifications');
  mount(d, h('div', { class: 'row', style: { justifyContent: 'space-between', padding: '4px 8px' } }, h('b', {}, 'Notifications'),
    h('button', { class: 'btn sm ghost', onclick: async () => { await post('/api/notifications/read'); d.remove(); const dot = anchor.querySelector('.dot'); if (dot) dot.remove(); } }, 'Mark all read')),
  r.items.length ? r.items.map((n) => h('a', { class: 'n' + (n.read_at ? '' : ' unread'), href: n.link || '#/notifications', onclick: () => d.remove() },
    h('div', { class: 'title' }, n.title), n.body ? h('div', { class: 'small muted' }, n.body) : null, h('div', { class: 'small muted' }, fdatetime(n.created_at))))
    : h('div', { class: 'empty' }, 'You are all caught up.'),
  h('a', { class: 'n small', href: '#/notifications', onclick: () => d.remove() }, 'View all →'));
}

async function route() {
  let full = location.hash || '#/dashboard';
  if (full === '#/' || full === '#') full = '#/dashboard';
  const [hash, qs] = full.split('?');
  state.query = new URLSearchParams(qs || '');
  if (!shell) renderShell();
  shell.app.classList.remove('mobile-open');
  shell.navEl.querySelectorAll('a').forEach((a) => {
    const r = a.getAttribute('data-route');
    a.classList.toggle('active', hash === r || (hash.startsWith(r + '/') && r !== '#/dashboard'));
  });
  const c = shell.content;
  for (const [rx, view] of ROUTES) {
    const m = hash.match(rx);
    if (m && view) {
      mount(c, h('div', { class: 'empty' }, 'Loading…'));
      try { await view(c, ...m.slice(1)); } catch (e) { mount(c, h('div', { class: 'alert err' }, h('b', {}, e.status === 403 ? 'Access restricted. ' : e.status === 404 ? 'Not found. ' : 'Something went wrong. '), e.message)); }
      c.focus({ preventScroll: true }); window.scrollTo(0, 0);
      document.title = (c.querySelector('h1')?.textContent || 'Stratum') + ' · Stratum';
      return;
    }
  }
  mount(c, h('div', { class: 'alert' }, 'Page not found. ', h('a', { href: '#/dashboard' }, 'Go to dashboard')));
}

boot();
