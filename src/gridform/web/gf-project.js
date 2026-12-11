// Grid projects (saved project workflow): the Projects page with the New project form (mode
// 'projects') and the project workspace (mode 'project'). Every change is saved on the server at once as a new
// version; a preview is never saved. Older versions open read-only.
import { esc, busName } from './gf-viz.js';
import { t, num, getLang } from './gf-i18n.js';
import * as Account from './gf-account.js';

let C = null;   // context from gf-app.js: S, networks, renderAll, loadNetwork, toast, busy, patientJson
const N_ = (s) => s;   // marks an English dictionary key; translated with t() where shown
const $ = (id) => document.getElementById(id);
const LAST = 'gridform.project';   // id of the last opened project; a reload opens it again
const NETS = [
  ['simbench_rural3_v1', N_('Village today'), N_('SimBench rural grid, today')],
  ['simbench_rural3_2024_v1', N_('Village 2024'), N_('SimBench rural grid, 2024 scenario')],
  ['simbench_rural3_2034_v1', N_('Village 2034'), N_('SimBench rural grid, 2034 scenario')],
  ['simbench_urban6_v1', N_('City today'), N_('SimBench urban grid, today')],
  ['simbench_urban6_2024_v1', N_('City 2024'), N_('SimBench urban grid, 2024 scenario')],
  ['simbench_urban6_2034_v1', N_('City 2034'), N_('SimBench urban grid, 2034 scenario')],
  ['five_house_v1', N_('Five-house demo'), N_('Hand-built training street')],
];
const ASSUME = {
  default: [N_('Default load range'), N_('The household-load range of the network’s own study.')],
  stress: [N_('Stress test 70–100 %'), N_('Household load from 70 to 100 %, four samples.')],
};
const CASES = { high_demand: N_('High load'), high_generation: N_('High solar'), n1_high_demand: N_('High load (n-1)'), high_wind: N_('High load, high wind'),
  high_demand_high_pv: N_('High load, high PV'), low_demand_high_wind: N_('Low load, high wind') };
const KIND = { voltage_low: N_('Low voltage'), voltage_high: N_('High voltage'), line_loading: N_('Cable overloaded'), transformer_loading: N_('Transformer overloaded') };

const P = {
  on: false, user: null, list: null, listErr: null, view: 'list', form: { name: '', net: 'simbench_rural3_v1', assumption: 'default' }, formLang: null,
  doc: null,          // {project, state, versions} of the open project, newest version
  viewN: null,        // an older version shown read-only, or null for the newest
  sel: 0, ba: 'after', preview: null,
  vstates: new Map(), // version n -> state (versions never change)
  grids: new Map(),   // `${version}|${step}` -> 'loading' | {before, after} | {error}
  health: new Map(),  // grid key -> 'loading' | result | {error}
  adding: false,      // the right panel shows Add requests
  addErr: null,       // {msg, rows} of the last add that failed
  one: { id: '', kind: 'ev', home: '', kw: '' },
  skipped: [],        // rows of the last uploaded file that were not added
  runs: new Map(),    // runKey -> the request alone on the project's grid (a batch variant)
  bases: new Map(),   // measures key -> {base, limits, meta} of those runs
  batches: new Map(), // measures key + requests -> the batch the request panel shows
  checks: new Map(),  // check key -> 'loading' | /api/grid-check result | {error}
  req: null,          // the request whose panel is open, or null
  swap: null,         // what the request panel took from the app (S.batch, S.sel …), given back on close
  results: new Map(), // `${project}|${version}` -> 'loading' | /results summary | {error}
  includeDiagram: true,
  dlOpen: false,      // the Download menu in the header is open
  demos: null,        // the demo projects that ship with the app
  renaming: null, renameText: '', deleting: null,   // the project card being renamed or deleted
  saving: false,      // a change is being saved: every control that saves is disabled until it is done
  solves: new Map(),  // inputKey -> the solve of those inputs: {project, version, key, job, state, progress, result, error, code}
  focus: null,        // what the map highlights: {type: 'prob', i} or {type: 'plan', group, i}, or null
  applied: null,      // {version, plan} of the plan used last: the joint check after it names it
  views: new Map(),   // project id -> the workspace view shown: 'map' (default), 'capacity', 'grid' or 'evidence'
};
const MAX_OPEN_REQUESTS = 12;
const MAX_REQUESTS = 120;   // health.MAX_REQUESTS
const DIM_KW = 4.2;          // planner.DIM_KW
let queue = Promise.resolve();   // calculations run one after another, as the server runs them

export function init(ctx) {
  C = ctx;
  C.decisions.useProject({ on: () => C.S.mode === 'project' && !!P.req, get: decisionRec, locked, saving: () => P.saving, save: (id, rec) => lock(() => decide(id, rec)) });
  window.addEventListener('gridform-auth', (e) => onAuth(e.detail));
  document.addEventListener('click', (e) => { if (P.dlOpen && !e.target.closest?.('.pj-dl-wrap')) { P.dlOpen = false; renderBar(); } });
  document.addEventListener('submit', onSubmit);
  document.addEventListener('change', onChange);
  document.addEventListener('input', onInput);
  document.addEventListener('keydown', onKey);
}
export const isMode = (mode) => mode === 'projects' || mode === 'project';
function stored() { try { return localStorage.getItem(LAST); } catch { return null; } }
function remember(id) { try { localStorage.setItem(LAST, id); } catch { /* not stored */ } }
function forget() { try { localStorage.removeItem(LAST); } catch { /* not stored */ } }

async function call(method, url, data) {
  try {
    const r = await fetch(url, { method, headers: data ? { 'content-type': 'application/json' } : {}, body: data ? JSON.stringify(data) : undefined });
    const body = r.status === 204 ? null : await r.json().catch(() => null);
    return { ok: r.ok, status: r.status, body, code: body?.error?.code, message: body?.error?.message || t('The server answered {status}.', { status: r.status }) };
  } catch { return { ok: false, status: 0, body: null, message: t('The server could not be reached.') }; }
}
// Re-render without motion and keep keyboard focus on the same control.
function draw() {
  const a = document.activeElement, act = a?.dataset?.act, v = a?.dataset?.v;
  const sel = act ? `[data-act="${act}"]${v != null ? `[data-v="${CSS.escape(v)}"]` : ''}` : a?.id ? `#${CSS.escape(a.id)}` : null;
  C.renderAll(false);
  if (sel && !a.isConnected) document.querySelector(sel)?.focus();
}

/* ---------- sign-in and the last project ---------- */
async function onAuth({ initial, on, user }) {
  P.on = on; P.user = user; P.list = null; P.listErr = null;
  if (initial) {
    const last = stored();
    if (on && user && last && await open(last, { quiet: true })) return;
    if (on && user && last) forget();
    C.S.mode = 'projects';   // signed in: the project list; signed out: the sign-in screen
    if (on && user) loadList();
    C.renderAll();
    return;
  }
  if (!user) { closeReq(); forget(); P.doc = null; P.preview = null; if (C.S.mode === 'project') C.S.mode = 'projects'; }
  if (user) { C.S.mode = 'projects'; loadList(); }
  C.renderAll();
}
// Entering the Projects page from the header.
export function enter(mode) {
  if (mode !== 'project') closeReq();
  if (mode !== 'projects') return;
  P.view = 'list'; P.preview = null;
  if (P.user) loadList();
}
async function loadList() {
  const [r, d] = await Promise.all([call('GET', '/api/grid-projects'), P.demos ? null : call('GET', '/api/grid-projects/demos')]);
  if (r.ok) { P.list = r.body.projects; P.listErr = null; } else { P.list = []; P.listErr = r.message; }
  if (d) P.demos = d.ok ? d.body.demos : [];
  if (C.S.mode === 'projects') draw();
}

/* ---------- the open project ---------- */
const current = () => P.doc?.project.version;
const shownN = () => P.viewN ?? current();
const shown = () => (P.viewN == null ? P.doc?.state : P.vstates.get(P.viewN));
// A finalized project opens read only until Reopen; an older version is always read only.
const isFinal = () => P.viewN == null && !!P.doc?.state.finalized;
const readOnly = () => P.viewN != null || isFinal();
const flat = (repairs) => repairs.map((r) => ({ ...r.measure, reason: r.reason }));
const gridKey = (st, repairs) => JSON.stringify([st.network_id, st.assumption, flat(repairs)]);
const isLatest = (i) => !readOnly() && i === shown().steps.length - 1;

// Opens a project by id (or a project as the server sent it) in the workspace; false if it could not be opened.
async function open(idOrDoc, { quiet = false } = {}) {
  let doc = idOrDoc;
  if (typeof idOrDoc === 'string') {
    const r = await call('GET', `/api/grid-projects/${encodeURIComponent(idOrDoc)}`);
    if (!r.ok) { if (r.status === 404) forget(); if (!quiet) C.toast(r.message, 'bad'); return false; }
    doc = r.body;
  }
  adopt(doc);
  C.S.mode = 'project'; C.S.enter = true; C.S.house = null;
  remember(doc.project.id);
  if (C.S.net !== doc.state.network_id || !C.S.topo) await C.loadNetwork(doc.state.network_id, { sample: false });
  else { C.renderAll(true); C.S.scene?.fit(); }
  select(P.sel);
  return true;
}
function adopt(doc) {
  closeReq();
  if (P.doc?.project.id !== doc.project.id) { P.vstates = new Map(); P.grids = new Map(); P.solves = new Map(); P.applied = null; }
  P.focus = null;
  P.addErr = null; P.one = { id: '', kind: 'ev', home: '', kw: '' };
  P.doc = doc; P.viewN = null; P.preview = null; P.ba = 'after';
  P.vstates.set(doc.project.version, doc.state);
  P.sel = doc.state.steps.length - 1;
}
async function reload() {
  const r = await call('GET', `/api/grid-projects/${encodeURIComponent(P.doc.project.id)}`);
  if (!r.ok) { C.toast(r.message, 'bad'); return; }
  adopt(r.body); select(P.sel);
}
async function versionState(n, id = P.doc.project.id, cache = P.vstates) {
  if (!cache.has(n)) {
    const r = await call('GET', `/api/grid-projects/${encodeURIComponent(id)}/versions/${n}`);
    if (!r.ok) throw new Error(r.message);
    cache.set(n, r.body.state);
  }
  return cache.get(n);
}
// The repairs of the grid before and after step i of the shown version: those of the version that made the step and
// of the version before it. The step was made by the oldest version, going back without a gap, that has it unchanged.
async function stepGrid(i) {
  const st = shown(), step = st.steps[i];
  if (step.kind === 'original') return { before: null, after: [], state: null };
  const id = P.doc.project.id, cache = P.vstates;
  const at = n => versionState(n, id, cache);
  const want = JSON.stringify(step);
  let n = shownN();
  while (n > 0 && JSON.stringify((await at(n - 1)).steps[i]) === want) n--;
  const made = i === st.steps.length - 1 ? st : await at(n);
  return { before: n > 0 ? (await at(n - 1)).repairs : null, after: made.repairs, state: made };
}
function grids(i) { return P.grids.get(`${shownN()}|${i}`); }
async function ensureGrids(i) {
  const key = `${shownN()}|${i}`, id = P.doc.project.id;
  if (!P.grids.has(key)) {
    P.grids.set(key, 'loading');
    try { P.grids.set(key, await stepGrid(i)); } catch (e) { P.grids.set(key, { error: e.message }); }
    if (P.doc?.project.id !== id) return;
  }
  if (P.doc?.project.id !== id || key !== `${shownN()}|${P.sel}`) return;
  const g = P.grids.get(key);
  if (g === 'loading' || g.error) return;
  const st = shown();
  ensureHealth(st, g.after);
  if (P.ba === 'before' && g.before) ensureHealth(st, g.before);
  if (isReqStep(P.sel)) {
    ensureRuns(g.state, g.after);
    if (isLatest(i) && !checkOf(g.state, g.after)) runCheck(g.state, g.after);
  }
}
const healthOf = (repairs) => P.health.get(gridKey(shown(), repairs));
// A failed check runs again when it is asked for again.
function ensureHealth(st, repairs) {
  const key = gridKey(st, repairs), had = P.health.get(key);
  if (had && !had.error) { draw(); return; }
  P.health.set(key, 'loading'); draw();
  queue = queue.then(async () => {
    C.busy(true, t('Checking the grid: every case with zero requests, and each repair option…'));
    try {
      P.health.set(key, await C.patientJson('/api/grid-health', C.S.gen, { method: 'POST', headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ network_id: st.network_id, assumption: st.assumption, repairs: flat(repairs) }) }));
    } catch (e) { P.health.set(key, { error: e.message }); C.toast(e.message, 'bad'); }
    finally { C.busy(false); draw(); }
  });
}
function select(i) {
  closeReq(); P.adding = false; P.focus = null;
  P.sel = Math.max(0, Math.min(i, shown().steps.length - 1)); P.preview = null;
  draw(); ensureGrids(P.sel);
  if (shown().steps[P.sel].kind === 'final') ensureResults();
}

/* ---------- saving: every change is a new version ---------- */
// One change at a time: the controls that save are disabled (data-save, disabled while P.saving) until it is done, so a
// double click saves once. Returns what fn returns, or false while another change is being saved.
const dis = () => (P.saving ? 'disabled' : '');
async function lock(fn) {
  if (P.saving) return false;
  P.saving = true; draw();
  try { return await fn(); } finally { P.saving = false; draw(); }
}
// make(state) gives the new state from the newest one (or null: nothing to save). When the project was changed
// elsewhere, the newest version is loaded and the change made again on top of it once, with the same note; only if
// that fails too does the toast say so, and the form or panel the change came from stays open.
async function save(make, note) {
  const id = P.doc.project.id;
  let state = make(P.doc.state);
  for (let tries = 0; state; tries++) {
    C.busy(true, t('Saving…'));
    const r = await call('POST', `/api/grid-projects/${encodeURIComponent(id)}/versions`, { base: current(), note: note.slice(0, 200), state });
    C.busy(false);
    if (P.doc?.project.id !== id) return false;
    if (r.ok) { adopt(r.body); return true; }
    if (r.status !== 409 || r.code !== 'stale_version') { C.toast(r.message, 'bad'); return false; }
    const fresh = await call('GET', `/api/grid-projects/${encodeURIComponent(id)}`);
    if (!fresh.ok) { C.toast(fresh.message, 'bad'); return false; }
    P.doc = fresh.body; P.vstates.set(fresh.body.project.version, fresh.body.state);
    P.sel = Math.min(P.sel, fresh.body.state.steps.length - 1);
    state = tries === 0 && !fresh.body.state.finalized ? make(fresh.body.state) : null;
    if (!state) { C.toast(t('Changed elsewhere — reloaded'), 'check'); draw(); }
  }
  return false;
}
// The cost of each measure of an option: from the single-measure option with that measure, else all on the first.
function measureCosts(h, o) {
  const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
  const single = o.measures.map((m) => h.options.find((x) => x.measures.length === 1 && same(x.measures[0], m))?.cost_eur);
  if (o.measures.length === 1 || single.some((c) => c == null)) return o.measures.map((_, i) => (i === 0 ? o.cost_eur : 0));
  return single;
}
async function useFix(key) {
  const g = grids(P.sel), h = g && healthOf(g.after), o = h?.options?.find((x) => x.key === key);
  if (!o || readOnly()) return;
  const costs = measureCosts(h, o);
  const make = (st) => {
    // As on the server: a transformer size replaces the one the repairs have.
    const kept = o.measures.some((m) => m.kind === 'transformer_size') ? st.repairs.filter((r) => r.measure.kind !== 'transformer_size') : st.repairs;
    return { ...st, repairs: [...kept, ...o.measures.map((m, i) => ({ measure: m, reason: 'grid', cost_eur: costs[i] }))],
      steps: [...st.steps, { n: st.steps.length, kind: 'repair', title: o.title.slice(0, 120), note: '' }] };
  };
  if (await save(make, `Grid repair: ${o.title}`)) {
    C.toast(t('Saved as version {n}.', { n: current() }));
    select(P.doc.state.steps.length - 1);
  }
}
function undoTarget() {
  if (!P.doc || P.viewN != null) return -1;
  let index = current();
  while (index > 0) {
    const restored = /^Restored version (\d+)$/.exec(P.doc.versions[index].note);
    if (!restored || +restored[1] >= index) break;
    index = +restored[1];
  }
  return index - 1;
}
async function restore(n) {
  C.busy(true, t('Saving…'));
  const r = await call('POST', `/api/grid-projects/${encodeURIComponent(P.doc.project.id)}/restore/${n}?base=${current()}`);
  C.busy(false);
  if (!r.ok) { if (r.code === 'stale_version') await reload(); C.toast(r.message, 'bad'); return; }
  adopt(r.body); select(P.sel);
  C.toast(t('Continued from version {n}: saved as version {m}.', { n, m: current() }));
}
async function viewVersion(n) {
  P.preview = null; P.ba = 'after';
  if (n === current()) { P.viewN = null; select(P.doc.state.steps.length - 1); return; }
  const projectId = P.doc.project.id;
  try { await versionState(n); } catch (e) { C.toast(e.message, 'bad'); draw(); return; }
  if (P.doc?.project.id !== projectId) return;
  P.viewN = n; select(P.vstates.get(n).steps.length - 1);
}

/* ---------- finalize, reopen, results and files ---------- */
async function finalize() {
  if (readOnly()) return;
  const make = (st) => ({ ...st, finalized: true, steps: [...st.steps, { n: st.steps.length, kind: 'final', title: 'Finalized', note: '' }] });
  if (await save(make, 'Finalized')) { C.toast(t('Finalized: saved as version {n}.', { n: current() })); select(P.doc.state.steps.length - 1); }
}
// Reopen: a new version that is not finalized, without the Finalized step, so the work goes on from where it was.
async function reopen() {
  if (!isFinal()) return;
  const make = (st) => ({ ...st, finalized: false, steps: st.steps[st.steps.length - 1]?.kind === 'final' ? st.steps.slice(0, -1) : st.steps });
  if (await save(make, 'Reopened')) { C.toast(t('Reopened: saved as version {n}.', { n: current() })); select(P.doc.state.steps.length - 1); }
}
const resultsKey = () => `${P.doc.project.id}|${shownN()}`;
function ensureResults() {
  const key = resultsKey(), had = P.results.get(key), id = P.doc.project.id, n = shownN();
  if (had && !had.error) return;
  P.results.set(key, 'loading'); draw();
  queue = queue.then(async () => {
    C.busy(true, t('Recomputing every step of the project…'));
    try { P.results.set(key, await C.patientJson(`/api/grid-projects/${encodeURIComponent(id)}/results?version=${n}`, C.S.gen)); }
    catch (e) { P.results.set(key, { error: e.message }); C.toast(e.message, 'bad'); }
    finally { C.busy(false); draw(); }
  });
}
const FILES = {
  'pdf-en': [N_('Report, English (PDF)'), (id, n) => `/api/grid-projects/${id}/report.pdf?lang=en&version=${n}`],
  'pdf-de': [N_('Report, German (PDF)'), (id, n) => `/api/grid-projects/${id}/report.pdf?lang=de&version=${n}`],
  powerfactory: [N_('PowerFactory (.zip)'), (id, n) => `/api/grid-projects/${id}/powerfactory.zip?version=${n}&step=${P.sel}&include_diagram=${P.includeDiagram}`],
  xlsx: [N_('Results (.xlsx)'), (id, n) => `/api/grid-projects/${id}/results.xlsx?version=${n}`],
  file: [N_('Project file (.gridform.json)'), (id) => `/api/grid-projects/${id}/export`],
};
// A file of the shown version (the project file has every version); waits while the server runs another calculation.
function download(kind) {
  const f = FILES[kind]; if (!f || !P.doc) return;
  const url = f[1](encodeURIComponent(P.doc.project.id), shownN());
  queue = queue.then(async () => {
    C.busy(true, kind === 'file' ? t('Preparing the project file…') : t('Writing the report…'));
    try {
      let r;
      for (let tries = 0; ; tries++) {
        r = await fetch(url);
        if (r.status !== 409 || tries > 90) break;
        await new Promise((ok) => setTimeout(ok, 1000));
      }
      if (!r.ok) throw new Error((await r.json().catch(() => null))?.error?.message || t('The file could not be written.'));
      const name = /filename="?([^";]+)"?/i.exec(r.headers.get('content-disposition') || '')?.[1] || 'gridform-project';
      const a = Object.assign(document.createElement('a'), { href: URL.createObjectURL(await r.blob()), download: name, hidden: true });
      document.body.append(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    } catch (e) { C.toast(e.message === 'Failed to fetch' ? t('The server could not be reached.') : e.message, 'bad'); }
    finally { C.busy(false); }
  });
}

/* ---------- create and import ---------- */
async function create(form) {
  const name = form.elements.name.value.trim(), net = form.elements.net.value, assumption = form.elements.assumption.value;
  const fail = (msg, field) => { const el = $('pj-err'); if (el) el.innerHTML = `<span class="g" aria-hidden="true">▲</span>${esc(msg)}`; field?.focus(); };
  if (!name) return fail(t('Enter a name.'), form.elements.name);
  const btn = form.querySelector('[type="submit"]'); btn.disabled = true;
  const r = await call('POST', '/api/grid-projects', { name, network_id: net, assumption });
  btn.disabled = false;
  if (!r.ok) return fail(r.message, form.elements.name);
  P.form = { name: '', net: 'simbench_rural3_v1', assumption: 'default' }; P.view = 'list';
  C.toast(t('Created “{name}”: saved as version 0.', { name: r.body.project.name }));
  await open(r.body);
}
async function importFile(file) {
  let data;
  try { data = JSON.parse(await file.text()); } catch { C.toast(t('{file} is not a project file.', { file: file.name }), 'bad'); return; }
  const r = await call('POST', '/api/grid-projects/import', data);
  if (!r.ok) { C.toast(r.status === 422 ? t('{file} is not a valid project file.', { file: file.name }) : r.message, 'bad'); return; }
  C.toast(t('Opened “{name}” from {file}.', { name: r.body.project.name, file: file.name }));
  await open(r.body);
}

async function rename(form) {
  const id = form.dataset.v, name = form.elements.name.value.trim();
  const fail = (msg) => { const el = $('pj-rename-err'); if (el) el.innerHTML = `<span class="g" aria-hidden="true">▲</span>${esc(msg)}`; form.elements.name.focus(); };
  if (!name) return fail(t('Enter a name.'));
  const r = await call('PATCH', `/api/grid-projects/${encodeURIComponent(id)}`, { name });
  if (!r.ok) return fail(r.message);
  if (P.doc?.project.id === id) P.doc = { ...P.doc, project: { ...P.doc.project, name: r.body.project.name } };
  P.renaming = null; C.toast(t('Renamed to “{name}”.', { name: r.body.project.name }));
  await loadList();
  document.querySelector(`[data-act="pj-rename"][data-v="${CSS.escape(id)}"]`)?.focus();
}
async function remove(id) {
  const name = P.list?.find((p) => p.id === id)?.name || '';
  const r = await call('DELETE', `/api/grid-projects/${encodeURIComponent(id)}`);
  if (!r.ok && r.status !== 404) { C.toast(r.message, 'bad'); return; }
  if (P.doc?.project.id === id) { P.doc = null; forget(); }
  P.deleting = null; C.toast(t('Deleted “{name}”.', { name }));
  await loadList();
  document.querySelector('[data-act="pj-new"]')?.focus();
}
async function copyDemo(id) {
  C.busy(true, t('Saving…'));
  const r = await call('POST', `/api/grid-projects/demos/${encodeURIComponent(id)}`);
  C.busy(false);
  if (!r.ok) { C.toast(r.message, 'bad'); return; }
  C.toast(t('Opened a copy of “{name}”: it is your own project now.', { name: t(r.body.project.name) }));
  await open(r.body);
}

/* ---------- requests in the project ---------- */
// The request steps show the requests and the check of all of them together; the other steps show grid health.
const REQ_KINDS = new Set(['requests', 'decision', 'plan']);
function isReqStep(i) {
  const s = shown()?.steps[i], g = grids(i);
  if (!s || !g || g === 'loading' || g.error || !g.state) return false;
  return REQ_KINDS.has(s.kind) || (s.kind === 'repair' && g.state.requests.length > 0);
}
const measuresOf = (repairs) => repairs.map((r) => r.measure);
const mKey = (st, repairs) => JSON.stringify([st.network_id, st.assumption, measuresOf(repairs)]);
const runKey = (st, repairs, r) => JSON.stringify([mKey(st, repairs), r.kind, r.bus_id, r.p_kw, r.q_kvar ?? 0]);
const sortedDecisions = (d) => Object.fromEntries(Object.keys(d).sort().map((k) => [k, d[k]]));
const checkKey = (st, repairs) => JSON.stringify([gridKey(st, repairs), st.requests.map((r) => [r.id, r.kind, r.bus_id, r.p_kw, r.q_kvar ?? 0]), sortedDecisions(st.decisions)]);
const checkOf = (st, repairs) => P.checks.get(checkKey(st, repairs));
const reqRow = (r) => ({ id: r.id, kind: r.kind, bus_id: r.bus_id, p_kw: r.p_kw, q_kvar: r.q_kvar ?? 0 });
const csvOf = (rows, id) => `id,kind,bus,p_kw,q_kvar\n${rows.map((r, i) => `${id(r, i)},${r.kind},${r.bus_id},${r.p_kw},${r.q_kvar ?? 0}`).join('\n')}\n`;
const batchUrl = (st, repairs, file) => `/api/batch?filename=${encodeURIComponent(file)}&network=${encodeURIComponent(st.network_id)}&applied=${encodeURIComponent(JSON.stringify(measuresOf(repairs)))}&assumption=${encodeURIComponent(st.assumption)}`;
// /api/batch with a file body; waits while the server runs another calculation, as patientJson does.
async function batchCall(url, body) {
  for (let tries = 0; ; tries++) {
    let r, j = null;
    try { r = await fetch(url, { method: 'POST', body }); j = await r.json().catch(() => null); } catch { return { ok: false, message: t('The server could not be reached.') }; }
    if (r.status === 409 && tries < 90) { await new Promise((ok) => setTimeout(ok, 1000)); continue; }
    return { ok: r.ok, status: r.status, body: j, message: j?.error?.message || t('The server answered {status}.', { status: r.status }), rows: j?.error?.details || [] };
  }
}
function keepRuns(st, repairs, rows, res, idOf) {
  P.bases.set(mKey(st, repairs), { base: res.base, limits: res.limits, meta: res.meta, verdict_label: res.verdict_label });
  rows.forEach((r, i) => { const v = res.variants[idOf(r, i)]; if (v) P.runs.set(runKey(st, repairs, r), v); });
}
// Every request of the step alone on the step's grid (the project's repairs applied to baseline and proposal).
function ensureRuns(st, repairs) {
  const missing = st.requests.filter((r) => !P.runs.has(runKey(st, repairs, r)));
  const mk = mKey(st, repairs), busyKey = `runs|${checkKey(st, repairs)}`;
  if ((!missing.length && P.bases.has(mk)) || P.checks.get(busyKey) === 'loading') return;
  const rows = missing.length ? missing : st.requests.slice(0, 1);
  P.checks.set(busyKey, 'loading'); draw();
  queue = queue.then(async () => {
    C.busy(true, t('Checking each request alone on the project’s grid…'));
    try {
      for (let i = 0; i < rows.length; i += 50) {
        const part = rows.slice(i, i + 50), idOf = (_, k) => `R${k + 1}`;
        const r = await batchCall(batchUrl(st, repairs, 'project.csv'), csvOf(part, idOf));
        if (!r.ok) throw new Error(r.message);
        keepRuns(st, repairs, part, r.body, idOf);
      }
      P.checks.delete(busyKey);
    } catch (e) { P.checks.set(busyKey, { error: e.message }); C.toast(e.message, 'bad'); }
    finally { C.busy(false); draw(); }
  });
}
// A decided request as the device it connects (as health._device): reject connects nothing, limit_power its kw,
// dim_14a 4.2 kW without reactive power, as_is what was requested.
function decidedDevice(r, d) {
  if (!d || d.key === 'reject') return null;
  const p = d.key === 'limit_power' ? d.kw : d.key === 'dim_14a' ? DIM_KW : r.p_kw;
  const q = d.key === 'dim_14a' ? 0 : (r.q_kvar ?? 0) * p / Math.max(r.p_kw, 1e-9);
  return { id: r.id, kind: r.kind, bus_id: r.bus_id, p_kw: p, q_kvar: q };
}
// The other requests already decided, at their decided power: the request panel's Fixes, Cost, Decide, Rules and Day
// send them as existing. Undecided requests are left out.
const decidedOthers = (st, id) => st.requests.filter((r) => r.id !== id).map((r) => decidedDevice(r, st.decisions[r.id])).filter(Boolean);
// The step's requests as the batch the request panel reads, or null while a run is missing.
function batchFor(st, repairs) {
  const mk = mKey(st, repairs), meta = P.bases.get(mk), key = JSON.stringify([mk, st.requests.map((r) => runKey(st, repairs, r)), sortedDecisions(st.decisions)]);
  if (!meta || st.requests.some((r) => !P.runs.has(runKey(st, repairs, r)))) return null;
  if (!P.batches.has(key)) {
    const variants = Object.fromEntries(st.requests.map((r) => [r.id, { ...P.runs.get(runKey(st, repairs, r)), existing: decidedOthers(st, r.id) }]));
    P.batches.set(key, { ...meta, variants, order: st.requests.map((r) => r.id), errors: [], mode: 'independent', project: true, assumption: st.assumption, fixes: {}, day: {} });
  }
  return P.batches.get(key);
}
function runCheck(st, repairs) {
  const key = checkKey(st, repairs);
  if (P.checks.get(key) === 'loading' || !st.requests.length) return;
  P.checks.set(key, 'loading'); draw();
  queue = queue.then(async () => {
    C.busy(true, t('Checking all requests together…'));
    try {
      P.checks.set(key, await C.patientJson('/api/grid-check', C.S.gen, { method: 'POST', headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ network_id: st.network_id, assumption: st.assumption, repairs: flat(repairs), requests: st.requests.map(reqRow), decisions: st.decisions }) }));
    } catch (e) { P.checks.set(key, { error: e.message }); C.toast(e.message, 'bad'); }
    finally { C.busy(false); draw(); }
  });
}

/* ---------- solving the requests together (guided joint planning) ---------- */
// What a solve depends on, as the server's input hash: the state without its steps and its finalized flag.
const inputKey = (st) => JSON.stringify([st.network_id, st.assumption, st.repairs, st.requests.map(reqRow), sortedDecisions(st.decisions)]);
const sleep = (ms) => new Promise((ok) => setTimeout(ok, ms));
// "Solve these problems": a background job for the newest version. Requests that already have a decision but cause a
// new problem are sent in reopen, so they are solved again with the others.
async function solve() {
  const st = P.doc.state, id = P.doc.project.id, version = current(), key = inputKey(st);
  if (readOnly() || RUNNING.has(P.solves.get(key)?.state)) return;
  const pending = new Set(st.requests.filter(r => !st.decisions[r.id]).map(r => r.id));
  const fresh = freshOf(checkOf(st, st.repairs));
  const reopen = [...new Set(fresh.flatMap((p) => p.caused_by || []))].filter((rid) => st.decisions[rid]);
  reopen.forEach(id => pending.add(id));
  if (pending.size > MAX_OPEN_REQUESTS) { C.toast(t('Review open requests individually before solving a group of up to 12. All saved requests stay in the joint check.'), 'check'); return; }
  const rec = { project: id, version, key, job: null, state: 'starting', progress: null, result: null, error: null, code: null };
  P.solves.set(key, rec); P.focus = null; draw();
  const url = `/api/grid-projects/${encodeURIComponent(id)}/solve`;
  const r = await call('POST', url, reopen.length ? { version, reopen } : { version });
  if (P.solves.get(key) !== rec) return;
  if (!r.ok) {
    Object.assign(rec, { state: 'failed', error: r.message, code: r.code });
    if (r.code === 'stale_version' && P.doc?.project.id === id) await reload();
    draw(); return;
  }
  Object.assign(rec, { job: r.body.job, state: 'queued' });
  draw();
  poll(rec);
}
// About every second until the job ends; the progress bar is updated in place, a new state re-renders the panel.
async function poll(rec) {
  let misses = 0;
  while (P.solves.get(rec.key) === rec && RUNNING.has(rec.state)) {
    await sleep(1000);
    if (P.solves.get(rec.key) !== rec || !RUNNING.has(rec.state)) return;
    const r = await call('GET', `/api/grid-projects/${encodeURIComponent(rec.project)}/solve/${encodeURIComponent(rec.job)}`);
    if (P.solves.get(rec.key) !== rec || !RUNNING.has(rec.state)) return;
    if (!r.ok) {
      if (r.status === 0 && ++misses < 30) continue;   // the server could not be reached: try again for a while
      Object.assign(rec, { state: 'failed', error: r.message, code: r.code }); break;
    }
    misses = 0;
    const was = rec.state;
    Object.assign(rec, { state: r.body.state, progress: r.body.progress || null, result: r.body.result || null, error: r.body.error || null });
    if (rec.state !== was || !document.querySelector('#right [data-pj-solving]')) { if (P.doc?.project.id === rec.project) draw(); continue; }
    const bar = document.querySelector('#right [data-pj-solve-bar]'), text = document.querySelector('#right [data-pj-solve-text]'), pct = progressPct(rec);
    if (bar && pct != null) { bar.style.width = `${pct}%`; bar.parentElement.classList.remove('run'); }
    if (text) text.textContent = progressText(rec);
  }
  if (P.doc?.project.id === rec.project) draw();
}
async function cancelSolve(key) {
  const rec = P.solves.get(key);
  if (!rec || !RUNNING.has(rec.state)) return;
  rec.state = 'cancelled'; draw();
  if (rec.job) await call('DELETE', `/api/grid-projects/${encodeURIComponent(rec.project)}/solve/${encodeURIComponent(rec.job)}`);
}
// "Use this plan": the server saves the plan as one new version (one Undo removes it); the joint check runs again.
async function usePlan(group, i) {
  if (locked()) return false;
  const st = P.doc.state, id = P.doc.project.id, rec = P.solves.get(inputKey(st)), plan = rec?.result?.[group]?.[i];
  if (!plan || rec.state !== 'done') return false;
  C.busy(true, t('Saving…'));
  const r = await call('POST', `/api/grid-projects/${encodeURIComponent(id)}/apply-plan`, { job: rec.job, plan: i, group, base: current() });
  C.busy(false);
  if (P.doc?.project.id !== id) return false;
  if (!r.ok) {
    if (r.code === 'stale_result' || r.code === 'job_not_done') Object.assign(rec, { state: 'failed', error: r.message, code: r.code, result: null });
    if (r.code === 'stale_version') await reload();
    C.toast(r.message, 'bad'); draw();
    return false;
  }
  P.applied = { version: r.body.project.version, plan };
  adopt(r.body);
  C.toast(t('Plan used: saved as version {n}. Checking all requests together again…', { n: current() }));
  select(P.doc.state.steps.length - 1);
  return true;
}
// The map's highlight for the clicked problem (the element and the homes of the requests causing it) or the plan
// shown on the map (its measures and the homes that get less power).
function highlight(g) {
  const f = P.focus, st = g.state;
  if (!f || !isReqStep(P.sel)) return null;
  const ck = checkOf(st, g.after), fresh = freshOf(ck), home = (id) => st.requests.find((r) => r.id === id);
  if (f.type === 'prob') {
    const p = fresh[f.i];
    if (!p) return null;
    const homes = (p.caused_by || []).map(home).filter(Boolean).map((r) => ({ bus: r.bus_id, text: reqName(r) }));
    const lines = p.kind === 'line_loading' ? [p.element] : [];
    const line = lines.length && C.S.topo?.lines.find((l) => l.id === p.element);
    if (p.kind.startsWith('voltage') && !homes.some((o) => o.bus === p.element)) homes.unshift({ bus: p.element, text: value(p.kind, p.value) });
    const focus = line ? line.to : p.kind.startsWith('voltage') ? p.element : C.S.topo?.station?.lv_bus;
    return { lines, homes, focus, measures: [] };
  }
  const plan = P.solves.get(inputKey(st))?.result?.[f.group]?.[f.i];
  if (!plan) return null;
  const homes = Object.entries(plan.decisions).filter(([, d]) => d.delivered_kw < d.requested_kw - 1e-6)
    .map(([id, d]) => ({ id, d, r: home(id) })).filter((x) => x.r).map(({ d, r }) => ({ bus: r.bus_id, text: `${num(d.requested_kw, d.requested_kw % 1 ? 1 : 0)} → ${num(d.delivered_kw, 1)} kW` }));
  const ms = plan.measures.map((m) => m.measure), to = ms.find((m) => m.to_bus)?.to_bus;
  return { lines: [], homes, focus: to || homes[0]?.bus || C.S.topo?.station?.lv_bus, measures: ms };
}
function focusMap() {
  const g = grids(P.sel), hl = g?.state && highlight(g);
  if (hl?.focus) C.S.scene?.focus(hl.focus, 600);
}
function toRequests() {
  const h = document.getElementById('pj-reqs-h');
  if (!h) return;
  h.scrollIntoView({ block: 'start', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
  (document.querySelector('#right .pj-reqs [data-act="pj-req"]:not([disabled])') || h).focus({ preventScroll: true });
}

// Adding: the demo list, a file or one request, read by the server's request-list parser and checked alone on the
// project's grid in the same call. Saved as one new version; an id the project already has is refused, not renamed.
async function addRequests(body, filename, source) {
  const st = P.doc.state, repairs = st.repairs;
  P.addErr = null; draw();
  C.busy(true, t('Reading and checking the new requests…'));
  const r = await batchCall(batchUrl(st, repairs, filename), body);
  C.busy(false);
  if (!r.ok) { P.addErr = { msg: r.message, rows: (r.rows || []).filter((x) => x.row) }; draw(); return false; }
  const res = r.body, ids = Object.keys(res.variants);
  const added = ids.map((id) => { const v = res.variants[id]; return { id, kind: v.kind, bus_id: v.bus, p_kw: v.p, q_kvar: v.q ?? 0 }; });
  keepRuns(st, repairs, added, res, (x) => x.id);
  const title = added.length === 1 ? '1 request added' : `${added.length} requests added`;
  const make = (now) => {
    const have = new Set(now.requests.map((x) => x.id)), clash = ids.filter((id) => have.has(id));
    if (clash.length) { P.addErr = { msg: t('These ids are already in the project: {ids}. Nothing was added.', { ids: clash.join(', ') }), rows: [] }; draw(); return null; }
    if (now.requests.length + ids.length > MAX_REQUESTS) { P.addErr = { msg: t('A project takes at most {n} requests.', { n: MAX_REQUESTS }), rows: [] }; draw(); return null; }
    return { ...now, requests: [...now.requests, ...added], steps: [...now.steps, { n: now.steps.length, kind: 'requests', title, note: source.slice(0, 300) }] };
  };
  if (!(await save(make, `${title}: ${source}`))) return false;
  P.skipped = res.errors || []; P.adding = false; P.one = { id: '', kind: 'ev', home: '', kw: '' };
  C.toast(t('Saved as version {n}.', { n: current() }) + (P.skipped.length ? ' ' + t(P.skipped.length > 1 ? '{n} rows skipped' : '{n} row skipped', { n: P.skipped.length }) : ''), P.skipped.length ? 'check' : '');
  select(P.doc.state.steps.length - 1);
  return true;
}
async function addDemo() {
  const st = P.doc.state, file = C.samples[st.network_id];
  if (!file) { C.toast(t('There is no demo request list for this network.'), 'check'); return; }
  let text;
  try { const r = await fetch(`/${file}`); if (!r.ok) throw new Error(); text = await r.text(); } catch { C.toast(t('The demo requests could not be loaded.'), 'bad'); return; }
  await addRequests(text, file, `Demo requests (${file})`);
}
const ID_RE = /^[A-Za-z0-9_-]{1,24}$/;   // as the request-list parser keeps them
function addOne(form) {
  const f = form.elements, id = f.rid.value.trim(), home = f.home.value.trim(), kw = f.kw.value.trim().replace(',', '.');
  P.one = { id, kind: f.kind.value, home, kw };
  const fail = (msg, el) => { P.addErr = { msg, rows: [] }; draw(); document.getElementById(el)?.focus(); };
  if (!ID_RE.test(id)) return fail(t('The id has 1 to 24 letters, digits, - or _.'), 'pj-one-id');
  if (P.doc.state.requests.some((r) => r.id === id)) return fail(t('These ids are already in the project: {ids}. Nothing was added.', { ids: id }), 'pj-one-id');
  if (!/^\d{1,3}$/.test(home)) return fail(t('Enter the home number, for example 24.'), 'pj-one-home');
  if (!Number.isFinite(+kw) || !(+kw > 0)) return fail(t('Enter the power in kW, above zero.'), 'pj-one-kw');
  if (+kw > 250) return fail(t('Enter at most 250 kW per request.'), 'pj-one-kw');
  const bus = C.S.topo?.buses.find(b => b.kind === 'home' && b.id.split('_').at(-1) === home);
  if (!bus) return fail(t('Select a home on this network.'), 'pj-one-home');
  const request = { id, kind: f.kind.value, bus_id: bus.id, p_kw: +kw, q_kvar: 0 };
  const note = `${id} · ${request.kind.toUpperCase()} ${+kw} kW · ${bus.id}`;
  lock(async () => {
    const saved = await save(st => {
      if (st.requests.some(r => r.id === id) || st.requests.length >= MAX_REQUESTS) {
        fail(t('Request list changed or full. Check the list and request id.'), 'pj-one-id');
        return null;
      }
      return { ...st, requests: [...st.requests, request], steps: [...st.steps,
        { n: st.steps.length, kind: 'requests', title: '1 request added', note }] };
    }, note);
    if (saved) {
      P.skipped = [];
      select(P.sel);
      C.toast(t('Saved as version {n}.', { n: current() }));
    }
  });
}
async function removeRequest(id) {
  const title = `Request ${id} removed`;
  const make = (st) => {
    if (!st.requests.some((r) => r.id === id)) return null;
    const decisions = { ...st.decisions };
    delete decisions[id];
    return { ...st, requests: st.requests.filter((r) => r.id !== id), decisions, steps: [...st.steps, { n: st.steps.length, kind: 'requests', title, note: '' }] };
  };
  if (await save(make, title)) { C.toast(t('Saved as version {n}.', { n: current() })); select(P.doc.state.steps.length - 1); }
}

// The request panel: the app's own panel (Why, Fixes, Cost, Rules, Day, Evidence) on the step's batch. It takes
// S.batch and the selection from the app while open and gives them back on close.
export const requestOpen = () => C.S.mode === 'project' && !!P.req;
// The workspace views of a project (one-workflow spec, decision 3). The choice is kept per project for this page load.
// Labels have the context key 'Map|view' etc.; English shows the word before the bar.
export const VIEWS = [['map', N_('Map|view')], ['capacity', N_('Capacity|view')], ['grid', N_('Grid data|view')], ['evidence', N_('Evidence|view')]];
export const viewLabel = (k) => { const key = VIEWS.find((x) => x[0] === k)[1], v = t(key); return v === key ? key.split('|')[0] : v; };
export const workView = () => (C.S.mode === 'project' && P.doc ? P.views.get(P.doc.project.id) || 'map' : 'map');
export function setWorkView(v) {
  if (!P.doc || !VIEWS.some(([k]) => k === v) || v === workView()) return;
  P.views.set(P.doc.project.id, v); P.dlOpen = false;
  C.viewChanged(v);
}
// The grid the Grid data view shows: the selected step of the shown version.
export const stepRef = () => (C.S.mode === 'project' && P.doc && shown() ? { id: P.doc.project.id, version: shownN(), step: P.sel, title: srvTitle(shown().steps[P.sel]), kind: stepKind(shown().steps[P.sel]) } : null);
function openReq(id) {
  const g = grids(P.sel), b = g && g.state && batchFor(g.state, g.after);
  if (!b?.variants[id]) return;
  const S = C.S;
  if (!P.swap) P.swap = { net: S.net, batch: S.batch, sel: S.sel, fixes: S.fixes, day: S.day, tab: S.tab, scen: S.scen, load: S.load, preview: S.preview };
  P.req = id; P.reqState = g.state; P.reqRepairs = g.after;
  Object.assign(S, { batch: b, sel: id, fixes: b.fixes, day: b.day, preview: null, tab: 'why', scen: 'auto', load: null, enter: true });
  C.renderAll(true);
  S.scene?.focus(b.variants[id].bus, 700);
  document.querySelector('#right [data-act="pj-req-back"]')?.focus();
}
function closeReq() {
  if (!P.swap) { P.req = null; return; }
  const w = P.swap, S = C.S;
  P.req = null; P.swap = null;
  Object.assign(S, { batch: w.net === S.net ? w.batch : null, sel: w.net === S.net ? w.sel : null, fixes: w.fixes, day: w.day, tab: w.tab, scen: w.scen, load: w.load, preview: w.preview });
}
const MEASURE = {
  tap_step: (m) => t(m.steps < 0 ? 'transformer tap {n} step up (raises voltages)' : 'transformer tap {n} step down (lowers voltages)', { n: Math.abs(m.steps) }),
  parallel_cable: (m) => t('second cable to {bus}', { bus: busName(m.to_bus) }),
  transformer_size: (m) => t('transformer {kva} kVA', { kva: m.sn_kva }),
};
export const measureText = (m) => MEASURE[m.kind]?.(m) || m.kind;
// Above the request panel: back to the step, and the grid the panel is calculated on.
export function requestTop() {
  if (!requestOpen()) return '';
  const ms = measuresOf(P.reqRepairs || []);
  const grid = ms.length ? t('Calculated alone on the project’s grid with its repairs: {list}.', { list: ms.map(measureText).join(', ') }) : t('Calculated alone on the project’s grid, which has no repairs yet.');
  const ex = decidedOthers(P.reqState, P.req), ids = ex.map((x) => x.id).join(', ');
  const withDecided = ex.length ? ' ' + t(ex.length === 1 ? 'Fixes, Cost, Rules and Day: checked with the 1 request already decided ({ids}).' : 'Fixes, Cost, Rules and Day: checked with the {n} requests already decided ({ids}).', { n: ex.length, ids }) : '';
  const r = P.reqState.requests.find((x) => x.id === P.req), d = P.reqState.decisions[P.req];
  const decided = d && r ? `<p class="pj-decided small" data-pj-decided><span class="g ok" aria-hidden="true">✓</span>${esc(t('Decided: {d}. The figures below are for the requested {p} kW alone.', { d: decisionText(d), p: num(r.p_kw, r.p_kw % 1 ? 1 : 0) }))}</p>` : '';
  return `<div class="pj-reqtop"><button class="btn ghost pj-back" data-act="pj-req-back"><span aria-hidden="true">←</span>${t('Back to the step')}</button>
    <p class="pj-ctx small" data-pj-ctx>${esc(grid)}<span data-pj-existing>${esc(withDecided)}</span></p>${decided}</div>`;
}
// Decisions in a project: one record per request in the state, saved as a new version.
function decisionRec(id) {
  const d = P.reqState?.decisions[id]; if (!d) return null;
  const r = P.reqState.requests.find((x) => x.id === id);
  return { key: d.key, kw: d.kw ?? r?.p_kw ?? 0, cost: 0, measures: [], at: '' };
}
function locked() { return readOnly() || !isLatest(P.sel); }
const kwText = (v) => `${Math.round(v * 10) / 10} kW`;
// A Decide option (or a fix) as the project's decision: limit_power and dim_14a limit the device; an option with grid
// measures accepts the request as is and adds the measures to the repairs.
function decisionFor(rec, p) {
  const key = { dim: 'dim_14a', tap: 'tap_step' }[rec.key] || rec.key;
  if (key === 'reject') return { key: 'reject', kw: null };
  if (key === 'dim_14a') return { key: 'dim_14a', kw: DIM_KW };
  if ((key === 'limit_power' || key === 'tap_and_limit') && rec.kw < p) return { key: 'limit_power', kw: Math.round(rec.kw * 10) / 10 };
  return { key: 'as_is', kw: null };
}
function decisionTitle(id, d) {
  return { as_is: `${id}: accept as is`, reject: `${id}: reject`, limit_power: `${id}: limit to ${kwText(d.kw)}`, dim_14a: `${id}: §14a dimming to ${kwText(DIM_KW)}` }[d.key];
}
async function decide(id, rec) {
  if (locked()) { C.toast(t('This step is read only. Open the last step to decide.'), 'check'); return false; }
  const req = P.doc.state.requests.find((r) => r.id === id);
  if (!req) { C.toast(t('{id} is no longer in the project.', { id }), 'bad'); return false; }
  const d = decisionFor(rec, req.p_kw), added = rec.measures || [], grid = added.length > 0;
  const title = grid ? `${String(rec.title || added.map((m) => m.kind).join(', ')).slice(0, 100)} for ${id}` : decisionTitle(id, d);
  const make = (st) => {
    if (!st.requests.some((r) => r.id === id)) return null;
    // The repairs an earlier decision for this request added go with it; the new decision brings its own.
    let repairs = st.repairs.filter((r) => r.for_request !== id);
    // As with a grid repair: a transformer size replaces the one the repairs have; a tap step adds to the one they have.
    added.forEach((m, i) => {
      const old = m.kind === 'tap_step' && repairs.find((r) => r.measure.kind === 'tap_step');
      if (old) { repairs = repairs.map((r) => (r === old ? { ...r, measure: { ...r.measure, steps: r.measure.steps + m.steps } } : r)); return; }
      if (m.kind === 'transformer_size') repairs = repairs.filter((r) => r.measure.kind !== 'transformer_size');
      repairs.push({ measure: m, reason: 'requests', cost_eur: i === 0 ? (+rec.cost || 0) : 0, for_request: id });
    });
    return { ...st, repairs, decisions: { ...st.decisions, [id]: d },
      steps: [...st.steps, { n: st.steps.length, kind: grid || repairs.length !== st.repairs.length ? 'repair' : 'decision', title: title.slice(0, 120), note: '' }] };
  };
  if (!(await save(make, `Decision: ${title}`))) return false;
  C.toast(t('Saved as version {n}.', { n: current() }));
  select(P.doc.state.steps.length - 1);
  return true;
}
// Remove a repair from the project: a new version without it (a decision that relied on it stays as it is).
async function removeRepair(key) {
  const repair = JSON.parse(key), m = repair.measure;
  const what = `${m.kind.replace(/_/g, ' ')}${m.to_bus ? ` to ${m.to_bus}` : ''}${m.sn_kva ? ` ${m.sn_kva} kVA` : ''}${m.steps ? ` ${m.steps} step` : ''}`;
  const title = `Repair removed: ${what}`;
  const make = (st) => {
    const i = st.repairs.findIndex((r) => JSON.stringify(r) === key);
    if (i < 0) return null;
    return { ...st, repairs: st.repairs.filter((_, k) => k !== i), steps: [...st.steps, { n: st.steps.length, kind: 'repair', title: title.slice(0, 120), note: '' }] };
  };
  if (await save(make, title)) { C.toast(t('Saved as version {n}.', { n: current() })); select(P.doc.state.steps.length - 1); }
}

/* ---------- labels ---------- */
const netName = (id) => { const n = NETS.find((x) => x[0] === id); return n ? t(n[1]) : (C.networks[id]?.label || id); };
const assumeName = (a) => t(ASSUME[a]?.[0] || a);
const eur = (v) => (v == null ? '—' : `${num(v, 0)} €`);
const totalCost = (repairs) => (repairs.some((r) => r.cost_eur == null) ? null : repairs.reduce((a, r) => a + r.cost_eur, 0));
function ago(iso) {
  const s = (Date.parse(iso) - Date.now()) / 1000, rt = new Intl.RelativeTimeFormat(getLang() === 'de' ? 'de' : 'en', { numeric: 'auto' });
  for (const [unit, n] of [['day', 86400], ['hour', 3600], ['minute', 60]]) if (Math.abs(s) >= n) return rt.format(Math.round(s / n), unit);
  return t('just now');
}
const stepTitle = (s) => (s.kind === 'original' ? t('Original grid') : s.kind === 'final' ? t('Finalized') : s.title);
// A step's title as saved (in English, server data) is marked srv; the first and the final step are translated.
const srvTitle = (s) => (s.kind === 'original' || s.kind === 'final' ? esc(stepTitle(s)) : `<span class="srv">${esc(stepTitle(s))}</span>`);
const stepKind = (s) => (s.kind === 'plan' ? ((k) => { const v = t(k); return v === k ? 'Plan' : v; })('Plan|step') : t({ original: N_('Starting point'), repair: N_('Grid repair'), requests: N_('Requests added'), decision: N_('Decision'), final: N_('Final') }[s.kind]));
function elementName(kind, id) {
  if (kind === 'line_loading') return t('Cable {n}', { n: String(id).replace(/^line_/, '') });
  if (kind === 'transformer_loading') return t('Substation transformer');
  return busName(String(id));
}
// Near a limit: 4 decimals in p.u., 1 decimal in %.
const value = (kind, v) => (kind.startsWith('voltage') ? `${num(v, 4)} p.u.` : `${num(v, 1)} %`);
const caseText = (p) => t('{case} · {p} % household load', { case: t(CASES[p.case] || p.case), p: Math.round(p.load_multiplier * 100) });
const enNote = () => (getLang() === 'de' ? `<p class="mu small">${t('Explanations from the calculation engine are shown in English.')}</p>` : '');

/* ---------- header bar ---------- */
export function renderBar() {
  const el = $('pjbar'); if (!el) return;
  const nav = $('pj-nav'); if (nav) nav.hidden = !Account.status().on;
  el.hidden = !(C.S.mode === 'project' && P.doc);
  // The project's views, in the header's first row next to Projects: the bar below keeps to one line.
  const views = $('pjviews');
  if (views) {
    views.hidden = el.hidden;
    views.innerHTML = el.hidden ? '' : `<div class="seg pj-views" role="group" aria-label="${esc(t('Project view'))}">${VIEWS.map(([k]) => `<button data-act="pj-view" data-v="${k}" aria-pressed="${workView() === k}">${viewLabel(k)}</button>`).join('')}</div>`;
  }
  if (el.hidden) { el.innerHTML = ''; return; }
  const p = P.doc.project, st = shown() || P.doc.state;
  const save = P.saving ? `<span class="pj-save" role="status">${t('Saving…')}</span>` : P.preview ? `<span class="pj-save check"><span class="g" aria-hidden="true">◆</span>${t('Preview, not saved')}</span>`
    : P.viewN != null ? `<span class="pj-save check"><span class="g" aria-hidden="true">◆</span>${t('Version {n} · read only', { n: P.viewN })}</span>`
    : isFinal() ? `<span class="pj-save ok pj-finalized"><span class="g" aria-hidden="true">●</span>${t('Finalized · version {n}', { n: p.version })}</span>`
    : `<span class="pj-save ok"><span class="g" aria-hidden="true">●</span>${t('Saved · version {n}', { n: p.version })}</span>`;
  const menu = `<div class="pj-dl-wrap"><button class="btn ghost" data-act="pj-dl-menu" aria-haspopup="menu" aria-expanded="${P.dlOpen}" aria-controls="pj-dl-menu">${t('Download')}<span class="caret" aria-hidden="true">▾</span></button>
    <div class="pop-menu" id="pj-dl-menu" role="menu" aria-label="${esc(t('Download'))}" ${P.dlOpen ? '' : 'hidden'}><label class="pj-native-option small"><input id="pj-native-diagram" type="checkbox" ${P.includeDiagram ? 'checked' : ''}>${t('Include native single-line diagram')}</label>${Object.entries(FILES).map(([k, [label]]) => `<button role="menuitem" data-act="pj-dl" data-v="${k}">${t(label)}</button>`).join('')}</div></div>`;
  const fin = readOnly() ? '' : `<button class="btn pj-fin" data-act="pj-finalize" data-save title="${esc(t('Finalize project'))}" ${dis()}>${t('Finalize')}</button>`;
  const opts = [...P.doc.versions].reverse().map((v) => `<option value="${v.n}" ${v.n === shownN() ? 'selected' : ''}>${esc(t(v.n === p.version ? 'Version {n} (newest)' : 'Version {n}', { n: v.n }))} · ${esc(v.note)}</option>`).join('');
  el.innerHTML = `<button class="btn ghost pj-back" data-act="mode" data-v="projects"><span aria-hidden="true">←</span>${t('Projects')}</button>
    <h1 class="pj-name" title="${esc(p.name)}">${esc(p.name)}</h1>
    <span class="tag pj-chip" title="${esc(t('Load assumption'))}"><span class="sr">${t('Load assumption')}: </span>${esc(assumeName(st.assumption))}</span>
    <span class="mu small pj-net">${esc(netName(st.network_id))}</span>
    <label class="pj-ver"><span class="pj-ver-l">${t('History')}</span> <select id="pj-ver" aria-label="${esc(t('Version'))}">${opts}</select></label>
    ${save}<button class="btn ghost" data-act="pj-undo" title="Ctrl+Z" ${undoTarget() < 0 || P.saving ? 'disabled' : ''}>${t('Undo')}</button><span class="pj-bar-acts">${menu}${fin}</span>`;
}

/* ---------- Projects page ---------- */
const HOW = [
  [N_('Original grid'), N_('The grid is checked with no requests.')],
  [N_('Grid repairs'), N_('Fix what the grid already breaks.')],
  [N_('Requests'), N_('Add the connection requests and check them together.')],
  [N_('Decisions'), N_('Approve, limit, dim or reject each request.')],
  [N_('Report'), N_('Finalize, then download the report and the project file.')],
];
function leftProjects() {
  const how = `<div class="ph sub"><h3>${t('How a project goes')}</h3></div>
    <ol class="pj-how">${HOW.map(([h, x], i) => `<li><span class="num pj-n" aria-hidden="true">${i}</span><span><b>${t(h)}</b><span class="mu">${t(x)}</span></span></li>`).join('')}</ol>`;
  if (!P.on) return `<div class="ph"><h2>${t('Projects')}</h2></div><p class="mu">${t('Projects need an account, and accounts are switched off on this server.')}</p>${how}`;
  if (!P.user) return `<div class="ph"><h2>${t('Projects')}</h2></div>
    <p class="lead">${t('Sign in to keep projects')}</p>
    <p class="mu">${t('Every grid study is a project in your account. Sign in, or create an account, to start one.')}</p>
    <div class="actions-row pj-acts"><button class="btn pri" data-act="acct-signin">${t('Sign in')}</button></div>${how}`;
  return `<div class="ph"><h2>${t('Projects')}</h2></div>
    <p class="mu">${t('A project keeps one grid study from the first check to the report. Every change is saved as a new version, so nothing is lost.')}</p>
    <div class="actions-row pj-acts"><button class="btn pri" data-act="pj-new">${t('New project')}</button>
    <label class="btn" tabindex="0" data-pj-file>${t('Open project file')}<input type="file" accept=".json,application/json" hidden data-pj-import></label></div>${how}`;
}
function rightProjects() {
  if (!P.on || !P.user) return `<div class="head"><div class="eyebrow">${t('Projects')}</div><h2>${t('Sign in to keep projects')}</h2></div>
    <p>${t('A project saves every step of a grid study as a version: the grid’s own problems, its repairs, the requests and the decisions.')}</p>`;
  if (P.view === 'new') return newForm();
  const head = `<div class="head"><div class="eyebrow">${t('Signed in as {u}', { u: esc(P.user.username) })}</div><h2>${t('Your projects')}</h2></div>`;
  if (!P.list) return `${head}<div class="loading"><i></i><p>${t('Loading your projects…')}</p></div>`;
  const err = P.listErr ? `<p class="ferr bad" role="alert"><span class="g" aria-hidden="true">▲</span>${esc(P.listErr)}</p>` : '';
  const recent = P.list.find(p => p.id === stored()) || P.list[0];
  const resume = recent ? `<button class="btn pri" data-act="pj-open" data-v="${esc(recent.id)}">${t('Continue project')} · ${esc(recent.name)}</button>` : '';
  const mine = !P.list.length ? `<div class="empty-state"><p class="lead">${t('No projects yet.')}</p><p class="mu">${t('Start one with New project, open a project file, or open a copy of a demo project below.')}</p></div>`
    : `<ul class="pj-list">${P.list.map(projectCard).join('')}</ul>`;
  return `${head}${err}${resume}${mine}${demosHtml()}`;
}
function projectCard(p) {
  const meta = `<span class="mu small">${esc(netName(p.network_id))} · <span class="tag pj-chip">${esc(assumeName(p.assumption))}</span></span>`;
  if (P.renaming === p.id) return `<li class="pj-card"><form class="pj-rename" data-form="pj-rename" data-v="${esc(p.id)}" novalidate>
    <div class="fld"><label for="pj-rename-name">${t('New name for {name}', { name: esc(p.name) })}</label><input id="pj-rename-name" name="name" maxlength="80" autocomplete="off" value="${esc(P.renameText)}" aria-describedby="pj-rename-err"></div>
    <p class="ferr bad" id="pj-rename-err" role="alert"></p>
    <div class="actions-row pj-acts"><button class="btn pri" type="submit">${t('Save name')}</button><button class="btn" type="button" data-act="pj-rename-cancel" data-v="${esc(p.id)}">${t('Cancel')}</button></div></form></li>`;
  if (P.deleting === p.id) return `<li class="pj-card pj-del" role="group" aria-label="${esc(t('Delete {name}', { name: p.name }))}">
    <div class="pj-main"><h3>${esc(p.name)}</h3><p class="bad pj-del-q"><span class="g" aria-hidden="true">▲</span>${t('Delete this project and all its versions? This cannot be undone.')}</p></div>
    <div class="actions-row pj-acts"><button class="btn danger" data-act="pj-del-yes" data-v="${esc(p.id)}">${t('Delete project')}</button><button class="btn" data-act="pj-del-no" data-v="${esc(p.id)}">${t('Cancel')}</button></div></li>`;
  return `<li class="pj-card${P.doc?.project.id === p.id ? ' on' : ''}">
    <div class="pj-main"><h3>${esc(p.name)}</h3>${meta}
     <span class="small">${esc(t('Version {n}', { n: p.version }))} · ${esc(t('changed {when}', { when: ago(p.updated_at) }))} · ${esc(t('Total cost {c}', { c: eur(p.total_cost_eur) }))}</span></div>
    <div class="actions-row pj-card-acts"><button class="btn" data-act="pj-open" data-v="${esc(p.id)}" aria-label="${esc(t('Open {name}', { name: p.name }))}">${t('Open')}</button>
    <button class="btn ghost" data-act="pj-rename" data-v="${esc(p.id)}" aria-label="${esc(t('Rename {name}', { name: p.name }))}">${t('Rename')}</button>
    <button class="btn ghost" data-act="pj-del" data-v="${esc(p.id)}" aria-label="${esc(t('Delete {name}', { name: p.name }))}">${t('Delete')}</button></div></li>`;
}
function demosHtml() {
  if (!P.demos?.length) return '';
  return `<section class="pj-demos" aria-labelledby="pj-demos-h"><h3 class="sub-h" id="pj-demos-h">${t('Demo projects')}</h3>
    <p class="mu small">${t('Ready-made projects with real calculations. Open a copy to look around or to continue it; the demo itself does not change.')}</p>
    <ul class="pj-list">${P.demos.map((d) => `<li class="pj-card pj-demo"><div class="pj-main"><h3>${esc(t(d.name))}</h3>
      <span class="mu small">${esc(netName(d.network_id))} · <span class="tag pj-chip">${esc(assumeName(d.assumption))}</span>${d.finalized ? ` · <span class="tag ok">${t('Finalized')}</span>` : ''}</span>
      <span class="small">${esc(t('{n} steps', { n: d.steps }))} · ${esc(t('{n} requests', { n: d.request_count }))} · ${esc(t('Total cost {c}', { c: eur(d.total_cost_eur) }))}</span></div>
      <button class="btn" data-act="pj-demo" data-v="${esc(d.id)}" aria-label="${esc(t('Open a copy of {name}', { name: t(d.name) }))}">${t('Open a copy')}</button></li>`).join('')}</ul></section>`;
}
function newForm() {
  const f = P.form;
  const radio = (name, v, label, sub, on) => `<label class="pj-radio"><input type="radio" name="${name}" value="${esc(v)}" ${on ? 'checked' : ''}><span><b>${esc(t(label))}</b><small class="mu">${esc(t(sub))}</small></span></label>`;
  P.formLang = getLang();
  return `<form class="pj-form" data-form="pj-new" novalidate>
    <div class="head"><div class="eyebrow">${t('New project')}</div><h2>${t('Start a grid study')}</h2></div>
    <div class="fld"><label for="pj-name">${t('Project name')}</label><input id="pj-name" name="name" maxlength="80" autocomplete="off" value="${esc(f.name)}" aria-describedby="pj-err" autofocus></div>
    <fieldset class="fld"><legend>${t('Network')}</legend><div class="pj-radios">${[...NETS, ...Object.entries(C.networks).filter(([id]) => id.startsWith('upload_')).map(([id, n]) => [id, n.label, 'Imported network'])].map(([id, l, s]) => radio('net', id, l, s, f.net === id)).join('')}</div>
     <div class="actions-row"><button class="btn ghost" type="button" data-act="pj-netimport">${t('Import a network…')}</button></div></fieldset>
    <fieldset class="fld"><legend>${t('Load assumption')}</legend><div class="pj-radios two">${Object.entries(ASSUME).map(([k, [l, s]]) => radio('assumption', k, l, s, f.assumption === k)).join('')}</div>
     <p class="pj-why"><span class="g check" aria-hidden="true">◆</span>${t('This choice changes the answer, so it stays visible on every screen.')}</p></fieldset>
    <p class="ferr bad" id="pj-err" role="alert"></p>
    <div class="actions-row"><button class="btn pri" type="submit">${t('Create project')}</button><button class="btn" type="button" data-act="pj-cancel">${t('Cancel')}</button></div></form>`;
}
// A network accepted in the import dialog (gf-app.js) becomes the New project form's choice.
export function networkImported(id) {
  P.form.net = id; P.view = 'new'; P.formLang = null;
  if (C.S.mode !== 'projects') { C.S.mode = 'projects'; closeReq(); }
  draw();
}
// The New project form keeps what was typed and the focus while the app re-renders around it.
export const keepRight = () => C.S.mode === 'projects' && P.view === 'new' && P.formLang === getLang() && !!$('right').querySelector('form[data-form="pj-new"]');

/* ---------- workspace ---------- */
function stepGlyph(i) {
  const g = grids(i);
  if (isReqStep(i)) {
    const ck = checkOf(g.state, g.after);
    if (!ck || ck === 'loading' || ck.error) return '<span class="g mu" aria-hidden="true">○</span>';
    if (ck.unresolved) return `<span class="g check" aria-hidden="true">◆</span><span class="sr">${t('Unresolved')}</span>`;
    return ck.holds_new ? `<span class="g ok" aria-hidden="true">●</span><span class="sr">${t('All requests fit together')}</span>` : `<span class="g bad" aria-hidden="true">▲</span><span class="sr">${t('New problems')}</span>`;
  }
  const h = g && g !== 'loading' && !g.error ? healthOf(g.after) : null;
  if (!h || h === 'loading' || h.error) return '<span class="g mu" aria-hidden="true">○</span>';
  return h.baseline.holds ? `<span class="g ok" aria-hidden="true">●</span><span class="sr">${t('Fits in every tested case')}</span>` : `<span class="g bad" aria-hidden="true">▲</span><span class="sr">${t('outside a limit')}</span>`;
}
function leftWorkspace() {
  if (!P.doc) return `<div class="ph"><h2>${t('The plan, in order')}</h2></div><div class="skel">${'<i></i>'.repeat(4)}</div>`;
  const st = shown();
  if (!st) return `<div class="ph"><h2>${t('The plan, in order')}</h2></div><div class="skel">${'<i></i>'.repeat(4)}</div>`;
  const ro = P.viewN != null ? `<div class="banner dashed pj-ro" role="status"><span><span class="g check" aria-hidden="true">◆</span>${t('Version {n} of {m}: read only.', { n: P.viewN, m: current() })}</span>
    <span class="actions-row"><button class="btn pri" data-act="pj-restore" data-v="${P.viewN}" data-save ${dis()}>${t('Continue from this version')}</button><button class="btn" data-act="pj-newest">${t('Back to the newest version')}</button></span></div>` : '';
  const fin = isFinal() ? `<div class="banner dashed pj-ro pj-fin-ro" role="status"><span><span class="g ok" aria-hidden="true">●</span>${t('Finalized: read only. Reopen the project to change it.')}</span>
    <span class="actions-row"><button class="btn pri" data-act="pj-reopen" data-save ${dis()}>${t('Reopen')}</button><button class="btn" data-act="pj-summary">${t('Summary')}</button></span></div>` : '';
  const cost = totalCost(st.repairs);
  return `<div class="ph"><h2>${t('The plan, in order')}</h2><span class="num mu">${st.steps.length}</span></div>${ro}${fin}
  <ol class="queue pj-steps" role="listbox" aria-label="${esc(t('The plan, in order'))}">${st.steps.map((s, i) => `<li style="--i:${Math.min(i, 8)}"><button class="req" role="option" data-act="pj-step" data-v="${i}" aria-selected="${i === P.sel}">
    <span class="num pj-n" aria-hidden="true">${i}</span>
    <span class="req-main"><span class="req-t">${srvTitle(s)}</span><span class="req-m">${t('Step {n}', { n: i })} · ${esc(stepKind(s))}</span></span>
    <span class="req-r">${stepGlyph(i)}</span></button></li>`).join('')}</ol>
  <p class="foot">${t('Total cost of the repairs: {c}', { c: eur(cost) })}</p>
  <div class="actions-row pj-acts"><button class="btn" data-act="pj-check">${t('Check the grid')}</button><button class="btn" data-act="pj-requests" ${readOnly() ? 'disabled' : ''}>${t('Add requests')}</button></div>
  <p class="foot">${t('Grid health first: requests can be added before the grid is clean, and the report then lists the grid’s own problems separately.')}</p>`;
}
function problemsHtml(h) {
  if (h.baseline.holds) return `<p class="ok pj-fits"><span class="g" aria-hidden="true">●</span>${t('No problem in any tested case.')}</p>`;
  return `<ul class="pj-probs">${h.problems.map((p) => p.kind === 'calculation_failed'
    ? `<li class="bad"><span class="g" aria-hidden="true">▲</span>${t('The calculation did not finish, so the grid could not be checked.')}</li>`
    : `<li><span class="g bad" aria-hidden="true">▲</span><span><b>${esc(t(KIND[p.kind] || p.kind))}</b> · ${esc(elementName(p.kind, p.element))}: <span class="num bad">${value(p.kind, p.value)}</span>
       <span class="mu">${t('(limit {v})', { v: value(p.kind, p.limit) })}</span><br><span class="mu small">${esc(caseText(p))}</span></span></li>`).join('')}</ul>`;
}
function optionsHtml(h) {
  if (!h.options.length) return `<p class="mu">${t('No repair option was found for this grid.')}</p>`;
  const none = h.options.every((o) => !o.holds) ? `<p class="check small"><span class="g" aria-hidden="true">◆</span>${t('No option holds in every case; the closest come first.')}</p>` : '';
  return `${none}<ol class="fixes pj-opts">${h.options.map((o) => `<li><button class="fix" data-act="pj-preview" data-v="${esc(o.key)}" aria-pressed="${P.preview === o.key}">
    <span class="fix-t srv">${esc(o.title)}</span><span class="num">${eur(o.cost_eur)}</span>
    <span class="fix-w ${o.holds ? 'ok' : 'bad'}"><span class="g" aria-hidden="true">${o.holds ? '●' : '▲'}</span>${t(o.holds ? 'Holds in every case' : 'Does not hold in every case')}</span>
    <span class="fix-n">${o.vmin ? t('Lowest voltage {v}', { v: value('voltage_low', o.vmin.value) }) : ''}${o.max_line_loading ? ' · ' + t('busiest cable {v}', { v: value('line_loading', o.max_line_loading.value) }) : ''}</span></button></li>`).join('')}</ol>`;
}
// A repair step: the repairs it added that the project still has, each with Remove this repair (a new version).
function stepRepairsHtml(s, g) {
  if (s?.kind !== 'repair' || readOnly() || !g || g === 'loading' || g.error) return '';
  const before = new Set((g.before || []).map((r) => JSON.stringify(r))), now = new Set(P.doc.state.repairs.map((r) => JSON.stringify(r)));
  const own = g.after.filter((r) => !before.has(JSON.stringify(r)) && now.has(JSON.stringify(r)));
  if (!own.length) return '';
  return `<h3 class="sub-h pj-h">${t('Repairs of this step')}</h3><ul class="pj-reps">${own.map((r) => {
    const key = JSON.stringify(r), what = measureText(r.measure);
    return `<li><span>${esc(what)}${r.for_request ? ` <span class="mu">${esc(t('for {id}', { id: r.for_request }))}</span>` : ''} · <span class="num">${eur(r.cost_eur)}</span></span>
      <button class="btn ghost" data-act="pj-rm-repair" data-v="${esc(key)}" data-save ${dis()} aria-label="${esc(`${t('Remove this repair')}: ${what}`)}">${t('Remove this repair')}</button></li>`;
  }).join('')}</ul>`;
}
const roText = () => (isFinal() ? t('The project is finalized. Reopen it to change it.') : t('This is an older version. Use “Continue from this version” to work from it.'));
// The summary of a finalized version: every step before and after, the total cost, and the files.
const pair = (o, k, d) => (o?.values?.[k] == null ? '—' : num(o.values[k], d));
function finalPanel() {
  const st = shown(), s = st.steps[P.sel], r = P.results.get(resultsKey());
  const files = `<h3 class="sub-h pj-h">${t('Files')}</h3><div class="actions-row pj-acts pj-files">${Object.entries(FILES).map(([k, [label]], i) => `<button class="btn${i === 0 ? ' pri' : ''}" data-act="pj-dl" data-v="${k}">${t(label)}</button>`).join('')}</div>`;
  let verdict = '', body;
  if (!r || r === 'loading') body = `<div class="loading"><i></i><p>${t('Recomputing every step of the project…')}</p></div>`;
  else if (r.error) body = `<p class="bad">${esc(r.error)}</p><button class="btn" data-act="pj-summary">${t('Try again')}</button>`;
  else {
    const f = r.final;
    verdict = f.holds ? `<div class="verdict ok" data-pj-verdict><span class="g" aria-hidden="true">●</span>${t(f.requests ? 'Final check: the requests add no new problem' : 'Final check: the grid fits in every tested case')}</div>`
      : `<div class="verdict bad" data-pj-verdict><span class="g" aria-hidden="true">▲</span>${t(f.requests ? 'Final check: {n} new problems' : 'Final check: {n} elements outside a limit', { n: f.requests ? f.new : f.problems })}</div>`;
    const cell = (o, k, d) => `${pair(o?.before ?? null, k, d)} → <b>${pair(o.after, k, d)}</b>`;
    const rows = r.steps.map((x) => `<tr><td class="num">${x.n}</td><td>${srvTitle(x)}</td>${[['vmin', 4], ['vmax', 4], ['max_line_loading', 1], ['transformer_loading', 1]].map(([k, d]) => `<td class="num">${x.before ? cell(x, k, d) : `<b>${pair(x.after, k, d)}</b>`}</td>`).join('')}
      <td class="num">${x.kind === 'original' ? '' : eur(x.cost_eur)}</td><td>${x.after.holds ? '<span class="g ok" aria-hidden="true">●</span>' : '<span class="g bad" aria-hidden="true">▲</span>'}<span class="sr">${t(x.after.holds ? 'holds' : 'outside a limit')}</span></td></tr>`).join('');
    const c = r.costs;
    body = `<h3 class="sub-h pj-h">${t('Every step, before → after')}</h3>
      <div class="pj-sum-wrap" tabindex="0" role="region" aria-label="${esc(t('Every step, before → after'))}"><table class="tbl pj-sum"><thead><tr><th>${t('Step')}</th><th>${t('Title')}</th><th>${t('Lowest voltage (p.u.)')}</th><th>${t('Highest voltage (p.u.)')}</th><th>${t('Busiest cable (%)')}</th><th>${t('Transformer (%)')}</th><th>${t('Cost')}</th><th><span class="sr">${t('Verdict')}</span></th></tr></thead><tbody>${rows}</tbody></table></div>
      <h3 class="sub-h pj-h">${t('Total cost')}</h3>
      <div class="tblock pj-costs"><span>${t('Grid problems (zero requests)')}</span><span class="num">${eur(c.grid)}</span><span>${t('For the requests')}</span><span class="num">${eur(c.requests)}</span><span>${t('Total')}</span><b class="num" data-pj-total>${eur(c.total)}</b></div>
      <p class="mu small">${t('Costs are planning assumptions, not official prices.')}</p>`;
  }
  const todo = isFinal() ? t('The project is finalized. Download the report and the files, or reopen it to change it.') : roText();
  return `<div class="head pj-summary"><div class="eyebrow">${t('Step {n}', { n: P.sel })} · ${esc(stepKind(s))} · ${esc(assumeName(st.assumption))}</div>
    <h2>${t('Project summary')}</h2>${verdict}</div>
    <p class="pj-todo"><span class="eyebrow">${t('What to do')}</span> ${esc(todo)}</p>${files}${body}`;
}
function rightWorkspace() {
  const st = P.doc && shown();
  if (!st) return `<div class="loading"><i></i><p>${t('Opening the project…')}</p></div>`;
  if (P.adding && !readOnly()) return addPanel();
  if (st.steps[P.sel]?.kind === 'final') return finalPanel();
  if (isReqStep(P.sel)) return requestsView();
  const s = st.steps[P.sel], g = grids(P.sel);
  const h = g && g !== 'loading' && !g.error ? healthOf(g.after) : null;
  const ready = h && h !== 'loading' && !h.error;
  const o = P.preview && ready ? h.options.find((x) => x.key === P.preview) : null;
  const banner = o ? `<div class="banner dashed pj-preview" role="status"><span><span class="g check" aria-hidden="true">◆</span><b>${t('Preview, not saved')}</b>: <span class="srv">${esc(o.title)}</span></span>
    <span class="mu small">${o.holds ? t('The map shows the grid with this fix. It holds in every case.') : t('The map shows the grid with this fix. It does not hold in every case.')}</span>
    <span class="actions-row"><button class="btn pri" data-act="pj-use" data-v="${esc(o.key)}" data-save ${dis()}>${t('Use this fix')}</button><button class="btn" data-act="pj-back">${t('Back')}</button></span></div>` : '';
  let todo, verdict = '', body = '';
  if (g?.error || h?.error) {
    todo = t('The grid check did not finish.');
    body = `<p class="bad">${esc(g?.error || h.error)}</p><button class="btn pri" data-act="pj-retry">${t('Try again')}</button>`;
  } else if (ready && h.unresolved) {
    todo = t('The grid check did not finish, so it cannot count as a pass. Check again.');
    verdict = `<div class="verdict check" data-pj-verdict><span class="g" aria-hidden="true">◆</span>${t('Unresolved: the grid check did not finish')}</div>`;
    body = `<p class="check pj-unres"><span class="g" aria-hidden="true">◆</span><span>${t('Unresolved')}${h.reason ? `: <span class="srv">${esc(h.reason)}</span>` : ''}</span></p>
      <div class="actions-row pj-acts"><button class="btn pri" data-act="pj-retry">${t('Check again')}</button></div>`;
  } else if (!ready) {
    todo = t('Checking the grid with zero requests…');
    body = `<div class="loading"><i></i><p>${t('Every case of the study runs once for the grid and once for each repair option, so this takes a little while.')}</p></div>`;
  } else {
    verdict = h.baseline.holds ? `<div class="verdict ok"><span class="g" aria-hidden="true">●</span>${t('The grid fits in every tested case')}</div>`
      : `<div class="verdict bad"><span class="g" aria-hidden="true">▲</span>${t(h.problems.length === 1 ? '{n} element outside a limit' : '{n} elements outside a limit', { n: h.problems.length })}</div>`;
    todo = readOnly() ? roText()
      : h.baseline.holds ? t('The grid holds with zero requests. Next: add the connection requests.')
      : !isLatest(P.sel) ? t('A later step changes this grid. Open the last step to repair it further.')
      : t('The grid already breaks a limit before any request. Preview a fix below, then use it.');
    // The one next action of a grid step that holds: add a request on the last step, or go to the last step.
    const next = readOnly() || !h.baseline.holds ? ''
      : !isLatest(P.sel) ? `<div class="actions-row pj-acts"><button class="btn pri" data-act="pj-step" data-v="${st.steps.length - 1}">${t('Open the last step')}</button></div>`
      : `<div class="actions-row pj-acts"><button class="btn pri" data-act="pj-requests">${t('Add a request')}</button></div><p class="mu small">${t('Or click a home on the map and use Add connection here.')}</p>`;
    body = `${next}<h3 class="sub-h pj-h">${t('Problems with zero requests')}</h3>${problemsHtml(h)}
      ${!h.baseline.holds && isLatest(P.sel) ? `<h3 class="sub-h pj-h">${t('Repair options')}</h3><p class="mu small">${t('Holding options first, cheapest first. Click one to preview it on the map.')}</p>${optionsHtml(h)}` : ''}
      ${enNote()}`;
  }
  return `${banner}<div class="head"><div class="eyebrow">${t('Step {n}', { n: P.sel })} · ${esc(stepKind(s))} · ${esc(assumeName(st.assumption))}</div>
    <h2>${srvTitle(s)}</h2>${verdict}</div>
    <p class="pj-todo"><span class="eyebrow">${t('What to do')}</span> ${esc(todo)}</p>${stepRepairsHtml(s, g)}${body}`;
}
/* ---------- the request steps ---------- */
const KIND_REQ = { ev: N_('{p} kW EV charger'), pv: N_('{p} kW solar system') };
const reqName = (r) => t(KIND_REQ[r.kind] || '{p} kW EV charger', { p: num(r.p_kw, r.p_kw % 1 ? 1 : 0) });
const RUN = {
  within_limits_all_samples: ['ok', '●', N_('Fits alone')],
  mixed_across_samples: ['check', '◆', N_('Depends on the household load')],
  violation_all_samples: ['bad', '▲', N_('Does not fit alone')],
};
// An undecided request: the verdict of the request alone at its requested power ("Alone at 25 kW: does not fit").
const ALONE = {
  within_limits_all_samples: ['ok', '●', N_('Alone at {p} kW: fits')],
  mixed_across_samples: ['check', '◆', N_('Alone at {p} kW: depends on the household load')],
  violation_all_samples: ['bad', '▲', N_('Alone at {p} kW: does not fit')],
};
function aloneBadge(r, v) {
  if (!v) return `<span class="mu"><span class="g" aria-hidden="true">○</span>${t('Checking…')}</span>`;
  const [tone, g, word] = ALONE[v.rob] || ['mu', '○', N_('The calculation did not finish')];
  return `<span class="${tone}" data-pj-alone><span class="g" aria-hidden="true">${g}</span>${t(word, { p: num(r.p_kw, r.p_kw % 1 ? 1 : 0) })}</span>`;
}
// A decided request in the step's joint check: part of a new or worse problem (it is among the problem's causes),
// fits together (the check holds), or null while there is no finished check or the check finds problems it does
// not cause. A rejected request connects nothing, so it has no joint verdict.
function jointOf(r, d, ck) {
  if (!d || d.key === 'reject' || !ck || ck === 'loading' || ck.error || ck.unresolved) return null;
  if (freshOf(ck).some((p) => (p.caused_by || []).includes(r.id))) return 'problem';
  return ck.holds_new ? 'fits' : null;
}
const JOINT = { fits: ['ok', '●', N_('fits together')], problem: ['bad', '▲', N_('part of a problem')] };
// row: the wording of a request's row ("Limited to 20.8 kW"); the decision buttons say "Limit to".
function decisionText(d, row = false) {
  if (!d) return t('Still open');
  return { as_is: () => t('Accepted as is'), reject: () => t('Rejected'), limit_power: () => t(row ? 'Limited to {p}' : 'Limit to {p}', { p: `${num(d.kw, 1)} kW` }), dim_14a: () => t('§14a dimming') }[d.key]();
}
const STATUS = { new: ['bad', '▲', N_('new')], worse: ['bad', '▲', N_('worse')], existing: ['mu', '○', N_('already there')] };
const SHOW = 5;   // problems shown at once; the rest open under "Show all"
function checkProblems(list) {
  const items = list.map((p) => {
    if (p.kind === 'calculation_failed') return `<li class="bad"><span class="g" aria-hidden="true">▲</span>${t('The calculation did not finish, so the grid could not be checked.')}</li>`;
    const [tone, g, word] = STATUS[p.status] || STATUS.new;
    return `<li class="pj-st-${esc(p.status)}"><span class="g ${tone}" aria-hidden="true">${g}</span><span><span class="tag soft ${tone}">${t(word)}</span> <b>${esc(t(KIND[p.kind] || p.kind))}</b> · ${esc(elementName(p.kind, p.element))}: <span class="num ${tone}">${value(p.kind, p.value)}</span>
      <span class="mu">${p.baseline_value != null ? t('(before {b}, limit {v})', { b: value(p.kind, p.baseline_value), v: value(p.kind, p.limit) }) : t('(limit {v})', { v: value(p.kind, p.limit) })}</span><br><span class="mu small">${esc(caseText(p))}</span></span></li>`;
  });
  const more = items.length - SHOW;
  return `<ul class="pj-probs">${items.slice(0, SHOW).join('')}</ul>${more > 0 ? `<details class="pj-more"><summary>${t('Show {n} more', { n: more })}</summary><ul class="pj-probs">${items.slice(SHOW).join('')}</ul></details>` : ''}`;
}
function checkHtml(st, ck) {
  if (!st.requests.length) return `<p class="mu">${t('No requests yet. Add requests to check them together.')}</p>`;
  if (!ck) return `<p class="pj-todo">${t('Joint check pending for these inputs.')}</p><p class="mu small">${t('Every request at its decided power, together, on the grid with the project’s repairs. Problems the grid already had are listed apart.')}</p>`;
  if (ck === 'loading') return `<div class="loading"><i></i><p>${t('Checking all requests together…')}</p></div>`;
  if (ck.error) return `<p class="bad">${esc(ck.error)}</p>`;
  const fresh = ck.problems.filter((p) => p.status !== 'existing'), old = ck.problems.filter((p) => p.status === 'existing');
  return `<h3 class="sub-h pj-h" id="pj-new-h">${t('New problems')} <span class="num">${fresh.length}</span></h3>
    <div class="pj-new">${fresh.length ? checkProblems(fresh) : `<p class="ok pj-fits"><span class="g" aria-hidden="true">●</span>${t('None: the requests add no problem.')}</p>`}</div>
    <h3 class="sub-h pj-h">${t('Problems the grid already had')} <span class="num">${old.length}</span></h3>
    <div class="pj-old">${old.length ? checkProblems(old) : `<p class="mu">${t('None.')}</p>`}</div>
    ${enNote()}`;
}
// The joint check's problems that the requests add (new or worse).
const freshOf = (ck) => (ck && ck !== 'loading' && !ck.error && !ck.unresolved ? ck.problems.filter((p) => p.status === 'new' || p.status === 'worse') : []);
const oldOf = (ck) => ck.problems.filter((p) => p.status === 'existing');
// "Home 29 (22 kW EV)"
const reqBrief = (r) => t(r.kind === 'pv' ? '{home} ({p} kW solar)' : '{home} ({p} kW EV)', { home: busName(r.bus_id), p: num(r.p_kw, r.p_kw % 1 ? 1 : 0) });
function causedText(ps, ids) {
  const rs = ids.map((id) => ps.requests.find((r) => r.id === id)).filter(Boolean);
  if (!rs.length) return '';
  const shown = rs.slice(0, 4).map(reqBrief).join(', ') + (rs.length > 4 ? ' ' + t('and {n} more', { n: rs.length - 4 }) : '');
  return t(rs.length === 1 ? 'Caused by: {list}' : 'Caused together by: {list}', { list: shown });
}
// One problem the requests add, as a button that lights it and the requests that cause it on the map.
function probCard(ps, p, i) {
  const [tone, g, word] = STATUS[p.status] || STATUS.new;
  const was = p.baseline_value != null ? t('(before {b}, limit {v})', { b: value(p.kind, p.baseline_value), v: value(p.kind, p.limit) }) : t('(limit {v})', { v: value(p.kind, p.limit) });
  const on = P.focus?.type === 'prob' && P.focus.i === i;
  return `<li class="pj-st-${esc(p.status)}"><button class="pj-prob" data-act="pj-prob" data-v="${i}" aria-pressed="${on}">
    <span class="g ${tone}" aria-hidden="true">${g}</span><span class="pj-prob-b"><span><span class="tag soft ${tone}">${t(word)}</span> <b>${esc(t(KIND[p.kind] || p.kind))}</b> · ${esc(elementName(p.kind, p.element))}: <span class="num ${tone}">${value(p.kind, p.value)}</span>
    <span class="mu">${was}</span></span><span class="mu small">${esc(caseText(p))}</span>
    ${p.caused_by?.length ? `<span class="small pj-cause">${esc(causedText(ps, p.caused_by))}</span>` : ''}</span></button></li>`;
}
function problemsPanel(ps, repairs, fresh) {
  const items = fresh.map((p, i) => probCard(ps, p, i)), more = items.length - SHOW;
  // "Each request alone fits" only where every causing request was checked alone and fits alone.
  const causes = [...new Set(fresh.flatMap((p) => p.caused_by || []))].map((id) => ps.requests.find((r) => r.id === id)).filter(Boolean);
  const alone = causes.length > 1 && causes.every((r) => P.runs.get(runKey(ps, repairs, r))?.rob === 'within_limits_all_samples');
  const note = alone ? t('Each request alone fits. Together they break a limit, so they are solved together.')
    : t('A plan covers all the requests at once: it is calculated with every request together.');
  return `<h3 class="sub-h pj-h" id="pj-new-h">${t('New problems')} <span class="num">${fresh.length}</span></h3>
    <div class="pj-new"><ul class="pj-probs">${items.slice(0, SHOW).join('')}</ul>${more > 0 ? `<details class="pj-more"><summary>${t('Show {n} more', { n: more })}</summary><ul class="pj-probs">${items.slice(SHOW).join('')}</ul></details>` : ''}
    <p class="pj-note small">${esc(note)} ${t('Click a problem to see it on the map.')}</p></div>`;
}
function oldHtml(ck) {
  const old = oldOf(ck);
  return `<h3 class="sub-h pj-h">${t('Problems the grid already had')} <span class="num">${old.length}</span></h3>
    <div class="pj-old">${old.length ? checkProblems(old) : `<p class="mu">${t('None.')}</p>`}</div>
    ${enNote()}`;
}
const RUNNING = new Set(['starting', 'queued', 'running']);
const PHASE = { one_by_one: N_('Testing requests one by one'), search: N_('Searching plans'), checking_plans: N_('Checking plans') };
const POLICY = { full_power: N_('Full service'), allow_limits: N_('Flexible') };
const GROUP = { full_service: N_('Full service'), flexible: N_('Flexible') };
// "Searching plans · Full service · plan 7 of 20" from the job's progress {policy, phase, runs, limit}; limit is null
// while the requests are tested one by one.
function progressText(rec) {
  const pr = rec.progress;
  if (rec.state !== 'running' || !pr) return t(rec.state === 'running' ? 'Starting…' : 'Waiting for the calculation…');
  return [t(PHASE[pr.phase] || pr.phase), t(POLICY[pr.policy] || pr.policy),
    pr.limit ? t('plan {n} of {m}', { n: pr.runs, m: pr.limit }) : t('{n} calculations', { n: pr.runs })].join(' · ');
}
const progressPct = (rec) => (rec.progress?.limit ? Math.min(100, Math.round(100 * rec.progress.runs / rec.progress.limit)) : null);
function solvingHtml(rec) {
  const pct = progressPct(rec);
  return `<div class="pj-solving" role="status" data-pj-solving>
    <div class="eyebrow">${t('Solving · version {n}', { n: rec.version })}</div>
    <h3 class="sub-h">${t('Testing plans for all requests together')}</h3>
    <div class="pj-bar${pct == null ? ' run' : ''}"><i data-pj-solve-bar style="width:${pct ?? 30}%"></i></div>
    <p class="mu small" data-pj-solve-text>${esc(progressText(rec))}</p>
    <p class="pj-note small">${t('You can keep using the map. The result belongs to version {n}; if you change a request, it is marked out of date.', { n: rec.version })}</p></div>`;
}
const measureList = (plan) => plan.measures.map((m) => measureText(m.measure)).join(', ');
// The worst new problem before → after the plan, where the plan's check names that kind of value.
function beforeAfter(plan, p) {
  const s = plan.after?.summary;
  if (!s || !p) return '';
  const pick = { line_loading: s.max_line_loading, transformer_loading: s.transformer_loading, voltage_low: s.vmin }[p.kind];
  if (!pick) return '';
  const bound = pick.element === p.element ? '' : p.kind === 'voltage_low' ? '≥ ' : '≤ ';
  return `<p class="num pj-ba">${esc(elementName(p.kind, p.element))}: <span class="bad">${value(p.kind, p.value)}</span> → <span class="ok">${bound}${value(p.kind, pick.value)}</span></p>`;
}
function marginText(b) {
  if (!b || b.margin == null) return '';
  const m = b.unit === 'pu' ? `${num(b.margin, 4)} p.u.` : `${num(b.margin, Math.abs(b.margin) < 1 ? 2 : 1)} %`;
  return t('Margin left: {m} at {el}', { m, el: elementName(b.kind, b.element) });
}
// Homes that get less power than they asked for under a flexible plan: "Home 34 (22 → 20.9 kW)".
function lessPower(ps, plan) {
  return Object.entries(plan.decisions).filter(([, d]) => d.delivered_kw < d.requested_kw - 1e-6).map(([id, d]) => {
    const r = ps.requests.find((x) => x.id === id);
    return `${r ? busName(r.bus_id) : id} (${num(d.requested_kw, d.requested_kw % 1 ? 1 : 0)} → ${num(d.delivered_kw, 1)} kW)`;
  });
}
// Title of a plan: its grid measures; with none, what it does to the homes ("Limit Home 34 to 20.9 kW"); else "No grid work".
function planTitle(ps, plan) {
  const grid = measureList(plan);
  if (grid) return grid;
  const cut = Object.entries(plan.decisions || {}).filter(([, d]) => d.delivered_kw < d.requested_kw - 1e-6).map(([id, d]) => {
    const r = ps.requests.find((x) => x.id === id), home = r ? busName(r.bus_id) : id, kw = num(d.delivered_kw, 1);
    return d.key === 'dim_14a' ? t('§14a dimming at {home} ({kw} kW)', { home, kw }) : t('Limit {home} to {kw} kW', { home, kw });
  });
  return cut.join(' · ') || t('No grid work');
}
// "112 m × 110 €/m = " before the amount of a cable row that has a length and a unit price; other rows keep item and amount.
const costQty = (row) => (row.unit === 'm' && row.quantity != null && row.unit_cost_eur != null
  ? `${t('{q} m × {u} €/m', { q: num(row.quantity, row.quantity % 1 ? 1 : 0), u: num(row.unit_cost_eur, row.unit_cost_eur % 1 ? 2 : 0) })} = ` : '');
// "Losses: 12.4 kW → 9.1 kW" when the plan carries both numbers.
const lossRow = (plan) => (plan.before_loss_kw != null && plan.after?.loss_kw != null
  ? `<p class="mu small num pj-loss">${t('Losses: {a} kW → {b} kW', { a: num(plan.before_loss_kw, 1), b: num(plan.after.loss_kw, 1) })}</p>` : '');
function planCard(ps, plan, group, i, p0, first) {
  const v = `${group}:${i}`, on = P.focus?.type === 'plan' && P.focus.group === group && P.focus.i === i;
  const lines = plan.cost_lines.map((row) => `<span class="srv">${esc(row.item)}</span> ${costQty(row)}${eur(row.eur)}`).join(' + ');
  const less = group === 'flexible' ? lessPower(ps, plan) : [];
  return `<li class="card pj-plan" data-pj-plan="${esc(v)}">
    <div class="pj-plan-top"><b>${esc(planTitle(ps, plan))}</b><b class="num" data-pj-plan-total>${eur(plan.total_eur)}</b></div>
    ${lines ? `<p class="mu small">${lines}</p>` : ''}
    ${beforeAfter(plan, p0)}${lossRow(plan)}
    <p class="mu small">${esc(marginText(plan.after?.binding))}</p>
    ${less.length ? `<p class="check small">${esc(t('{kw} kW not delivered: {list}', { kw: num(plan.kw_not_delivered, 1), list: less.join(', ') }))}</p>` : ''}
    <div class="actions-row pj-acts"><button class="btn${first ? ' pri' : ''}" data-act="pj-plan-use" data-v="${esc(v)}" data-save ${dis()}>${t('Use this plan')}</button>
      <button class="btn ghost" data-act="pj-plan-map" data-v="${esc(v)}" aria-pressed="${on}">${t('Show on map')}</button></div></li>`;
}
function plansHtml(ps, rec, fresh) {
  const r = rec.result, full = r.full_service || [], flex = r.flexible || [], p0 = fresh[0];
  const holding = r.tested - (r.not_holding || []).length;
  const group = (key, title, plans, none) => `<section class="pj-grp" aria-labelledby="pj-grp-${key}"><h3 class="sub-h pj-h" id="pj-grp-${key}">${t(title)}</h3>
    ${plans.length ? `<ol class="pj-plans">${plans.map((pl, i) => planCard(ps, pl, key, i, p0, key === (full.length ? 'full_service' : 'flexible') && i === 0)).join('')}</ol>` : `<p class="mu small">${t(none)}</p>`}</section>`;
  const nh = r.not_holding || [];
  return `<div class="pj-plans-v" data-pj-plans>
    <div class="eyebrow">${t('Plans · cheapest first · version {n}', { n: rec.version })}</div>
    <h3 class="sub-h">${t(full.length + flex.length === 1 ? '{n} plan holds in every tested case' : '{n} plans hold in every tested case', { n: full.length + flex.length })}</h3>
    ${group('full_service', N_('Full service · every request at its requested power'), full, N_('No full-service plan among the measures tested.'))}
    ${group('flexible', N_('Flexible · less power for some homes (compare separately)'), flex, N_('No flexible plan among the measures tested.'))}
    <p class="mu small">${t('Tested: {x} plans, {y} hold. Costs are planning assumptions.', { x: r.tested, y: holding })}</p>
    ${nh.length ? `<details class="pj-more"><summary>${t('Plans that do not hold ({n})', { n: nh.length })}</summary><ul class="pj-nh small">${nh.map((x) => `<li><span class="mu">${t(GROUP[x.group] || x.group)}</span> · <span class="srv">${esc(x.label)}</span>${x.reason ? `: <span class="srv mu">${esc(x.reason)}</span>` : ''}</li>`).join('')}</ul></details>` : ''}</div>`;
}
// The joint check holds: the plan just used (if any) and the margins left.
function holdsHtml(ps, ck) {
  const ap = P.applied?.version === current() ? P.applied.plan : null, s = ck.summary || {};
  const row = (label, o, kind) => (o ? `<span>${t(label)}</span><b class="num ok">${value(kind, o.value)}</b>` : '');
  return `${ap ? `<div class="card pj-plan-done"><div class="pj-plan-top"><b>${esc(planTitle(ps, ap))}</b><b class="num">${eur(ap.total_eur)}</b></div>
      ${lossRow(ap)}<p class="mu small">${t('Used as version {n} and checked again automatically.', { n: current() })}</p></div>` : ''}
    <div class="tblock pj-margins">${row(N_('Busiest cable'), s.max_line_loading, 'line_loading')}${row(N_('Lowest voltage'), s.vmin, 'voltage_low')}${row(N_('Transformer'), s.transformer_loading, 'transformer_loading')}</div>`;
}
// The latest request step as a guide: what the check found and the one next action (primary button).
function guide(ps, repairs, ck) {
  const n = ps.requests.length, key = inputKey(ps), rec = P.solves.get(key);
  const check = (pri, label = N_('Check again')) => `<button class="btn${pri ? ' pri' : ''}" data-act="pj-check-all" ${ck !== 'loading' ? '' : 'disabled'}>${t(label)}</button>`;
  const add = (pri, label = N_('Add requests')) => `<button class="btn${pri ? ' pri' : ''}" data-act="pj-requests">${t(label)}</button>`;
  const other = [...P.solves.values()].find((x) => x.project === P.doc.project.id && x.key !== key && RUNNING.has(x.state));
  const stale = other ? `<div class="banner dashed pj-stale" role="status"><span><span class="g check" aria-hidden="true">◆</span>${t('The solve started for version {n} is out of date: the project changed after it started.', { n: other.version })}</span>
    <span class="actions-row"><button class="btn" data-act="pj-solve-cancel" data-v="${esc(other.key)}">${t('Cancel that solve')}</button></span></div>` : '';
  const openCount = ps.requests.filter(r => !ps.decisions[r.id]).length;
  const workload = `<p class="mu small" role="status">${t('{open} open · {total} saved · up to 12 per solve', { open: openCount, total: n })}</p>`;
  const out = (todo, acts, body) => ({ todo, acts: acts.join(''), body: stale + workload + body });
  if (!n) return out(t('No requests yet. Click a home on the map and use Add connection here, or add a request here.'), [add(true, N_('Add a request'))], '');
  if (!ck || ck === 'loading') return out(ck ? t('Checking all requests together…') : t('The requests changed since the last check. Check them all together.'),
    [check(true, N_('Check all requests together')), add(false)], checkHtml(ps, ck));
  if (ck.error) return out(t('The joint check did not finish.'), [check(true), add(false)], `<p class="bad">${esc(ck.error)}</p>`);
  if (ck.unresolved) return out(t('The joint check did not finish, so it cannot count as a pass. Check again; if it fails again, change the requests or the repairs.'), [check(true), add(false)],
    `<p class="check pj-unres"><span class="g" aria-hidden="true">◆</span><span>${t('Unresolved')}${ck.reason ? `: <span class="srv">${esc(ck.reason)}</span>` : ''}</span></p>${oldHtml(ck)}`);
  const fresh = freshOf(ck);
  if (!fresh.length) {
    const open = ps.requests.filter((r) => !ps.decisions[r.id]).length;
    const ap = P.applied?.version === current();
    return out(open ? t('All requests fit together. Requests without a decision are counted at their requested power. Finalize the project, or add more requests.')
      : t('All requests fit together. Finalize the project, or add more requests.'),
    [`<button class="btn pri" data-act="pj-finalize" data-save ${dis()}>${t('Finalize project')}</button>`, add(false, N_('Add more requests')),
      ap ? `<button class="btn ghost" data-act="pj-undo" ${undoTarget() < 0 || P.saving ? 'disabled' : ''}>${t('Undo this plan (Ctrl+Z)')}</button>` : '', check(false)],
    holdsHtml(ps, ck) + oldHtml(ck));
  }
  const probs = problemsPanel(ps, repairs, fresh) + oldHtml(ck);
  const details = `<button class="btn" data-act="pj-details">${t('Details per request')}</button>`;
  const workloadCount = new Set([...ps.requests.filter(r => !ps.decisions[r.id]).map(r => r.id), ...fresh.flatMap(p => p.caused_by || []).filter(id => ps.decisions[id])]).size;
  if (workloadCount > MAX_OPEN_REQUESTS) return out(t('Review open requests individually before solving a group of up to 12. All saved requests stay in the joint check.'), [details, check(false)], probs);
  if (rec && RUNNING.has(rec.state)) return out(t('Plans for all requests together are being tested. This takes up to a minute or two.'),
    [`<button class="btn" data-act="pj-solve-cancel" data-v="${esc(key)}">${t('Cancel')}</button>`], solvingHtml(rec) + probs);
  if (rec?.state === 'done' && rec.result?.feasible) return out(t('Compare the plans and use one. It is saved as one new version and checked again.'),
    [details, check(false)], plansHtml(ps, rec, fresh) + probs);
  if (rec?.state === 'done') return out(t('No tested plan solves these problems. Change the requests: remove one, or lower its power.'),
    [`<button class="btn pri" data-act="pj-focus-reqs">${t('Change requests')}</button>`, details],
    `<div class="banner-line pj-nofeas" role="status"><span class="g bad" aria-hidden="true">▲</span><span>${t('No feasible plan among the measures tested.')}</span></div>
     ${rec.result?.tried?.length ? `<details class="pj-more"><summary>${t('What was tried ({n})', { n: rec.result.tried.length })}</summary><ul class="pj-nh small">${rec.result.tried.map((x) => `<li class="srv">${esc(x)}</li>`).join('')}</ul></details>` : ''}${probs}`);
  const msg = rec?.state === 'cancelled' ? `<p class="mu small pj-solve-msg">${t('The solve was cancelled.')}</p>`
    : rec?.state === 'failed' ? `<p class="bad small pj-solve-msg" role="alert"><span class="g" aria-hidden="true">▲</span><span class="srv">${esc(rec.error || '')}</span></p>` : '';
  if (rec?.code === 'cannot_solve') return out(t('These requests cannot be solved together as they are. Change the requests: remove one, or lower its power.'),
    [`<button class="btn pri" data-act="pj-focus-reqs">${t('Change requests')}</button>`, details, check(false)], msg + probs);
  return out(t('The requests together add problems that no request has alone. Solve them together: GRIDFORM tests plans for all requests at once.'),
    [`<button class="btn pri" data-act="pj-solve" ${P.saving ? 'disabled' : ''}>${t(rec?.state === 'failed' || rec?.state === 'cancelled' ? 'Solve again' : 'Solve these problems')}</button>`, details, check(false)], msg + probs);
}
function requestsView() {
  const st = shown(), s = st.steps[P.sel], g = grids(P.sel), ps = g.state, repairs = g.after;
  const ck = checkOf(ps, repairs), b = batchFor(ps, repairs), runs = P.checks.get(`runs|${checkKey(ps, repairs)}`);
  const ready = ck && ck !== 'loading' && !ck.error, fresh = freshOf(ck).length;
  const verdict = !ready ? '' : ck.unresolved ? `<div class="verdict check" data-pj-verdict><span class="g" aria-hidden="true">◆</span>${t('Unresolved: the joint check did not finish')}</div>`
    : ck.holds_new ? `<div class="verdict ok" data-pj-verdict><span class="g" aria-hidden="true">●</span>${t(ps.requests.length === 1 ? 'The 1 request fits' : 'All {n} requests fit together', { n: ps.requests.length })}</div>`
    : `<div class="verdict bad" data-pj-verdict><span class="g" aria-hidden="true">▲</span>${t(fresh === 1 ? '{n} new problem with all requests together' : '{n} new problems with all requests together', { n: fresh })}</div>`;
  const live = isLatest(P.sel);   // the latest step of the newest version: the guided flow
  const gd = live ? guide(ps, repairs, ck) : null;
  const todo = gd ? gd.todo : readOnly() ? roText() : t('A later step changes this. Open the last step to decide.');
  const h = healthOf(repairs), hReady = h && h !== 'loading' && !h.error;
  const own = hReady && !h.baseline.holds ? `<p class="bad small pj-own"><span class="g" aria-hidden="true">▲</span>${t('The grid already breaks a limit before any request; those problems are listed apart and the report shows them separately.')}</p>` : '';
  // Each row tells the current truth: a decided request its decision and its verdict in the step's joint check; an
  // undecided one its verdict alone at the requested power (the detail of a decided one is in its request panel).
  const list = ps.requests.map((r) => {
    const v = b?.variants[r.id] || P.runs.get(runKey(ps, repairs, r)), d = ps.decisions[r.id], joint = jointOf(r, d, ck);
    const [tone, glyph] = !d ? (v ? (RUN[v.rob] || ['mu', '○']) : ['mu', '○']) : d.key === 'reject' ? ['mu', '✕'] : joint ? JOINT[joint] : ['ok', '✓'];
    const status = d
      ? `<span class="req-m" data-pj-row="decided"><span class="${d.key === 'reject' ? 'mu' : 'ok'}"><span class="g" aria-hidden="true">${d.key === 'reject' ? '✕' : '✓'}</span>${esc(decisionText(d, true))}</span>${joint ? ` · <span class="${JOINT[joint][0]}" data-pj-joint="${joint}">${t(JOINT[joint][2])}</span>` : ''}</span>`
      : `<span class="req-m" data-pj-row="open">${aloneBadge(r, v)}</span><span class="req-m"><span class="mu"><span class="g" aria-hidden="true">○</span>${esc(decisionText(d))}</span></span>`;
    return `<li><button class="req pj-req" data-act="pj-req" data-v="${esc(r.id)}" ${b ? '' : 'disabled'}>
      <span class="g ${tone}" aria-hidden="true">${glyph}</span>
      <span class="req-main"><span class="req-t">${esc(reqName(r))}</span><span class="req-m">${esc(busName(r.bus_id))}</span>${status}</span>
      <span class="req-r"><span class="num mu">${esc(r.id)}</span></span></button>
      ${live && !readOnly() ? `<button class="btn ghost pj-rm" data-act="pj-rm" data-v="${esc(r.id)}" data-save ${dis()} aria-label="${esc(t('Remove {id}', { id: r.id }))}">${t('Remove')}</button>` : ''}</li>`;
  }).join('');
  const skipped = P.skipped.length && live ? `<details class="skipped"><summary>${t(P.skipped.length > 1 ? '{n} rows in the file skipped' : '{n} row in the file skipped', { n: P.skipped.length })}</summary>${P.skipped.map((e) => `<div class="srv">${t('Row {row} ({id}): {message}', { row: +e.row, id: esc(e.id), message: esc(e.message) })}</div>`).join('')}</details>` : '';
  const acts = gd ? gd.acts : `<button class="btn pri" data-act="pj-check-all" ${ps.requests.length && ck !== 'loading' ? '' : 'disabled'}>${t('Check all together')}</button>
      ${readOnly() ? '' : `<button class="btn" data-act="pj-requests">${t('Add requests')}</button>`}`;
  return `<div class="head"><div class="eyebrow">${t('Step {n}', { n: P.sel })} · ${esc(stepKind(s))} · ${esc(assumeName(st.assumption))}</div>
    <h2>${srvTitle(s)}</h2>${verdict}</div>
    <p class="pj-todo"><span class="eyebrow">${t('What to do')}</span> ${esc(todo)}</p>${own}${stepRepairsHtml(s, g)}
    <div class="actions-row pj-acts pj-next">${acts}</div>
    <div class="pj-check">${gd ? gd.body : checkHtml(ps, ck)}</div>
    <h3 class="sub-h pj-h" id="pj-reqs-h" tabindex="-1">${t('Requests')} <span class="num">${ps.requests.length}</span></h3>
    <p class="mu small">${runs?.error ? `<span class="bad">${esc(runs.error)}</span> <button class="lnk" data-act="pj-runs-retry">${t('Try again')}</button>` : t('Each request alone on the project’s grid. Open one for Why, Fixes, Cost, Rules, Day and Evidence.')}</p>
    <ol class="queue pj-reqs">${list}</ol>${skipped}`;
}
function addPanel() {
  const st = P.doc.state, o = P.one, demo = C.samples[st.network_id];
  let serial = st.requests.length + 1;
  while (st.requests.some(r => r.id === `R${serial}`)) serial++;
  const next = `R${serial}`;
  const err = P.addErr ? `<div class="ferr bad" role="alert" id="pj-add-err"><span class="g" aria-hidden="true">▲</span>${esc(P.addErr.msg)}${P.addErr.rows?.length ? `<ul class="small">${P.addErr.rows.slice(0, 8).map((e) => `<li>${t('Row {row} ({id}): {message}', { row: +e.row, id: esc(e.id || ''), message: esc(e.message) })}</li>`).join('')}</ul>` : ''}</div>` : '<div class="ferr bad" role="alert" id="pj-add-err"></div>';
  return `<div class="head"><div class="eyebrow">${t('Add requests')} · ${esc(assumeName(st.assumption))}</div><h2>${t('Add connection requests')}</h2></div>
    <p class="mu">${t('The requests are saved as one new version and checked alone on the project’s grid. A request id that is already in the project is refused, not renamed.')}</p>
    ${err}
    <form class="pj-add pj-one" data-form="pj-one" novalidate aria-labelledby="pj-add-one"><h3 class="sub-h" id="pj-add-one">${t('Add one request')}</h3>
      <div class="pj-one-g">
        <div class="fld"><label for="pj-one-id">${t('Request id')}</label><input id="pj-one-id" name="rid" maxlength="24" autocomplete="off" value="${esc(o.id || next)}" aria-describedby="pj-add-err"></div>
        <div class="fld"><label for="pj-one-kind">${t('Kind')}</label><select id="pj-one-kind" name="kind"><option value="ev" ${o.kind === 'ev' ? 'selected' : ''}>${t('EV charger')}</option><option value="pv" ${o.kind === 'pv' ? 'selected' : ''}>${t('Solar system')}</option></select></div>
        <div class="fld"><label for="pj-one-home">${t('Home number')}</label><input id="pj-one-home" name="home" inputmode="numeric" autocomplete="off" value="${esc(o.home)}" aria-describedby="pj-add-err"></div>
        <div class="fld"><label for="pj-one-kw">${t('Power (kW)')}</label><input id="pj-one-kw" name="kw" inputmode="decimal" autocomplete="off" value="${esc(o.kw)}" aria-describedby="pj-add-err"></div>
      </div>
      <div class="actions-row pj-acts"><button class="btn pri" type="submit" data-save ${dis()}>${t('Add this request')}</button></div></form>
    <section class="pj-add" aria-labelledby="pj-add-demo"><h3 class="sub-h" id="pj-add-demo">${t('Demo requests')}</h3>
      <p class="mu small">${demo ? t('The request list that comes with this network: {file}.', { file: esc(demo) }) : t('There is no demo request list for this network.')}</p>
      <div class="actions-row pj-acts"><button class="btn pri" data-act="pj-add-demo" data-save ${demo && !P.saving ? '' : 'disabled'}>${t('Load the demo requests')}</button></div></section>
    <section class="pj-add" aria-labelledby="pj-add-file"><h3 class="sub-h" id="pj-add-file">${t('Upload a request list')}</h3>
      <p class="mu small">${t('CSV or Excel with the columns id, kind, bus, p_kw; bus is the home number.')}</p>
      <div class="actions-row pj-acts"><label class="btn" tabindex="0" data-pj-file>${t('Choose a file')}<input type="file" accept=".csv,.xlsx" hidden data-pj-csv data-save ${dis()}></label></div></section>

    <div class="actions-row pj-acts"><button class="btn ghost" data-act="pj-add-cancel">${t('Cancel')}</button></div>`;
}
export const left = () => (C.S.mode === 'projects' ? leftProjects() : leftWorkspace());
export const right = () => (C.S.mode === 'projects' ? rightProjects() : rightWorkspace());

/* ---------- the 3D view ---------- */
// What the map shows: the previewed option, or the selected step's grid before or after it. cases: per case key the
// compact values from grid health (null while they load); measures: the grid measures to draw.
export function mapRequests() {
  if (C.S.mode !== 'project' || !P.doc || P.ba === 'before') return [];
  const g = grids(P.sel);
  if (!g?.state) return [];
  return g.state.requests.map(r => {
    const decision = g.state.decisions[r.id], rejected = decision?.key === 'reject';
    return { id: r.id, kind: r.kind, p: r.p_kw, bus: r.bus_id, word: decisionText(decision),
      shape: rejected ? 'cross' : decision ? 'tick' : 'ring',
      tone: rejected ? 'muted' : decision ? 'ok' : 'check' };
  });
}
export function canAddAt(bus) {
  return C.S.mode === 'project' && P.doc && !readOnly() && isLatest(P.sel) &&
    C.S.topo?.buses.some(b => b.id === bus && b.kind === 'home');
}
export function sceneState() {
  if (C.S.mode !== 'project' || !P.doc || !shown()) return null;
  const g = grids(P.sel);
  if (!g || g === 'loading' || g.error) return { cases: null, measures: [] };
  const after = healthOf(g.after);
  if (P.preview && after?.options) {
    const o = after.options.find((x) => x.key === P.preview);
    if (o) return { cases: o.cases, measures: [...g.after.map((r) => r.measure), ...o.measures], preview: true };
  }
  if (isReqStep(P.sel) && P.ba !== 'before') {
    const ck = checkOf(g.state, g.after), hl = highlight(g);
    const measures = [...measuresOf(g.after), ...(hl?.measures || [])];
    if (ck && ck !== 'loading' && !ck.error && ck.cases && Object.keys(ck.cases).length) return { cases: ck.cases, measures, highlight: hl };
  }
  const repairs = P.ba === 'before' && g.before ? g.before : g.after, h = healthOf(repairs);
  return { cases: h && h !== 'loading' && !h.error ? h.cases : null, measures: repairs.map((r) => r.measure) };
}
// The Before/After switch above the map, for a step that changed the grid.
export function stageTop() {
  const s = C.S.mode === 'project' && P.doc && shown()?.steps[P.sel];
  if (!s || s.kind === 'original' || P.preview) return '';
  const b = (v, l) => `<button data-act="pj-ba" data-v="${v}" aria-pressed="${P.ba === v}">${l}</button>`;
  return `<div class="seg" role="group" aria-label="${esc(t('Map shows'))}">${b('before', t('Before this step'))}${b('after', t('After this step'))}</div>`;
}

/* ---------- events ---------- */
export function onAct(act, v) {
  switch (act) {
    case 'pj-new': P.view = 'new'; P.formLang = null; draw(); $('pj-name')?.focus(); return true;
    case 'pj-cancel': P.view = 'list'; draw(); document.querySelector('[data-act="pj-new"]')?.focus(); return true;
    case 'pj-netimport': C.importNetwork(); return true;
    case 'pj-open': open(v); return true;
    case 'pj-step': if (+v !== P.sel || P.preview || P.req || P.adding) { P.ba = 'after'; select(+v); } return true;
    case 'pj-check': setWorkView('map'); select(0); return true;
    case 'pj-retry': {
      const g = grids(P.sel);
      if (g?.error) P.grids.delete(`${shownN()}|${P.sel}`);
      else if (g && g !== 'loading' && healthOf(g.after)?.unresolved) P.health.delete(gridKey(shown(), g.after));
      ensureGrids(P.sel); return true;
    }
    case 'pj-view': setWorkView(v); return true;
    case 'pj-home-request':
      if (!canAddAt(v)) return true;
      P.one.home = v.split('_').at(-1); C.S.house = null;
      return onAct('pj-requests');
    case 'pj-requests': if (readOnly()) return true; closeReq(); setWorkView('map'); P.adding = true; P.addErr = null; P.preview = null; draw(); $('pj-one-kw')?.focus(); return true;
    case 'pj-add-cancel': P.adding = false; P.addErr = null; draw(); document.querySelector('[data-act="pj-requests"]')?.focus(); return true;
    case 'pj-add-demo': lock(addDemo); return true;
    case 'pj-check-all': { const g = grids(P.sel); if (g?.state) { P.checks.delete(checkKey(g.state, g.after)); runCheck(g.state, g.after); } return true; }
    case 'pj-runs-retry': { const g = grids(P.sel); if (g?.state) { P.checks.delete(`runs|${checkKey(g.state, g.after)}`); ensureRuns(g.state, g.after); } return true; }
    case 'pj-req': openReq(v); return true;
    case 'pj-solve': solve(); return true;
    case 'pj-solve-cancel': cancelSolve(v); return true;
    case 'pj-plan-use': { const [group, i] = v.split(':'); lock(() => usePlan(group, +i)); return true; }
    case 'pj-prob': case 'pj-plan-map': {
      const [group, i] = act === 'pj-prob' ? [null, v] : v.split(':');
      const f = act === 'pj-prob' ? { type: 'prob', i: +i } : { type: 'plan', group, i: +i };
      P.focus = JSON.stringify(P.focus) === JSON.stringify(f) ? null : f;
      draw(); if (P.focus) focusMap(); return true;
    }
    case 'pj-details': case 'pj-focus-reqs': toRequests(); return true;
    case 'pj-req-solve': {   // "No single option fits": back to the step, where the requests are solved together
      closeReq(); draw();
      const go = document.querySelector('#right [data-act="pj-solve"]:not([disabled])') || document.querySelector('#right .pj-next .btn.pri:not([disabled])');
      go?.scrollIntoView({ block: 'nearest' }); go?.focus();
      return true;
    }
    case 'pj-req-back': { const id = P.req; closeReq(); draw(); document.querySelector(`#right [data-act="pj-req"][data-v="${CSS.escape(id || '')}"]`)?.focus(); return true; }
    case 'pj-rm': lock(() => removeRequest(v)); return true;
    case 'pj-rm-repair': lock(() => removeRepair(v)); return true;
    case 'pj-preview': P.preview = P.preview === v ? null : v; draw(); return true;
    case 'pj-back': { const key = P.preview; P.preview = null; draw(); document.querySelector(`[data-act="pj-preview"][data-v="${CSS.escape(key)}"]`)?.focus(); return true; }
    case 'pj-use': lock(() => useFix(v)); return true;
    case 'pj-ba': P.ba = v; draw(); ensureGrids(P.sel); return true;
    case 'pj-undo': { const n = undoTarget(); if (n >= 0) lock(() => restore(n)); return true; }
    case 'pj-restore': lock(() => restore(+v)); return true;
    case 'pj-newest': viewVersion(current()); return true;
    case 'pj-finalize': P.dlOpen = false; setWorkView('map'); lock(finalize); return true;
    case 'pj-reopen': setWorkView('map'); lock(reopen); return true;
    case 'pj-summary': { const i = shown().steps.findIndex((x) => x.kind === 'final'); if (i >= 0) { setWorkView('map'); P.results.delete(resultsKey()); select(i); } return true; }
    case 'pj-dl-menu': P.dlOpen = !P.dlOpen; renderBar(); if (P.dlOpen) document.querySelector('#pj-dl-menu [role="menuitem"]')?.focus(); return true;
    case 'pj-dl': P.dlOpen = false; renderBar(); download(v); return true;
    case 'pj-rename': { const p = P.list?.find((x) => x.id === v); P.renaming = v; P.deleting = null; P.renameText = p?.name || ''; draw(); $('pj-rename-name')?.select(); return true; }
    case 'pj-rename-cancel': P.renaming = null; draw(); document.querySelector(`[data-act="pj-rename"][data-v="${CSS.escape(v)}"]`)?.focus(); return true;
    case 'pj-del': P.deleting = v; P.renaming = null; draw(); document.querySelector(`[data-act="pj-del-no"][data-v="${CSS.escape(v)}"]`)?.focus(); return true;
    case 'pj-del-no': P.deleting = null; draw(); document.querySelector(`[data-act="pj-del"][data-v="${CSS.escape(v)}"]`)?.focus(); return true;
    case 'pj-del-yes': remove(v); return true;
    case 'pj-demo': copyDemo(v); return true;
    default: return false;
  }
}
function onSubmit(e) {
  if (e.target.dataset?.form === 'pj-one') { e.preventDefault(); addOne(e.target); return; }
  if (e.target.dataset?.form === 'pj-rename') { e.preventDefault(); rename(e.target); return; }
  if (e.target.dataset?.form !== 'pj-new') return;
  e.preventDefault(); create(e.target);
}
function onChange(e) {
  if (e.target.id === 'pj-native-diagram') { P.includeDiagram = e.target.checked; return; }
  if (e.target.id === 'pj-ver') viewVersion(+e.target.value);
  else if (e.target.matches('[data-pj-import]') && e.target.files[0]) { importFile(e.target.files[0]); e.target.value = ''; }
  else if (e.target.matches('[data-pj-csv]') && e.target.files[0]) { const f = e.target.files[0]; e.target.value = ''; lock(() => addRequests(f, f.name, `Uploaded ${f.name}`)); }
  else if (e.target.closest('form[data-form="pj-new"]') && e.target.name in P.form) P.form[e.target.name] = e.target.value;
}
function onInput(e) {
  if (e.target.id === 'pj-name') P.form.name = e.target.value;
  else if (e.target.id === 'pj-rename-name') P.renameText = e.target.value;
  else if (e.target.closest?.('form[data-form="pj-one"]')) P.one[{ rid: 'id' }[e.target.name] || e.target.name] = e.target.value;
}
function onKey(e) {
  if (C.S.mode === 'project' && (e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey &&
      e.key.toLowerCase() === 'z' && !document.querySelector('dialog[open]') &&
      !e.target.closest?.('input, textarea, select, [contenteditable=true]') && undoTarget() >= 0) {
    e.preventDefault();
    if (!e.repeat) onAct('pj-undo');
    return;
  }
  if (e.key === 'Escape' && P.dlOpen) { P.dlOpen = false; renderBar(); document.querySelector('[data-act="pj-dl-menu"]')?.focus(); return; }
  if ((e.key === 'Enter' || e.key === ' ') && e.target.matches?.('[data-pj-file]')) { e.preventDefault(); e.target.querySelector('input').click(); }
}
