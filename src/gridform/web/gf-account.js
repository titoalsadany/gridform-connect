// Sign-in: projects (gf-project.js) need an account. In demo mode (GET /api/auth/me answers accounts:false) nothing from
// this module is rendered.
import { esc } from './gf-viz.js';
import { t } from './gf-i18n.js';

let C = null;   // context from gf-app.js: toast
const A = { on: false, user: null, menu: false, mode: 'in' };
const $ = (id) => document.getElementById(id);

export function init(ctx) {
  C = ctx;
  document.addEventListener('click', onClick);
  document.addEventListener('submit', onSubmit);
  document.addEventListener('keydown', onKey);
  // A new language: the header button re-renders through the app; an open account dialog simply closes.
  window.addEventListener('gridform-lang', () => {
    render();
    const d = $('dlg');
    if (d?.open && d.querySelector('form[data-form="auth"]')) d.close('');
  });
  call('GET', '/api/auth/me').then(({ ok, body }) => { if (ok) { A.on = !!body.accounts; A.user = body.user; render(); } announce(true); });
}
// Whether accounts are on and who is signed in; 'gridform-auth' announces each change (initial: the first answer).
export const status = () => ({ on: A.on, user: A.user });
const announce = (initial) => window.dispatchEvent(new CustomEvent('gridform-auth', { detail: { initial, on: A.on, user: A.user } }));

// JSON request with the server's own error message; cookies travel with same-origin fetch.
async function call(method, url, data) {
  try {
    const r = await fetch(url, { method, headers: data ? { 'content-type': 'application/json' } : {}, body: data ? JSON.stringify(data) : undefined });
    const body = r.status === 204 ? null : await r.json().catch(() => null);
    return { ok: r.ok, status: r.status, body, message: body?.error?.message || t('The server answered {s}.', { s: r.status }) };
  } catch { return { ok: false, status: 0, body: null, message: t('The server could not be reached.') }; }
}

/* ---------- header ---------- */
export function render() {
  const el = $('account'); if (!el || !C) return;
  el.hidden = !A.on;
  if (!A.on) { el.innerHTML = ''; return; }
  if (!A.user) { el.innerHTML = `<button class="btn ghost" data-act="acct-signin">${t('Sign in')}</button>`; return; }
  const tip = t('Signed in as {u}', { u: A.user.username });
  el.innerHTML = `<div class="acct-wrap"><button class="btn ghost acct-btn" data-act="acct-menu" title="${esc(tip)}" aria-haspopup="menu" aria-expanded="${!!A.menu}" aria-controls="acct-menu"><span class="acct-lines"><span class="acct-user">${esc(A.user.username)}</span></span><span aria-hidden="true">▾</span></button>
  <div class="acct-menu${A.menu === 'kb' ? ' kb' : ''}" id="acct-menu" role="menu" aria-label="${esc(t('Account'))}" ${A.menu ? '' : 'hidden'}>
   <div class="acct-who mu" role="presentation">${esc(tip)}</div>
   <button role="menuitem" data-act="acct-signout">${t('Sign out')}</button></div></div>`;
}
function menu(open, fromKeyboard) {
  A.menu = open ? (fromKeyboard ? 'kb' : true) : false;
  render();
  if (open && fromKeyboard) $('acct-menu')?.querySelector('[role="menuitem"]')?.focus();
}

/* ---------- dialogs ---------- */
function show(html, fromKeyboard) {
  const d = $('dlg'), opener = document.activeElement;
  d.innerHTML = html;
  d.classList.toggle('kb', !!fromKeyboard);
  d.addEventListener('close', () => {
    d.classList.remove('kb');
    requestAnimationFrame(() => (opener?.isConnected ? opener : document.querySelector('.acct-btn, [data-act="acct-signin"]'))?.focus());
  }, { once: true });
  if (!d.open) d.showModal();
  d.querySelector('[autofocus]')?.focus();
}
const err = (id) => `<p class="ferr bad" id="${id}" role="alert"></p>`;
const setErr = (id, msg) => { const el = $(id); if (el) el.innerHTML = msg ? `<span class="g" aria-hidden="true">▲</span>${esc(msg)}` : ''; };

function authDialog(fromKeyboard, user = '') {
  const isNew = A.mode === 'new', mb = (v, l) => `<button type="button" data-act="acct-mode" data-v="${v}" aria-pressed="${A.mode === v}">${l}</button>`;
  show(`<form class="dlg form narrow" data-form="auth" novalidate>
   <div class="eyebrow">${t('Account')}</div>
   <h2 id="dlg-title">${isNew ? t('Create account') : t('Sign in')}</h2>
   <div class="seg wide" role="group" aria-label="${esc(t('Account'))}">${mb('in', t('Sign in'))}${mb('new', t('Create account'))}</div>
   <p class="mu">${t('Your projects are kept on this server under your account.')}</p>
   <div class="fld"><label for="a-user">${t('Username')}</label><input id="a-user" name="username" autocomplete="username" autocapitalize="none" spellcheck="false" maxlength="32" value="${esc(user)}" aria-describedby="a-user-h a-err" ${user ? '' : 'autofocus'}>
    <span class="fhelp mu" id="a-user-h">${t('3 to 32 characters: lowercase letters, digits, dot, dash or underscore.')}</span></div>
   <div class="fld"><label for="a-pass">${t('Password')}</label><input id="a-pass" name="password" type="password" autocomplete="${isNew ? 'new-password' : 'current-password'}" maxlength="128" aria-describedby="a-pass-h a-err" ${user ? 'autofocus' : ''}>
    <span class="fhelp mu" id="a-pass-h">${t('10 to 128 characters.')}</span></div>
   ${err('a-err')}
   <div class="actions-row"><button class="btn pri" type="submit">${isNew ? t('Create account') : t('Sign in')}</button><button class="btn" type="button" data-act="acct-close">${t('Cancel')}</button></div></form>`, fromKeyboard);
}
async function submitAuth(form) {
  const user = form.elements.username.value.trim().toLowerCase(), pass = form.elements.password.value, isNew = A.mode === 'new';
  form.elements.password.value = '';                       // never kept in the page after an attempt
  let msg = '';
  if (!user) msg = t('Enter your username.');
  else if (isNew && !/^[a-z0-9_.-]{3,32}$/.test(user)) msg = t('The username needs 3 to 32 characters: lowercase letters, digits, dot, dash or underscore.');
  else if (!pass) msg = t('Enter your password.');
  else if (isNew && (pass.length < 10 || pass.length > 128)) msg = t('The password needs 10 to 128 characters.');
  if (msg) { setErr('a-err', msg); (user ? form.elements.password : form.elements.username).focus(); return; }
  const btn = form.querySelector('[type="submit"]'); btn.disabled = true;
  const r = await call('POST', isNew ? '/api/auth/register' : '/api/auth/login', { username: user, password: pass });
  btn.disabled = false;
  if (!r.ok) {
    setErr('a-err', r.status === 429 ? t('Too many attempts. Try again in a few minutes.') : r.message);
    form.elements.password.focus();
    return;
  }
  A.user = r.body.user;
  $('dlg').close('');
  render();
  announce(false);
  C.toast(isNew ? t('Account created. Signed in as {u}.', { u: A.user.username }) : t('Signed in as {u}.', { u: A.user.username }));
}

/* ---------- events ---------- */
async function onClick(e) {
  const el = e.target.closest('[data-act^="acct-"]');
  if (A.menu && !e.target.closest('.acct-wrap')) menu(false);
  if (!el || el.disabled) return;
  const v = el.dataset.v, kb = e.detail === 0;
  switch (el.dataset.act) {
    case 'acct-signin': A.mode = 'in'; authDialog(kb); break;
    case 'acct-mode': { const user = $('a-user')?.value || ''; A.mode = v; authDialog(true, user); break; }
    case 'acct-close': $('dlg').close(''); break;
    case 'acct-menu': menu(!A.menu, kb); break;
    case 'acct-signout': {
      menu(false);
      await call('POST', '/api/auth/logout');
      A.user = null; render();
      announce(false);
      C.toast(t('Signed out.'));
      document.querySelector('[data-act="acct-signin"]')?.focus();
      break;
    }
  }
}
function onSubmit(e) {
  const f = e.target, kind = f.dataset?.form;
  if (kind !== 'auth') return;
  e.preventDefault();
  submitAuth(f);
}
function onKey(e) {
  if (!A.menu) return;
  const items = [...($('acct-menu')?.querySelectorAll('[role="menuitem"]') || [])], i = items.indexOf(document.activeElement);
  if (e.key === 'Escape') { e.preventDefault(); menu(false); document.querySelector('.acct-btn')?.focus(); }
  else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); items[(i + (e.key === 'ArrowDown' ? 1 : items.length - 1)) % items.length]?.focus(); }
  else if (e.key === 'Tab') menu(false);
}
