// Decisions per request, made one by one on the Requests step: one of the request's calculated options (from
// /api/reinforce, with its cost), "accept as is" or "reject". Stored in localStorage per network and request list,
// part of a saved project, and stale when the request list changes. The Plan step (gf-plan.js) starts from them and
// keeps its own plan with the same storage rules: shelf() below is the storage both use.
import { esc } from './gf-viz.js';
import { t, num } from './gf-i18n.js';
import * as Checks from './gf-checks.js';

let C = null;              // context from gf-app.js: S, set, renderAll, toast
export function init(ctx) { C = ctx; }

const VERSION = 1;
const DIM_KW = 4.2;        // fixes.DIM_KW
let form = null;           // { id, pick, enter } while the Decide form of a request is open
let pointer = false;       // the next Decide comes from a pointer, so its form may ease in (not on keys)
let cache = { key: null, D: null, stale: false };
// In a grid project (gf-project.js) the request panel decides into the project: { on(), get(id), locked(), saving(),
// save(id, rec) -> Promise<bool> }.
let project = null;
export function useProject(p) { project = p; }
const inProject = () => !!project?.on();

/* ---------- storage shared with gf-plan.js ---------- */
export const listSig = () => JSON.stringify([C.S.rows.length, C.S.rows.map((r) => [r.id, r.kind, r.bus_id, +r.p_kw])]);
function hash(s) {   // FNV-1a, enough to tell request lists apart in a storage key
  let h = 0x811c9dc5;
  for (let i = 0; i < s.length; i++) h = Math.imul(h ^ s.charCodeAt(i), 0x01000193) >>> 0;
  return h.toString(36);
}
export const isObj = (x) => !!x && typeof x === 'object' && !Array.isArray(x);
// One stored object per network and request list under `prefix`; an object of another list of the same network is
// returned as stale, and the next save replaces it. Objects that fail `valid` count as none.
export function shelf(prefix, valid) {
  const keyOf = (net, sig) => `${prefix}${net}:${hash(sig)}`;
  const keys = (net) => { try { return Object.keys(localStorage).filter((k) => k.startsWith(`${prefix}${net}:`)); } catch { return []; } };
  const read = (key) => { try { const P = JSON.parse(localStorage.getItem(key)); return valid(P) ? P : null; } catch { return null; } };
  return {
    save(P) {
      const key = keyOf(P.net, P.sig);
      try { keys(P.net).filter((k) => k !== key).forEach((k) => localStorage.removeItem(k)); localStorage.setItem(key, JSON.stringify(P)); return true; } catch { return false; }
    },
    load(net, sig) {
      const P = read(keyOf(net, sig));
      if (P) return { P, stale: false };
      const other = keys(net).map(read).find(Boolean);
      return other ? { P: other, stale: true } : { P: null, stale: false };
    },
  };
}

const validRec = (r) => isObj(r) && typeof r.key === 'string' && Array.isArray(r.measures) && typeof r.at === 'string';
function valid(D) {
  return isObj(D) && D.v === VERSION && typeof D.net === 'string' && typeof D.sig === 'string' && isObj(D.items)
    && Object.values(D.items).every(validRec) && Array.isArray(D.history) && D.history.every((h) => isObj(h) && typeof h.id === 'string');
}
const store = shelf('gridform-decisions:', valid);
function current() {
  const S = C.S;
  if (!S.topo) return { D: null, stale: false };
  const sig = listSig(), key = `${S.net}|${sig}`;
  if (cache.key !== key) { const { P, stale } = store.load(S.net, sig); cache = { key, D: P, stale }; }   // the stored decisions, after a reload too
  return cache;
}
// The decisions of the current list (a stale set counts as none).
const fresh = () => { const { D, stale } = current(); return D && !stale ? D : null; };
function commit(D) {
  if (!store.save(D)) C.toast(t('The decisions could not be saved in this browser.'), 'check');
  cache = { key: `${D.net}|${D.sig}`, D, stale: false };
}
const blank = () => ({ v: VERSION, net: C.S.net, sig: listSig(), items: {}, history: [] });

/* ---------- for gf-app.js, gf-plan.js and gf-account.js ---------- */
export const get = (id) => (inProject() ? project.get(id) : fresh()?.items[id] || null);
export const all = () => ({ ...(fresh()?.items || {}) });
export const stale = () => current().stale;
export const mark = () => { const D = fresh(); return D ? `${D.history.length}|${Object.keys(D.items).length}|${D.history.at(-1)?.at || ''}` : ''; };
export const sig = () => JSON.stringify(Object.entries(all()).sort(([a], [b]) => (a < b ? -1 : 1)).map(([id, r]) => [id, r.key, r.kw, r.measures]));
export function exportState() { const D = fresh(); return D ? { ...D, history: D.history.slice(-20) } : null; }
export function importState(D) {
  if (!valid(D)) return;
  store.save(D); cache = { key: null, D: null, stale: false };
}
// The decision as the plan check takes it: the request's key and power, and the grid measures it brings.
export function forPlan(rec) {
  if (rec.key === 'reject') return { key: 'reject', kw: 0, measures: [] };
  if (rec.key === 'dim_14a') return { key: 'dim_14a', kw: DIM_KW, measures: rec.measures };
  if (rec.key === 'limit_power' || rec.key === 'tap_and_limit') return { key: 'limit_power', kw: Math.round(rec.kw * 10) / 10, measures: rec.measures };
  return { key: 'as_requested', kw: null, measures: rec.measures };
}
// Grid measures of all decisions, each once.
const mkey = (m) => JSON.stringify(m, Object.keys(m).sort());
export function measures() {
  const seen = new Map();
  Object.values(all()).forEach((r) => r.measures.forEach((m) => seen.set(mkey(m), m)));
  return [...seen.values()];
}
// Requests with a status other than open, and the cost of the decisions that still stand as made on this step;
// a grid measure two requests chose is paid once.
export function progress(ids) {
  const items = all(), done = ids.filter((id) => state(id) !== 'open'), cost = new Map();
  done.filter((id) => state(id) === 'requests').forEach((id) => { const r = items[id]; cost.set(r.measures.length ? JSON.stringify(r.measures.map(mkey).sort()) : `id:${id}`, +r.cost || 0); });
  return { n: done.length, m: ids.length, eur: [...cost.values()].reduce((a, x) => a + x, 0) };
}
const kwOf = (v) => `${num(v, v % 1 ? 1 : 0)} kW`;
export function short(rec) {
  const size = rec.measures.find((m) => m.kind === 'transformer_size')?.sn_kva;
  return {
    as_is: () => t('Accepted as is'),
    reject: () => t('Rejected'),
    tap_step: () => t('Transformer tap step'),
    limit_power: () => t('Limit to {p}', { p: kwOf(rec.kw) }),
    dim_14a: () => t('§14a dimming'),
    parallel_cable: () => t('Second cable'),
    parallel_cable_section: () => t('Second cable on one section'),
    transformer_size: () => t('Larger transformer ({kva} kVA)', { kva: size }),
    tap_and_limit: () => t('Tap step and limit to {p}', { p: kwOf(rec.kw) }),
  }[rec.key]?.() || rec.title || rec.key;
}
// One status model for Requests, Plan and Report, from this store and the fresh plan (gf-plan.js registers it):
// 'open', 'requests' (decided on the Requests step), 'accepted' (in Plan), 'changed' (in Plan), 'rejected'.
// The plan's view of a request: { key, by: 'requests' | 'changed' | null, accepted }, or null without a fresh plan.
// With a fresh plan the plan decides the status; the Requests record counts only without one.
let planOf = () => null;
export function usePlan(fn) { planOf = fn; }
export function state(id) {
  if (inProject()) { const d = get(id); return d ? (d.key === 'reject' ? 'rejected' : 'requests') : 'open'; }
  const p = planOf(id), r = get(id);
  if (p) {
    if (p.key === 'reject') return 'rejected';
    if (p.by) return p.by;
    // The plan holds its own decision here (the solver's, or one an Undo brought back): its state, not the record's.
    return p.accepted ? 'accepted' : 'open';
  }
  if (r) return r.key === 'reject' ? 'rejected' : 'requests';
  return 'open';
}
// Never colour alone, always a glyph and a word; the same words in all three steps.
export function stateText(code) {
  return {
    open: ['muted', '○', t('Still open')],
    requests: ['ok', '✓', t('Decided on Requests')],
    accepted: ['ok', '✓', t('Accepted in Plan')],
    changed: ['check', '◆', t('Changed in Plan')],
    rejected: ['bad', '✕', t('Rejected')],
  }[code];
}
// On the Requests step a standing decision also names the choice.
export function status(id) {
  const code = state(id), r = get(id), s = stateText(code);
  if (inProject() && code === 'requests') return [s[0], s[1], t('Decided in this project: {d}', { d: short(r) })];
  return code === 'requests' && r && r.key !== 'reject' ? [s[0], s[1], t('Decided on Requests: {d}', { d: short(r) })] : s;
}
export const stateHtml = (code, text) => { const [tone, g, word] = stateText(code); return `<span class="${tone === 'muted' ? 'mu' : tone}" data-state="${code}"><span class="g" aria-hidden="true">${g}</span>${esc(text ?? word)}</span>`; };
export const statusHtml = (id) => stateHtml(state(id), status(id)[2]);

/* ---------- decide, undo, next ---------- */
function decide(id, rec) {
  const D = fresh() || blank();
  D.history.push({ at: rec.at, id, before: D.items[id] || null });
  D.items = { ...D.items, [id]: rec };
  commit(D);
}
function undo() {
  const D = fresh(), last = D?.history.at(-1); if (!last) return null;
  D.history.pop();
  const items = { ...D.items };
  if (last.before) items[last.id] = last.before; else delete items[last.id];
  D.items = items; commit(D);
  return last.id;
}
// The next request without a decision after the selected one, in list order, wrapping round.
function nextOpen() {
  const order = C.S.batch.order, items = all(), i = order.indexOf(C.S.sel);
  for (let k = 1; k <= order.length; k++) { const id = order[(i + k) % order.length]; if (!items[id] && state(id) === 'open') return id; }
  return null;
}
const eur = (v) => `${num(v, 0)} €`;
// The request's option as a stored decision: its new grid measures only (the queue's earlier measures stay out).
function recFrom(id, pick) {
  const req = C.S.batch.variants[id], at = new Date().toISOString();
  if (pick === 'as_is') return { key: 'as_is', kw: +req.p, cost: 0, measures: [], at };
  if (pick === 'reject') return { key: 'reject', kw: 0, cost: 0, measures: [], at };
  const d = Checks.costData(id), o = d?.options?.find((x) => x.key === pick);
  if (!o) return null;
  const applied = (req.measures || []).length;   // the options' measures start with the applied ones
  return { key: o.key, title: o.title, kw: o.delivered_kw, cost: o.cost_eur, holds: o.holds, measures: o.measures.slice(applied), at };
}

/* ---------- rendering ---------- */
// Left panel, above the list: progress, next open request, undo.
export function progressBlock() {
  const p = progress(C.S.batch.order), D = fresh();
  const line = p.n ? t('{n} of {m} decided · {eur} so far', { n: p.n, m: p.m, eur: `<span class="num">${eur(p.eur)}</span>` }) : t('{n} of {m} decided', { n: 0, m: p.m });
  return `<div class="dc-prog"><p class="small" role="status" data-dc-progress>${line}</p>
   <div class="pl-acts"><button class="btn" data-act="dc-next" ${p.n === p.m ? 'disabled' : ''}>${t('Next open request')}</button>
   <button class="btn ghost" data-act="dc-undo" ${D?.history.length ? '' : 'disabled'}>${t('Undo last decision')}</button></div>
   ${stale() ? `<p class="foot">${t('Decisions made for an earlier request list are not shown.')}</p>` : ''}</div>`;
}
// Right panel, next to the verdict: the request's status and the Decide form.
export function decideBlock(id) {
  const r = get(id), lock = inProject() && project.locked(), open = form?.id === id && !lock;
  const head = `<div class="dc-row"><span class="small" data-dc-status>${statusHtml(id)}</span>${r && state(id) === 'requests' && r.key !== 'reject' && r.key !== 'as_is' ? `<span class="num small mu">${eur(+r.cost || 0)}</span>` : ''}
   ${open || lock ? '' : `<button class="btn" data-act="dc-open" data-v="${esc(id)}" aria-expanded="false">${r ? t('Change decision') : t('Decide')}</button>`}</div>`;
  return `<section class="dc" aria-label="${esc(t('Decision for {id}', { id }))}">${head}${open ? decideForm(id) : ''}</section>`;
}
function decideForm(id) {
  const d = Checks.costData(id), pick = form.pick;
  const radio = (key, body, attrs = '') => `<label class="pl-opt dc-opt"><input type="radio" name="dc-pick" value="${esc(key)}" ${pick === key ? 'checked' : ''} ${attrs}>${body}</label>`;
  let opts;
  if (d === undefined || d === 'loading') opts = `<p class="mu small" role="status"><span class="spin" aria-hidden="true"></span>${t('Calculating every option and its cost. This takes several seconds.')}</p>`;
  else if (d.error) opts = `<p class="bad small">${esc(d.error)}</p><button class="btn" type="button" data-act="ck-retry" data-v="cost">${t('Try again')}</button>`;
  else if (!d.options.length) opts = `<p class="mu small">${t('The request already fits, so no measure is needed.')}</p>`;
  else opts = d.options.map((o) => radio(o.key, `<span class="dc-ot"><span>${esc(Checks.optTitle(o, C.S.batch.variants[id].bus))}</span>
     <span class="mu small"><span class="${o.holds ? 'ok' : 'bad'}"><span class="g" aria-hidden="true">${o.holds ? '●' : '▲'}</span>${o.holds ? t('Fits in every tested case') : t('Does not fit in every tested case')}</span> · <span class="num">${kwOf(o.delivered_kw)} · ${eur(o.cost_eur)}</span></span></span>`, `data-holds="${o.holds}"`)).join('');
  const enter = form.enter; form.enter = false;
  return `<form class="pl-edit dc-form${enter ? ' dc-in' : ''}" data-form="dc" data-v="${esc(id)}"><fieldset><legend class="sub-h">${t('Choose what to do with {id}', { id: esc(id) })}</legend>
   ${opts}
   ${radio('as_is', `<span>${t('Accept as is')}</span>`)}${radio('reject', `<span>${t('Reject the request')}</span>`)}</fieldset>
   <div class="pl-acts"><button class="btn pri" type="submit" data-save ${inProject() && project.saving() ? 'disabled' : ''}>${t('Save decision')}</button><button class="btn ghost" type="button" data-act="dc-cancel">${t('Cancel')}</button></div></form>`;
}
// Re-render without motion; keep keyboard focus where it was, or move it to the fallback when that control is gone.
function draw(fallback) {
  const a = document.activeElement, act = a?.dataset?.act;
  const same = act ? `[data-act="${act}"]${a.dataset.v ? `[data-v="${CSS.escape(a.dataset.v)}"]` : ''}` : null;
  C.renderAll(false);
  const el = [same, fallback].map((s) => s && document.querySelector(s)).find((x) => x && !x.disabled);
  if (el && (a === document.body || !a?.isConnected || fallback)) el.focus();
}

/* ---------- interaction: called from the app's delegated click handler ---------- */
export function onAct(act, v) {
  if (!act.startsWith('dc-') || !C.S.batch) return false;
  const S = C.S;
  if (act === 'dc-open') {
    form = { id: v, pick: get(v)?.key || null, enter: pointer };
    if (Checks.costData(v) === undefined) Checks.ensureCost(v);
    draw();
    (document.querySelector('.dc-form input[name="dc-pick"]:checked') || document.querySelector('.dc-form input[name="dc-pick"]'))?.focus();
  } else if (act === 'dc-use') {   // from a previewed fix: open Decide with the matching option chosen
    const USE = { limit_power: 'limit_power', dim: 'dim_14a', parallel_cable: 'parallel_cable', tap: 'tap_step' };
    form = { id: S.sel, pick: USE[v] || null, enter: true };
    if (Checks.costData(S.sel) === undefined) Checks.ensureCost(S.sel);
    S.preview = null; draw();
    document.querySelector('.dc-form')?.scrollIntoView({ block: 'nearest' });
  } else if (act === 'dc-cancel') { form = null; draw(`[data-act="dc-open"][data-v="${CSS.escape(S.sel)}"]`); }
  else if (act === 'dc-undo') {
    const id = undo();
    if (id) C.toast(t('Decision for {id} undone.', { id }));
    form = null; draw('[data-act="dc-undo"]');
  } else if (act === 'dc-next') {
    const id = nextOpen();
    if (!id) { C.toast(t('Every request is decided.')); return true; }
    form = null;
    C.set({ sel: id, preview: null, scen: 'auto' }, { left: true, focus: S.batch.variants[id].bus });
    document.querySelector('[data-act="dc-next"]:not([disabled])')?.focus();
  }
  return true;
}
document.addEventListener('change', (e) => { if (e.target.name === 'dc-pick' && form) form.pick = e.target.value; });
document.addEventListener('pointerdown', (e) => { pointer = !!e.target.closest?.('[data-act="dc-open"]'); }, true);
document.addEventListener('keydown', () => { pointer = false; }, true);
document.addEventListener('submit', (e) => {
  if (e.target.dataset?.form !== 'dc') return;
  e.preventDefault();
  const id = e.target.dataset.v, pick = e.target.querySelector('input[name="dc-pick"]:checked')?.value;
  if (!pick) { C.toast(t('Choose an option first.'), 'check'); return; }
  const rec = recFrom(id, pick);
  if (!rec) return;
  // A new version of the project, not this browser's store; the form stays open when it could not be saved.
  if (inProject()) { project.save(id, rec).then((ok) => { if (ok) form = null; }); return; }
  decide(id, rec); form = null;
  C.toast(`${id}: ${short(rec)}`);
  draw('[data-act="dc-next"]');
});
