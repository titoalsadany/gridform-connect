// Sign-in and saved projects. Optional: everything else works signed out, and in demo mode
// (GET /api/auth/me answers accounts:false) nothing from this module is rendered.
import { esc } from './gf-viz.js';
import { t, getLang } from './gf-i18n.js';
import { rerun } from './gf-form.js';

let C = null;   // context from gf-app.js: S, networks, set, renderAll, loadNetwork, toast, busy
const A = { on: false, user: null, project: null, saved: null, menu: false, mode: 'in', list: null, edit: null, del: null, note: null };
const $ = (id) => document.getElementById(id);
const CMODES = ['independent', 'queue', 'auto'];

export function init(ctx) {
  C = ctx;
  document.addEventListener('click', onClick);
  document.addEventListener('submit', onSubmit);
  document.addEventListener('keydown', onKey);
  // A new language: the header button re-renders through the app; an open account dialog simply closes.
  window.addEventListener('gridform-lang', () => {
    render();
    const d = $('dlg');
    if (d?.open && d.querySelector('form[data-form="auth"], form[data-form="pname"], #proj-dlg')) d.close('');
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
const signature = () => JSON.stringify([C.S.net, C.S.rows, C.S.meta, C.S.cmode, C.plan?.mark() || '', C.decisions?.mark() || '']);
const dirty = () => !!A.project && A.saved !== signature();
export function render() {
  const el = $('account'); if (!el || !C) return;
  el.hidden = !A.on;
  if (!A.on) { el.innerHTML = ''; return; }
  if (!A.user) { el.innerHTML = `<button class="btn ghost" data-act="acct-signin">${t('Sign in')}</button>`; return; }
  const item = (act, label) => `<button role="menuitem" data-act="${act}">${label}</button>`;
  // One button: the open project's name (with the unsaved dot) above the username, so the header keeps one row.
  const proj = A.project ? `<span class="acct-proj"><span class="acct-pname">${esc(A.project.name)}</span>${dirty() ? `<span class="acct-dirty"><span aria-hidden="true">●</span><span class="sr">${t('Unsaved changes')}</span></span>` : ''}</span>` : '';
  const tip = A.project ? t('{name} · signed in as {u}', { name: A.project.name, u: A.user.username }) + (dirty() ? ' · ' + t('Unsaved changes') : '') : t('Signed in as {u}', { u: A.user.username });
  el.innerHTML = `<div class="acct-wrap"><button class="btn ghost acct-btn" data-act="acct-menu" title="${esc(tip)}" aria-haspopup="menu" aria-expanded="${!!A.menu}" aria-controls="acct-menu"><span class="acct-lines${A.project ? ' two' : ''}">${proj}<span class="acct-user">${esc(A.user.username)}</span></span><span aria-hidden="true">▾</span></button>
  <div class="acct-menu${A.menu === 'kb' ? ' kb' : ''}" id="acct-menu" role="menu" aria-label="${esc(t('Account'))}" ${A.menu ? '' : 'hidden'}>
   <div class="acct-who mu" role="presentation">${esc(t('Signed in as {u}', { u: A.user.username }))}</div>
   ${['projects','project'].includes(C.S.mode) ? '' : `${item('acct-save', t('Save project'))}${item('acct-saveas', t('Save as new…'))}${item('acct-projects', t('My projects'))}`}${item('acct-signout', t('Sign out'))}</div></div>`;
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
    d.classList.remove('kb'); A.list = null;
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
   <p class="mu">${t('An account only saves projects on this server. Everything else works without one.')}</p>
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
  A.user = r.body.user; A.project = null; A.saved = null;
  $('dlg').close('');
  render();
  announce(false);
  C.toast(isNew ? t('Account created. Signed in as {u}.', { u: A.user.username }) : t('Signed in as {u}.', { u: A.user.username }));
}

function nameDialog(fromKeyboard) {
  show(`<form class="dlg form narrow" data-form="pname" novalidate>
   <div class="eyebrow">${t('Save project')}</div>
   <h2 id="dlg-title">${t('Save as a new project')}</h2>
   <p class="mu">${esc(C.S.rows.length === 1 ? t('Saves the request list (1 request), the check mode and the day settings.') : t('Saves the request list ({n} requests), the check mode and the day settings.', { n: C.S.rows.length }))}</p>
   <div class="fld"><label for="p-name">${t('Project name')}</label><input id="p-name" name="name" maxlength="80" autocomplete="off" value="${esc(A.project ? t('{name} (copy)', { name: A.project.name }) : '')}" aria-describedby="p-err" autofocus></div>
   ${err('p-err')}
   <div class="actions-row"><button class="btn pri" type="submit">${t('Save')}</button><button class="btn" type="button" data-act="acct-close">${t('Cancel')}</button></div></form>`, fromKeyboard);
}
const state = () => ({ network_id: C.S.net, requests: C.S.rows, meta: C.S.meta, cmode: C.S.cmode, dayOpt: C.S.dayOpt, sel: C.S.sel, plan: C.plan?.exportState() || null, decisions: C.decisions?.exportState() || null, version: 1 });
async function submitName(form) {
  const name = form.elements.name.value.trim();
  if (!name) { setErr('p-err', t('Enter a name.')); form.elements.name.focus(); return; }
  const sig = signature(), r = await call('POST', '/api/projects', { name, state: state() });
  if (!r.ok) { setErr('p-err', r.message); form.elements.name.focus(); return; }
  A.project = { id: r.body.id, name: r.body.name }; A.saved = sig;
  $('dlg').close('');
  render();
  C.toast(t('Saved as “{name}”.', { name: r.body.name }));
}
async function save(fromKeyboard) {
  if (!A.project) return nameDialog(fromKeyboard);
  const sig = signature(), r = await call('PUT', `/api/projects/${encodeURIComponent(A.project.id)}`, { state: state() });
  if (!r.ok) {
    if (r.status === 404) { A.project = null; render(); return nameDialog(fromKeyboard); }   // deleted elsewhere
    return C.toast(r.message, 'bad');
  }
  A.saved = sig; render();
  C.toast(t('Saved “{name}”.', { name: A.project.name }));
}

/* ---------- my projects ---------- */
function ago(iso) {
  const s = (Date.parse(iso) - Date.now()) / 1000, rt = new Intl.RelativeTimeFormat(getLang() === 'de' ? 'de' : 'en', { numeric: 'auto' });
  for (const [unit, n] of [['day', 86400], ['hour', 3600], ['minute', 60]]) if (Math.abs(s) >= n) return rt.format(Math.round(s / n), unit);
  return t('just now');
}
async function projectsDialog(fromKeyboard) {
  A.edit = null; A.del = null; A.note = null;
  show(`<div class="dlg form" id="proj-dlg"><div class="eyebrow">${t('Account')} · ${esc(A.user.username)}</div><h2 id="dlg-title">${t('My projects')}</h2><div class="loading"><i></i><p>${t('Loading your projects…')}</p></div></div>`, fromKeyboard);
  const r = await call('GET', '/api/projects');
  if (!$('proj-dlg')) return;
  if (!r.ok) { A.list = []; A.note = r.message; } else A.list = r.body.projects;
  drawProjects();
}
function drawProjects(focusSel) {
  const box = $('proj-dlg'); if (!box || !A.list) return;
  const netName = (id) => C.networks[id]?.label || id;
  const row = (p) => {
    const name = esc(p.name), id = esc(p.id);
    if (A.edit === p.id) return `<li class="proj"><form class="proj-edit" data-form="rename" data-v="${id}" novalidate><label class="sr" for="r-name">${t('New name')}</label>
      <input id="r-name" name="name" maxlength="80" value="${name}" autocomplete="off" aria-describedby="r-err"><button class="btn pri" type="submit">${t('Save')}</button><button class="btn ghost" type="button" data-act="acct-edit-no">${t('Cancel')}</button>${err('r-err')}</form></li>`;
    const acts = A.del === p.id
      ? `<span class="proj-q">${esc(t('Delete “{name}”?', { name: p.name }))}</span><button class="btn" data-act="acct-del-yes" data-v="${id}">${t('Delete')}</button><button class="btn ghost" data-act="acct-del-no">${t('Keep')}</button>`
      : `<button class="btn" data-act="acct-open" data-v="${id}">${t('Open')}</button><button class="btn ghost" data-act="acct-edit" data-v="${id}">${t('Rename')}</button><button class="btn ghost" data-act="acct-del" data-v="${id}">${t('Delete')}</button>`;
    return `<li class="proj${A.project?.id === p.id ? ' on' : ''}"><div class="proj-main"><span class="proj-n">${name}${A.project?.id === p.id ? ` <span class="tag soft">${t('open')}</span>` : ''}</span>
      <span class="mu small">${esc(netName(p.network_id))} · ${esc(p.request_count === 1 ? t('1 request') : t('{n} requests', { n: p.request_count }))} · ${esc(t('changed {when}', { when: ago(p.updated_at) }))}</span></div>
      <div class="proj-acts" role="group" aria-label="${esc(p.name)}">${acts}</div></li>`;
  };
  box.innerHTML = `<div class="eyebrow">${t('Account')} · ${esc(A.user.username)}</div><h2 id="dlg-title">${t('My projects')}</h2>
   ${A.note ? `<p class="ferr bad" role="alert"><span class="g" aria-hidden="true">▲</span>${esc(A.note)}</p>` : ''}
   ${A.list.length ? `<ul class="projs">${A.list.map(row).join('')}</ul>` : `<p class="mu">${t('No saved projects yet. Use “Save project” in the account menu.')}</p>`}
   <div class="actions-row"><button class="btn" type="button" data-act="acct-close">${t('Close')}</button></div>`;
  (focusSel && box.querySelector(focusSel))?.focus();
}
async function openProject(id) {
  A.note = null;
  const r = await call('GET', `/api/projects/${encodeURIComponent(id)}`);
  if (!r.ok) { A.note = r.message; return drawProjects(); }
  const p = r.body, st = p.state || {};
  if (!(st.network_id in C.networks)) {
    A.note = t('“{name}” uses the network “{net}”, which is not on this server any more. Import that network again, then open the project.', { name: p.name, net: st.network_id });
    return drawProjects(`[data-act="acct-open"][data-v="${CSS.escape(id)}"]`);
  }
  $('dlg').close('');
  const S = C.S;
  if (st.network_id !== S.net) await C.loadNetwork(st.network_id);
  if (S.net !== st.network_id) return C.toast(t('The network could not be loaded.'), 'bad');
  S.rows = (Array.isArray(st.requests) ? st.requests : []).filter((x) => x && typeof x === 'object')
    .map((x) => ({ id: String(x.id), kind: x.kind === 'pv' ? 'pv' : 'ev', bus_id: String(x.bus_id), p_kw: Number(x.p_kw) }));
  S.meta = st.meta && typeof st.meta === 'object' ? st.meta : {};
  S.cmode = CMODES.includes(st.cmode) ? st.cmode : 'independent';
  if (st.dayOpt && typeof st.dayOpt === 'object') S.dayOpt = { battery: +st.dayOpt.battery || 0, scale: +st.dayOpt.scale || 1 };
  S.mode = 'requests'; S.filter = 'all';
  C.plan?.importState(st.plan);
  C.decisions?.importState(st.decisions);
  A.project = { id: p.id, name: p.name }; A.saved = signature(); render();
  if (await rerun()) {
    if (st.sel && S.batch?.variants[st.sel]) C.set({ sel: st.sel, preview: null, scen: 'auto' }, { left: true, focus: S.batch.variants[st.sel].bus });
    C.toast(t('Opened “{name}”.', { name: p.name }));
  }
  render();
}
async function rename(form) {
  const id = form.dataset.v, name = form.elements.name.value.trim();
  if (!name) { setErr('r-err', t('Enter a name.')); return form.elements.name.focus(); }
  const r = await call('PUT', `/api/projects/${encodeURIComponent(id)}`, { name });
  if (!r.ok) { setErr('r-err', r.message); return form.elements.name.focus(); }
  A.list = A.list.map((p) => (p.id === id ? { ...p, name: r.body.name, updated_at: r.body.updated_at } : p));
  if (A.project?.id === id) { A.project.name = r.body.name; render(); }
  A.edit = null; drawProjects(`[data-act="acct-edit"][data-v="${CSS.escape(id)}"]`);
}
async function remove(id) {
  const r = await call('DELETE', `/api/projects/${encodeURIComponent(id)}`);
  if (!r.ok && r.status !== 404) { A.note = r.message; return drawProjects(); }
  const name = A.list.find((p) => p.id === id)?.name;
  A.list = A.list.filter((p) => p.id !== id); A.del = null;
  if (A.project?.id === id) { A.project = null; A.saved = null; render(); }
  drawProjects('[data-act="acct-close"]');
  C.toast(t('Deleted “{name}”.', { name }));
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
    case 'acct-save': menu(false); save(kb); break;
    case 'acct-saveas': menu(false); nameDialog(kb); break;
    case 'acct-projects': menu(false); projectsDialog(kb); break;
    case 'acct-signout': {
      menu(false);
      await call('POST', '/api/auth/logout');
      A.user = null; A.project = null; A.saved = null; render();
      announce(false);
      C.toast(t('Signed out.'));
      document.querySelector('[data-act="acct-signin"]')?.focus();
      break;
    }
    case 'acct-open': openProject(v); break;
    case 'acct-edit': A.edit = v; A.del = null; drawProjects('#r-name'); break;
    case 'acct-edit-no': { const id = A.edit; A.edit = null; drawProjects(`[data-act="acct-edit"][data-v="${CSS.escape(id)}"]`); break; }
    case 'acct-del': A.del = v; A.edit = null; drawProjects('[data-act="acct-del-no"]'); break;
    case 'acct-del-no': { const id = A.del; A.del = null; drawProjects(`[data-act="acct-del"][data-v="${CSS.escape(id)}"]`); break; }
    case 'acct-del-yes': remove(v); break;
  }
}
function onSubmit(e) {
  const f = e.target, kind = f.dataset?.form;
  if (!['auth', 'pname', 'rename'].includes(kind)) return;
  e.preventDefault();
  if (kind === 'auth') submitAuth(f); else if (kind === 'pname') submitName(f); else rename(f);
}
function onKey(e) {
  if (!A.menu) return;
  const items = [...($('acct-menu')?.querySelectorAll('[role="menuitem"]') || [])], i = items.indexOf(document.activeElement);
  if (e.key === 'Escape') { e.preventDefault(); menu(false); document.querySelector('.acct-btn')?.focus(); }
  else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); items[(i + (e.key === 'ArrowDown' ? 1 : items.length - 1)) % items.length]?.focus(); }
  else if (e.key === 'Tab') menu(false);
}
