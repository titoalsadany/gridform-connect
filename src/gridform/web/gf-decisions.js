// The Decide form of the request panel in a grid project: one of the request's calculated options (from
// /api/reinforce, with its cost), "accept as is" or "reject". The decision is saved in the project as a new version
// (gf-project.js); this module only shows it and the form.
import { esc } from './gf-viz.js';
import { t, num } from './gf-i18n.js';
import * as Checks from './gf-checks.js';

let C = null;              // context from gf-app.js: S, renderAll, toast
export function init(ctx) { C = ctx; }

let form = null;           // { id, pick, enter } while the Decide form of a request is open
let pointer = false;       // the next Decide comes from a pointer, so its form may ease in (not on keys)
// The open grid project (gf-project.js): { on(), get(id), locked(), saving(), save(id, rec) -> Promise<bool> }.
let project = null;
export function useProject(p) { project = p; }
const inProject = () => !!project?.on();

/* ---------- for gf-app.js ---------- */
export const get = (id) => (inProject() ? project.get(id) : null);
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
// 'open', 'requests' (decided in the project) or 'rejected'.
export function state(id) {
  const d = get(id);
  return d ? (d.key === 'reject' ? 'rejected' : 'requests') : 'open';
}
// Never colour alone, always a glyph and a word.
export function stateText(code) {
  return {
    open: ['muted', '○', t('Still open')],
    requests: ['ok', '✓', t('Decided')],
    rejected: ['bad', '✕', t('Rejected')],
  }[code];
}
// A standing decision also names the choice.
export function status(id) {
  const code = state(id), r = get(id), s = stateText(code);
  return code === 'requests' ? [s[0], s[1], t('Decided in this project: {d}', { d: short(r) })] : s;
}
export const stateHtml = (code, text) => { const [tone, g, word] = stateText(code); return `<span class="${tone === 'muted' ? 'mu' : tone}" data-state="${code}"><span class="g" aria-hidden="true">${g}</span>${esc(text ?? word)}</span>`; };
export const statusHtml = (id) => stateHtml(state(id), status(id)[2]);

/* ---------- the Decide form ---------- */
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
// Right panel, next to the verdict: the request's status and the Decide form.
export function decideBlock(id) {
  const r = get(id), lock = !inProject() || project.locked(), open = form?.id === id && !lock;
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
   <div class="pl-acts"><button class="btn pri" type="submit" data-save ${project?.saving() ? 'disabled' : ''}>${t('Save decision')}</button><button class="btn ghost" type="button" data-act="dc-cancel">${t('Cancel')}</button></div></form>`;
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
  if (!rec || !inProject()) return;
  // A new version of the project; the form stays open when it could not be saved.
  project.save(id, rec).then((ok) => { if (ok) form = null; });
});
