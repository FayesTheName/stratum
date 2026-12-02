import { post, setCsrf } from '../api.js';
import { brandMark, h, mount, state } from '../ui.js';

const DEMO = [['principal', 'Principal'], ['director', 'Director'], ['teacher', 'Teacher (Head of Science)'], ['student', 'Student'], ['parent', 'Parent'],
  ['admissions', 'Admissions'], ['registrar', 'Registrar'], ['hr', 'HR'], ['finance', 'Finance'], ['finance2', 'Finance (2nd)'], ['procurement', 'Procurement'],
  ['facilities', 'Facilities'], ['studentaffairs', 'Student Affairs'], ['safeguarding', 'Safeguarding Lead'], ['coordinator', 'Academic Coordinator'],
  ['vp', 'Vice Principal'], ['itadmin', 'IT Admin'], ['superadmin', 'Super Admin'], ['nurse', 'Nurse'], ['counselor', 'Counselor']];

export function login(root, done) {
  const activating = location.hash.startsWith('#/activate');
  const err = h('div', { class: 'alert err', hidden: true, role: 'alert' });
  const user = h('input', { id: 'u', autocomplete: 'username', required: true });
  const pass = h('input', { id: 'p', type: 'password', autocomplete: 'current-password', required: true });
  const code = h('input', { id: 'm', inputmode: 'numeric', autocomplete: 'one-time-code', placeholder: '6-digit code' });
  const mfaWrap = h('label', { class: 'field', hidden: true }, 'Authenticator code', code);
  const btn = h('button', { class: 'btn primary', type: 'submit' }, 'Sign in');
  const form = h('form', { onsubmit: async (e) => {
    e.preventDefault(); err.hidden = true; btn.disabled = true;
    try {
      const r = await post('/api/auth/login', { username: user.value.trim(), password: pass.value, mfa_code: code.value || undefined });
      setCsrf(r.csrf); if (!location.hash || location.hash.startsWith('#/activate')) location.hash = '#/dashboard'; done();
    } catch (ex) {
      if (ex.code === 'mfa_required') { mfaWrap.hidden = false; code.focus(); }
      err.textContent = ex.message; err.hidden = false;
    } finally { btn.disabled = false; }
  } },
  h('div', { class: 'row' }, brandMark(36), h('div', {}, h('h1', {}, 'Sign in to Stratum'), h('div', { class: 'muted' }, (state.school && state.school.name) || ''))),
  err,
  h('label', { class: 'field', for: 'u' }, 'Username', user),
  h('label', { class: 'field', for: 'p' }, 'Password', pass), mfaWrap, btn,
  h('a', { href: '#/activate', onclick: () => setTimeout(() => login(root, done), 0) }, 'Have an activation or reset code?'),
  state.school && state.school.is_demo ? h('div', { class: 'card flat' },
    h('h4', {}, 'Demonstration accounts'),
    h('p', { class: 'small muted' }, 'Fictional users. The shared demo password is in data/DEMO_CREDENTIALS.local.txt on the server (generated at first run — never hard-coded).'),
    h('div', { class: 'demo-accounts' }, DEMO.map(([u, l]) => h('button', { type: 'button', onclick: () => { user.value = u; pass.focus(); } }, l)))) : null);

  const tok = h('input', { id: 't', required: true });
  const np = h('input', { id: 'np', type: 'password', autocomplete: 'new-password', required: true });
  const actForm = h('form', { onsubmit: async (e) => {
    e.preventDefault(); err.hidden = true;
    try { await post('/api/auth/activate', { token: tok.value.trim(), password: np.value }); location.hash = '#/dashboard'; login(root, done); }
    catch (ex) { err.textContent = ex.message; err.hidden = false; }
  } }, h('div', { class: 'row' }, brandMark(36), h('h1', {}, 'Activate your account')), err,
  h('p', { class: 'muted' }, 'Enter the one-time code from your school IT team and choose a password (12+ characters, with an uppercase letter and a number).'),
  h('label', { class: 'field', for: 't' }, 'Activation / reset code', tok), h('label', { class: 'field', for: 'np' }, 'New password', np),
  h('button', { class: 'btn primary', type: 'submit' }, 'Activate'), h('a', { href: '#/dashboard', onclick: () => setTimeout(() => login(root, done), 0) }, 'Back to sign in'));

  const ns = 'http://www.w3.org/2000/svg';
  const strata = document.createElementNS(ns, 'svg'); strata.setAttribute('viewBox', '0 0 600 300'); strata.setAttribute('class', 'strata'); strata.setAttribute('preserveAspectRatio', 'none');
  [['#24325a', 40], ['#2c3e6b', 100], ['#0f8f7e', 160], ['#c9821b', 220]].forEach(([c, y], i) => {
    const p = document.createElementNS(ns, 'path');
    p.setAttribute('d', `M0 ${y} C 150 ${y - 30 + i * 8}, 300 ${y + 30}, 600 ${y - 10} L600 300 L0 300 Z`); p.setAttribute('fill', c); p.setAttribute('opacity', String(.55 + i * .1));
    strata.appendChild(p);
  });
  mount(root, h('div', { class: 'login' },
    h('div', { class: 'login-art' }, h('div', { class: 'row' }, brandMark(32), h('b', { style: { fontSize: '18px', color: '#fff' } }, 'Stratum')),
      h('div', {}, h('h1', {}, 'One operating system for the whole school.'),
        h('p', {}, 'Curriculum, learning design, assessment, families, admissions, people, finance, procurement and welfare — connected by permission-aware agents and auditable workflows.')),
      strata),
    h('div', { class: 'login-form' }, activating ? actForm : form)));
  (activating ? tok : user).focus();
}
