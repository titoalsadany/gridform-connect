// Area plan: Requests -> Plan -> Report. Plans every request feeder by feeder and checks all feeder plans together
// (/api/plan/solve-area), lets the planner accept or change each decision (the whole area verified again with
// /api/plan/check), keeps a history with undo, and saves it all in localStorage keyed by network and request list.
// The plan is "stale" when the request list no longer matches. It starts from the decisions made one by one on the
// Requests step (gf-decisions.js, which also holds the storage both use).
import { esc, busName } from './gf-viz.js';
import { t, num, getLang } from './gf-i18n.js';
import { limitName } from './gf-research.js';
import * as Decisions from './gf-decisions.js';

let C = null;              // context from gf-app.js: S, patientJson, renderAll, toast, busy
const MAX = 120;           // planner.MAX_AREA_REQUESTS
const SENS_MAX = 12;       // planner.MAX_REQUESTS: the price check solves the list again as one plan
const STATION = 'station'; // planner.STATION: the feeder of a measure all feeders share
const JOINT_LABEL = 'Added by the joint check';   // planner.JOINT_LABEL
const VERSION = 2;         // 1: one /api/plan/solve result; such a stored plan counts as no plan
const DIM_KW = 4.2;        // fixes.DIM_KW
const MAX_CHECKS = 6;      // joint checks one change may spend while looking for a cheaper set of measures
const POLICIES = ['full_power', 'allow_dimming', 'allow_limits'];
let policy = 'full_power';
let work = null;           // 'solve' | 'check' | 'pdf' | 'growth' while a call runs
let edit = null;           // { id, key, kw } while a Change form is open
let cache = { key: null, P: null, stale: false };
const GROWTH_LEVELS = [0.2, 0.3, 0.5];
const GROWTH_SEEDS = 5;
let growthLevel = 0.3;
let growthErr = null;      // { sig, msg } of the last failed growth test
const closed = new Set();  // feeder sections the planner folded, by data-feeder
let pointerOpen = false;   // the next section toggle comes from a pointer, so it may animate

export function init(ctx) { C = ctx; Decisions.usePlan(planState); }
// The fresh plan's side of the shared status model (Decisions.state): the request's decision there, and whether its
// latest plan action took it from the Requests step (seed) or changed it in the plan (change, switch).
function planState(id) {
  const { P, stale } = current();
  const row = P && !stale && P.view.requests.find((r) => r.id === id);
  if (!row) return null;
  const last = P.history.findLast((h) => (h.kind === 'seed' || h.kind === 'switch' ? !!h.ids?.includes(id) : h.kind === 'change' && h.id === id));
  return { key: row.decision.key, by: !last ? null : last.kind === 'seed' ? 'requests' : 'changed', accepted: !!P.accepted[id] };
}

/* ---------- request list and storage ---------- */
const rows = () => C.S.rows;
const { listSig, isObj } = Decisions;
// A stored plan is used only when its whole shape is there; anything else, such as a plan of version 1, is treated
// as no plan, and the next save removes it.
function valid(P) {
  return isObj(P) && P.v === VERSION && isObj(P.solve) && Array.isArray(P.solve.requests) && Array.isArray(P.solve.feeders)
    && isObj(P.solve.joint_check) && isObj(P.view) && Array.isArray(P.view.requests) && Array.isArray(P.view.measures)
    && isObj(P.view.joint) && Array.isArray(P.view.joint.problems)
    && P.view.requests.every((r) => isObj(r) && isObj(r.decision) && isObj(r.request))
    && isObj(P.decisions) && Array.isArray(P.history) && isObj(P.accepted);
}
// One stored plan per network: a plan for another request list replaces it.
const shelf = Decisions.shelf('gridform-plan:', valid);
function save(P) {
  if (!shelf.save({ ...P, sens: P.sens === 'loading' ? null : P.sens })) C.toast(t('The plan could not be saved in this browser.'), 'check');
}
const load = (net, sig) => shelf.load(net, sig);
// The plan for the current network and request list, read from storage once per list.
function current() {
  const S = C.S;
  if (!S.topo) return { P: null, stale: false };
  const key = `${S.net}|${listSig()}`;
  if (cache.key !== key) cache = { key, ...load(S.net, listSig()) };
  return cache;
}
function commit(P) {
  if (P.growth && P.growth.sig !== growthSig(P)) P.growth = null;   // a growth test belongs to the plan it tested
  save(P);
  if (P.net === C.S.net && P.sig === listSig()) cache = { key: `${P.net}|${P.sig}`, P, stale: false };
}

/* ---------- for gf-app.js and gf-account.js ---------- */
export const isMode = (mode) => mode === 'plan' || mode === 'report';
// The fresh plan's decision for one request, or null.
export function decisionFor(id) {
  const { P, stale } = current();
  const row = P && !stale && P.view.requests.find((r) => r.id === id);
  return row ? label(row.decision, row.request) : null;
}
// For a saved project (300 kB limit on the server): undo snapshots only for the last few actions.
export function exportState() {
  const { P } = current(); if (!P) return null;
  const keep = P.history.length - 5;
  return { ...P, sens: P.sens === 'loading' ? null : P.sens, history: P.history.map((h, i) => (i < keep ? { ...h, before: null } : h)) };
}
export function importState(P) {
  if (!valid(P) || typeof P.net !== 'string' || typeof P.sig !== 'string') return;
  save(P); cache = { key: null, P: null, stale: false };
}
// What the 3D view shows in Plan and Report: each request's state and the grid measures. Without a fresh plan, the
// decisions from the Requests step. state: 'ok' (in the plan, or decided), 'bad' (the plan does not hold),
// 'open' (no option, or not decided yet), 'rejected'.
export function sceneState() {
  const { P, stale } = current();
  if (P && !stale) {
    return { planned: true, measures: P.view.measures.map((m) => m.measure), requests: P.view.requests.map((r) => ({ id: r.id, bus: r.request.bus_id, kind: r.request.kind, decided: !!P.accepted[r.id],
      state: r.decision.key === 'reject' ? 'rejected' : r.decision.key === 'unresolved' ? 'open' : P.view.holds ? 'ok' : 'bad' })) };
  }
  return { planned: false, measures: Decisions.measures(), requests: rows().map((r) => {
    const d = Decisions.get(r.id);
    return { id: r.id, bus: r.bus_id, kind: r.kind, decided: !!d, state: !d ? 'open' : d.key === 'reject' ? 'rejected' : 'ok' };
  }) };
}
export const mark = () => { const { P } = current(); return P ? `${P.madeAt}|${P.history.length}` : ''; };

/* ---------- labels ---------- */
const eur = (v) => `${num(v, 0)} €`;
const signedEur = (v) => (Math.abs(v) < 0.5 ? eur(0) : `${v > 0 ? '+' : '−'}${eur(Math.abs(v))}`);
const kwOf = (v) => `${num(v, v % 1 ? 1 : 0)} kW`;
const reqTitle = (r) => (r.kind === 'ev' ? t('{p} EV charger', { p: kwOf(r.p_kw) }) : t('{p} solar system', { p: kwOf(r.p_kw) }));
function label(d, req) {
  if (d.key === 'as_requested') return t('Full power ({p})', { p: kwOf(req.p_kw) });
  if (d.key === 'dim_14a') return t('Dimming to {p} when the grid is stressed (§14a)', { p: kwOf(DIM_KW) });
  if (d.key === 'limit_power') return t('Limit to {p}', { p: kwOf(d.delivered_kw ?? d.kw) });
  if (d.key === 'reject') return t('Reject the request');
  return t('No allowed option holds');
}
function policyText(p) {
  if (p === 'allow_dimming') return [t('Allow dimming'), t('Chargers may be dimmed to 4.2 kW when the grid is stressed (§14a EnWG), if that saves grid work.')];
  if (p === 'allow_limits') return [t('Allow dimming and power limits'), t('A request may also get a lower fixed power, if that saves grid work.')];
  return [t('Full power for everyone'), t('Every request gets its full power. The grid is reinforced where needed.')];
}
function whoPays(d) {
  if (d.who_pays === 'grid operator') return t('Grid operator');
  if (d.who_pays === 'customer') return t('Customer');
  return '—';
}
// Status of one request in the plan: never colour alone, always a glyph and a word.
function status(row, P) {
  if (row.decision.key === 'reject') return ['muted', '○', t('Rejected')];
  if (row.decision.key === 'unresolved') return ['bad', '▲', t('No option')];
  return P.view.holds ? ['ok', '●', t('Fits in the plan')] : ['bad', '▲', t('Plan does not hold')];
}
const aloneText = (row) => (row.status_alone === 'ok' ? ['ok', '●', t('Fits alone')] : ['bad', '▲', t('Does not fit alone')]);
const pill = ([tone, g, text]) => `<span class="${tone === 'muted' ? 'mu' : tone}"><span class="g" aria-hidden="true">${g}</span>${esc(text)}</span>`;
function servesText(m) {
  const ids = m.serves || [];
  if (!ids.length) return m.note ? esc(m.note) : t('Serves no request');
  if (ids.length <= 4) return t('Serves {ids}', { ids: ids.map(esc).join(', ') });
  return `${t('Serves {n} requests', { n: ids.length })} <details><summary>${t('Show all')}</summary>${ids.map(esc).join(', ')}</details>`;
}
// Requests that hold in a plan view: in the plan and delivering power.
const fitCount = (view) => view.requests.filter((r) => delivered(r.decision) > 0).length;
const shareOf = (r) => (r.decision.key === 'reject' || r.decision.key === 'unresolved' ? 0 : r.cost_share_eur);
function delivered(d) { return d.key === 'reject' || d.key === 'unresolved' ? 0 : +d.delivered_kw || 0; }

/* ---------- solve ---------- */
const post = (body) => ({ method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) });
const items = () => rows().map((r) => ({ id: r.id, request: { kind: r.kind, bus_id: r.bus_id, p_kw: +r.p_kw, q_kvar: 0 } }));
// The feeder plans are kept as their summary and alternatives only (a Change looks for cheaper measures among
// those): the area's requests and measures carry all the rest.
function fresh(net, sig, pol, res) {
  const decisions = Object.fromEntries(res.requests.map((r) => [r.id, { key: r.decision.key, kw: r.decision.delivered_kw }]));
  const feeders = res.feeders.map((f) => ({ feeder: f.feeder, request_ids: f.request_ids, total_eur: f.total_eur, capped: !!f.plan?.search?.capped,
    alternatives: (f.plan?.alternatives || []).map((a) => ({ measures: a.measures, cost_breakdown: a.cost_breakdown })) }));
  return { v: VERSION, net, sig, policy: pol, madeAt: new Date().toISOString(), solve: { ...res, feeders }, sens: null, decisions, accepted: {}, history: [],
    view: solvedView(res) };
}
// The solver's own plan as a plan view, with its comparison against one by one.
const solvedView = (res) => ({ requests: res.requests, measures: res.measures, total_eur: res.total_eur, holds: res.holds, joint: { ...res.joint_check, after: 'solve' },
  comparison: res.comparison, saving_eur: res.saving_eur });
async function solve() {
  if (work || !C.S.rows.length || C.S.rows.length > MAX) return;
  const S = C.S, net = S.net, sig = listSig(), gen = S.gen, body = { network_id: net, requests: items(), policy };
  work = 'solve'; edit = null; C.busy(true, t('Solving the area plan. This can take about a minute.')); draw();
  try {
    const P = fresh(net, sig, policy, await C.patientJson('/api/plan/solve-area', gen, post(body)));
    commit(P);
    if (P.solve.requests.some((r) => Decisions.get(r.id))) { C.busy(true, t('Checking your decisions from the Requests step with the plan…')); await applyMine(P); }
    C.toast(t('Plan ready: {n} of {m} requests fit.', { n: fitCount(P.view), m: P.view.requests.length }));
    // The price check solves the list as one plan, which is the area plan only for one feeder of at most 12 requests.
    if (P.solve.feeders.length === 1 && body.requests.length <= SENS_MAX) sensitivity(P, body, gen);
    else { P.sens = { skipped: true }; save(P); }
  } catch (e) { C.toast(e.message, 'bad'); } finally { work = null; C.busy(false); draw(); }
}
// Price robustness: the same inputs with cable and transformer prices moved. Runs after the solve, in the background.
async function sensitivity(P, body, gen) {
  P.sens = 'loading'; draw();
  try {
    const s = await C.patientJson('/api/plan/sensitivity', gen, post(body));
    P.sens = { robust: s.robust, flips: s.flips, factors: s.factors, compared: s.compared, reason: s.reason };
  } catch (e) { P.sens = { error: e.message }; }
  save(P); draw();
}
function robustLine(P) {
  const s = P.sens;
  if (!s) return '';
  if (s.skipped) return `<p class="mu small pl-cmp">${t('The price check runs only for a plan on one feeder with at most 12 requests.')}</p>`;
  if (s === 'loading') return `<p class="mu small" role="status">${t('Checking how price changes affect the plan…')}</p>`;
  if (s.error) return `<p class="mu small">${t('The price check did not finish: {msg}', { msg: esc(s.error) })}</p>`;
  if (s.robust === null || s.compared === 1) return `<p class="mu small pl-cmp">${t('No alternative plan to compare prices against.')}</p>`;
  const swing = Math.round((Math.max(...(s.factors || [1])) - 1) * 100);
  if (s.robust) return `<p class="small pl-cmp"><span class="ok"><span class="g" aria-hidden="true">●</span></span>${t('The recommendation stays the same when cable and transformer prices move by {p} %.', { p: swing })}</p>`;
  const f = (s.flips || []).reduce((a, x) => (!a || Math.abs(x.factor - 1) < Math.abs(a.factor - 1) ? x : a), null);
  if (!f) return `<p class="small pl-cmp"><span class="check"><span class="g" aria-hidden="true">◆</span></span>${t('The recommendation changes when prices move by {p} %.', { p: swing })}</p>`;
  const what = f.price === 'cable' ? t('cable') : f.price === 'transformer' ? t('transformer') : t('cable and transformer');
  const p = Math.round(Math.abs(f.factor - 1) * 100);
  return `<p class="small pl-cmp"><span class="check"><span class="g" aria-hidden="true">◆</span></span>${f.factor > 1 ? t('The recommendation changes when {what} prices are {p} % higher.', { what, p }) : t('The recommendation changes when {what} prices are {p} % lower.', { what, p })}</p>`;
}

/* ---------- decisions ---------- */
const snapshot = (P) => JSON.parse(JSON.stringify({ decisions: P.decisions, accepted: P.accepted, view: P.view, seeded: P.seeded ?? null, kept: P.kept ?? null }));
function record(P, entry) { P.history.push({ at: new Date().toISOString(), ...entry }); commit(P); }
function accept(P, id) {
  const row = P.view.requests.find((r) => r.id === id);
  if (!row || P.accepted[id] || row.decision.key === 'unresolved') return;
  const before = snapshot(P);
  P.accepted[id] = true;
  record(P, { kind: 'accept', id, from: null, to: { ...row.decision }, request: row.request, delta: 0, before });
}
function acceptAll(P) {
  const open = P.view.requests.filter((r) => !P.accepted[r.id] && r.decision.key !== 'unresolved');
  if (!open.length) return;
  const before = snapshot(P);
  open.forEach((r) => { P.accepted[r.id] = true; });
  record(P, { kind: 'accept_all', id: null, n: open.length, delta: 0, before });
}
function undo(P) {
  const last = P.history.at(-1); if (!last?.before) return;
  P.history.pop();
  Object.assign(P, last.before); commit(P);
}
// Grid measures this solve looked at: the plan's own and its feeder plans' alternatives', each with its price.
function pool(res) {
  const seen = new Map(), add = (measure, cost) => { const k = JSON.stringify(measure, Object.keys(measure).sort()); if (!seen.has(k)) seen.set(k, { measure, cost }); };
  res.measures.forEach((m) => add(m.measure, m.cost_eur));
  [...(res.alternatives || []), ...(res.feeders || []).flatMap((f) => f.alternatives || [])].forEach((a) => { if (a.cost_breakdown.length === a.measures.length) a.measures.forEach((m, i) => add(m, a.cost_breakdown[i].eur)); });
  return [...seen.values()];
}
function measureSets(res) {
  const all = pool(res), out = [];
  for (let mask = 0; mask < 1 << Math.min(all.length, 10); mask++) {
    const set = all.filter((_, i) => mask & (1 << i));
    const one = (kind) => set.filter((x) => x.measure.kind === kind).length <= 1;
    if (set.length <= 8 && one('tap_step') && one('transformer_size')) out.push({ measures: set.map((x) => x.measure), cost: set.reduce((a, x) => a + x.cost, 0) });
  }
  return out.sort((a, b) => a.cost - b.cost || a.measures.length - b.measures.length);
}
const mkey = (m) => JSON.stringify(m, Object.keys(m).sort());
const sameSet = (a, b) => JSON.stringify(a.map(mkey).sort()) === JSON.stringify(b.map(mkey).sort());
// A checked measure keeps what the solve said about it: its feeder, the feeders that chose it, the joint-check label.
function placed(P, m) {
  const was = P.solve.measures.find((x) => mkey(x.measure) === mkey(m.measure));
  if (was) return { ...m, feeder: was.feeder, ...(was.label ? { label: was.label } : {}), ...(was.chosen_by ? { chosen_by: was.chosen_by } : {}) };
  const station = m.measure.kind === 'tap_step' || m.measure.kind === 'transformer_size';
  return { ...m, feeder: station ? STATION : C.S.topo.buses.find((b) => b.id === m.measure.to_bus)?.feeder ?? STATION };
}
// The joint check's own fix still counts while it is in the plan: its grid measure, or the dimming of its chargers.
function fixedNow(P, measures, decisions) {
  const kept = (P.solve.joint_check.fixed_by || []).filter((f) => (f.measure.kind === 'dim_14a'
    ? f.serves.every((id) => decisions[id]?.key === 'dim_14a') : measures.some((m) => mkey(m.measure) === mkey(f.measure))));
  return kept.length ? kept : null;
}
const outRow = (row, key) => ({ ...row, decision: { key, title: key === 'reject' ? t('Rejected') : t('No option'), delivered_kw: 0, grants_full_power: false, who_pays: null }, cost_share_eur: 0 });
// Check the whole area with the new decisions: first with today's measures, then cheaper (or, if it fails, other)
// sets of the measures the solve chose, cheapest first. The first set that holds wins; otherwise today's result
// stays. Every check is one joint run of all feeders, so the "All feeders together" verdict is the last check's.
function merged(P, decisions, res, runs, after) {
  const base = P.solve.requests, measures = res ? res.measures.map((m) => placed(P, m)) : [];
  return {
    requests: base.map((r) => {
      const c = res?.requests.find((x) => x.id === r.id);
      return c ? { ...c, feeder: r.feeder, status_alone: r.status_alone } : { ...outRow(r, decisions[r.id].key), feeder: r.feeder };
    }),
    measures, total_eur: res ? res.total_eur : 0, holds: res ? res.holds : true, comparison: res?.comparison ?? null, saving_eur: res?.saving_eur ?? null,
    joint: { holds: res ? res.holds : true, problems: res?.problems || [], problem_count: res?.problem_count || 0,
      fixed_by: fixedNow(P, measures, decisions), runs, after },
  };
}
// One joint run of every request with these decisions and grid measures (a rejected one at 0 kW, which is the grid
// without it), compared with the solve's one-by-one walk: the check says whether the plan has a saving (planner.compare).
function checker(P, decisions) {
  const all = P.solve.requests, c = P.solve.comparison, one = P.solve.one_by_one_total_eur;
  const kw = P.solve.one_by_one_delivered_kw;   // without it (a plan solved before) the check finds no saving
  const walk = Number.isFinite(one) ? { one_by_one: { total_eur: one, unresolved: c?.one_by_one_unresolved || [], joint_fix: c?.reason === 'joint_fix', ...(kw ? { delivered_kw: kw } : {}) } } : {};
  const body = (measures) => ({ network_id: P.net, measures, ...walk, requests: all.map((r) => ({ id: r.id, request: r.request })),
    decisions: all.map((r) => ({ id: r.id, key: decisions[r.id].key, ...(decisions[r.id].key === 'limit_power' ? { delivered_kw: decisions[r.id].kw } : {}) })) });
  return { check: (measures) => C.patientJson('/api/plan/check', C.S.gen, post(body(measures))) };
}
async function recheck(P, decisions) {
  let runs = 0;
  const merge = (res) => merged(P, decisions, res, runs, 'change'), run = checker(P, decisions);
  const check = (measures) => { runs += 1; return run.check(measures); };
  const now = P.view.measures.map((m) => m.measure), first = await check(now);
  const tries = measureSets(P.solve).filter((s) => !sameSet(s.measures, now) && (!first.holds || s.cost < first.total_eur)).slice(0, MAX_CHECKS - 1);
  for (const s of tries) {
    const res = await check(s.measures);
    if (res.holds) return merge(res);
  }
  return merge(first);
}
async function change(P, id, d) {
  const row = P.view.requests.find((r) => r.id === id), was = P.decisions[id];
  if (!row || (was.key === d.key && (d.key !== 'limit_power' || was.kw === d.kw))) { edit = null; return draw(); }
  work = 'check'; C.busy(true, t('Checking the plan with the new decision…')); draw();
  try {
    const decisions = { ...P.decisions, [id]: d }, view = await recheck(P, decisions), before = snapshot(P);
    P.decisions = decisions; P.accepted = { ...P.accepted, [id]: true }; P.view = view; edit = null;
    record(P, { kind: 'change', id, from: { key: was.key, delivered_kw: was.kw }, to: { key: d.key, delivered_kw: d.kw }, request: row.request, delta: view.total_eur - before.view.total_eur, before });
  } catch (e) { C.toast(e.message, 'bad'); } finally { work = null; C.busy(false); draw(`[data-act="pl-change"][data-v="${CSS.escape(id)}"]`); }
}
// The Requests step's decisions as the plan's starting point: their keys replace the solved ones, their grid measures
// join the solved measures that still serve a request decided here, and the whole area is checked once together.
async function applyMine(P) {
  const mine = Object.fromEntries(P.solve.requests.filter((r) => Decisions.get(r.id)).map((r) => [r.id, Decisions.forPlan(Decisions.get(r.id))]));
  const ids = Object.keys(mine);
  if (!ids.length) return;
  const decisions = { ...P.decisions };
  ids.forEach((id) => { decisions[id] = { key: mine[id].key, kw: mine[id].kw }; });
  const seen = new Map();
  P.view.measures.filter((m) => !(m.serves || []).length || m.serves.some((id) => !mine[id])).forEach((m) => seen.set(mkey(m.measure), m.measure));
  ids.forEach((id) => mine[id].measures.forEach((m) => seen.set(mkey(m), m)));
  const view = merged(P, decisions, await checker(P, decisions).check([...seen.values()]), 1, 'requests');
  const before = snapshot(P);
  P.decisions = decisions; P.accepted = { ...P.accepted, ...Object.fromEntries(ids.map((id) => [id, true])) }; P.view = view; P.seeded = Decisions.sig();
  record(P, { kind: 'seed', id: null, ids, n: ids.length, delta: view.total_eur - before.view.total_eur, before });
}
async function seed(P) {
  work = 'check'; C.busy(true, t('Checking your decisions from the Requests step with the plan…')); draw();
  try { await applyMine(P); } catch (e) { C.toast(e.message, 'bad'); } finally { work = null; C.busy(false); draw('[data-act="pl-undo"]'); }
}
// The Requests step's decisions are proposals: when the solver's own plan connects the same requests and costs less,
// the Plan step says so and offers to switch. Keep hides it until the plan changes.
const connectedIds = (reqs) => reqs.filter((r) => delivered(r.decision) > 0).map((r) => r.id).sort().join('|');
const viewSig = (P) => JSON.stringify([P.decisions, P.view.measures.map((m) => mkey(m.measure)).sort(), P.view.total_eur]);
const serving = (view, id) => view.measures.filter((m) => (m.serves || []).includes(id)).map((m) => m.title).sort();
function proposal(P) {
  const s = P.solve, more = P.view.total_eur - s.total_eur;
  if (more < 0.5 || !s.joint_check.holds || P.kept === viewSig(P) || connectedIds(P.view.requests) !== connectedIds(s.requests)) return null;
  const ids = P.view.requests.filter((r) => Decisions.state(r.id) === 'requests').map((r) => r.id).filter((id) => {
    const solved = s.requests.find((r) => r.id === id);
    return P.decisions[id].key !== solved.decision.key || JSON.stringify(serving(P.view, id)) !== JSON.stringify(serving(s, id));
  });
  // Cheaper for the same result only when every request gets the same power (within 0.05 kW, as planner.compare).
  const kw = (reqs, id) => delivered(reqs.find((r) => r.id === id).decision);
  const less = P.view.requests.map((r) => r.id).filter((id) => kw(s.requests, id) < kw(P.view.requests, id) - 0.05);
  return ids.length ? { more, ids, less } : null;
}
function switchToSolver(P) {
  const p = proposal(P); if (!p) return;
  const before = snapshot(P), s = P.solve;
  P.decisions = Object.fromEntries(s.requests.map((r) => [r.id, { key: r.decision.key, kw: r.decision.delivered_kw }]));
  P.view = solvedView(s); P.accepted = { ...P.accepted, ...Object.fromEntries(p.ids.map((id) => [id, true])) }; P.kept = null;
  record(P, { kind: 'switch', id: p.ids.length === 1 ? p.ids[0] : null, ids: p.ids, n: p.ids.length, delta: P.view.total_eur - before.view.total_eur, before });
  C.toast(t("Switched to the solver's plan: {x}.", { x: eur(P.view.total_eur) }));
}
function proposalNote(P, off) {
  const p = proposal(P); if (!p) return '';
  const row = (id) => {
    const solved = P.solve.requests.find((r) => r.id === id), ms = serving(P.solve, id);
    const theirs = `${label(solved.decision, solved.request)}${ms.length ? ` · ${ms.join(', ')}` : ''}`;
    return `<li><span class="num">${esc(id)}</span><span>${t('Your choice: {d}', { d: esc(Decisions.short(Decisions.get(id))) })}</span><span class="mu">${t("Solver's plan: {d}", { d: esc(theirs) })}</span></li>`;
  };
  return `<section class="pl-prop" role="status" aria-labelledby="pl-p-h"><p class="pl-st" id="pl-p-h"><span class="g check" aria-hidden="true">◆</span>${t("Your choices cost {x} more than the solver's plan.", { x: `<span class="num">${eur(p.more)}</span>` })}</p>
   <p class="mu small">${p.less.length ? t("The solver's plan delivers less power to {ids}. These decisions differ:", { ids: p.less.map(esc).join(', ') }) : t('The solver connects the same requests for less. These decisions differ:')}</p>
   <ul class="pl-prop-l small">${p.ids.map(row).join('')}</ul>
   <div class="pl-acts"><button class="btn pri" data-act="pl-switch" ${off ? 'disabled' : ''}>${t("Switch to the solver's plan")}</button><button class="btn ghost" data-act="pl-keep" ${off ? 'disabled' : ''}>${t('Keep my choices')}</button></div></section>`;
}
// Requests decided on the Requests step that this plan does not include yet.
const pendingMine = (P) => Object.keys(Decisions.all()).length > 0 && (P.seeded ?? null) !== Decisions.sig() && P.solve.requests.some((r) => Decisions.get(r.id));
function readEdit(form) {
  const key = form.querySelector('input[name="pl-dec"]:checked')?.value, kw = +form.querySelector('[name="pl-kw"]')?.value;
  if (!key) return null;
  if (key === 'as_requested') return { key, kw: null };
  if (key === 'dim_14a') return { key, kw: DIM_KW };
  return key === 'limit_power' ? { key, kw: Math.round(kw * 10) / 10 } : { key: 'reject', kw: 0 };
}

/* ---------- PDF ---------- */
async function pdf(P) {
  if (work) return;
  work = 'pdf'; draw();
  const unresolved = P.view.requests.filter((r) => delivered(r.decision) <= 0).map((r) => r.id);
  // build_area reads one_by_one and search, and leaves the feeder of each request row as it is: the rows go by feeder.
  // The saving is the plan's own as it stands (planner.compare): the solve's, or the last check's once edited.
  const v = asItStands(P);
  const plan = { ...P.solve, requests: byFeeder(P.view.requests), measures: P.view.measures, total_eur: P.view.total_eur, holds: P.view.holds, unresolved,
    one_by_one: { total_eur: P.solve.one_by_one_total_eur }, search: { capped: capped(P) },
    comparison: v.comparison || { like_for_like: false, one_by_one_unresolved: [], joint_unresolved: [] }, saving_eur: savingOf(v) };
  const decisions = Object.fromEntries(P.view.requests.map((r) => [r.id, { status: Decisions.state(r.id) }]));
  const plain = (html) => Object.assign(document.createElement('i'), { innerHTML: html }).textContent;
  const history = P.history.map((h) => ({ at: h.at.slice(0, 16).replace('T', ' '), id: h.id || '—', text: plain(historyText(h)) }));
  try {
    const body = { network_id: P.net, plan, decisions, history, lang: getLang() };
    const res = await fetch('/api/plan/report/pdf', post({ ...body, edited: edited(P) }));
    // 404, or 405 while the route does not exist and the static files answer the POST
    if (res.status === 404 || res.status === 405) { C.toast(t('The PDF report is not available yet'), 'check'); return; }
    if (!res.ok) throw new Error((await res.json().catch(() => null))?.error?.message || t('The report could not be written.'));
    const a = Object.assign(document.createElement('a'), { href: URL.createObjectURL(await res.blob()), download: `gridform-${P.net}-area-plan-${getLang()}.pdf` });
    a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  } catch (e) { C.toast(e.message, 'bad'); } finally { work = null; draw(); }
}

/* ---------- growth test ---------- */
// The plan as built: requests at their delivered power (rejected and unresolved ones left out) and its grid measures.
function growthBody(P) {
  const requests = P.view.requests.filter((r) => delivered(r.decision) > 0)
    .map((r) => ({ kind: r.request.kind, bus_id: r.request.bus_id, p_kw: delivered(r.decision), q_kvar: 0 }));
  return { network_id: P.net, requests, measures: P.view.measures.map((m) => m.measure) };
}
const growthSig = (P) => JSON.stringify(growthBody(P));
async function growthTest(P) {
  if (work) return;
  const sig = growthSig(P), body = { ...growthBody(P), level: growthLevel, seeds: GROWTH_SEEDS };
  work = 'growth'; growthErr = null; C.busy(true, t('Testing the plan against growth…')); draw();
  try {
    const r = await C.patientJson('/api/growth/future-proof', C.S.gen, post(body));
    P.growth = { sig, level: r.level, seeds: r.seeds, chargers: r.chargers, holds_share: r.holds_share, first_limit: r.first_limit, verdict: r.verdict };
    commit(P);
  } catch (e) { growthErr = { sig, msg: e.message }; C.toast(e.message, 'bad'); } finally { work = null; C.busy(false); draw('[data-act="pl-grow"]'); }
}
const held = (g) => Math.round(g.holds_share * g.seeds);
const growthLimit = (g) => (held(g) === g.seeds ? t('Closest limit: {x}', { x: limitName(g.first_limit) }) : t('First limit to break: {x}', { x: limitName(g.first_limit) }));
function growthBlock(P, off) {
  const g = P.growth, err = growthErr?.sig === growthSig(P) ? growthErr.msg : null;
  const opt = (l) => `<label><input type="radio" class="sr" name="pl-glevel" value="${l}" ${l === growthLevel ? 'checked' : ''} ${off ? 'disabled' : ''}>${num(l * 100, 0)} %</label>`;
  const button = work === 'growth'
    ? `<button class="btn" disabled aria-busy="true"><span class="spin" aria-hidden="true"></span>${t('Testing…')}</button>`
    : `<button class="btn" data-act="pl-grow" ${off ? 'disabled' : ''}>${t('Test this plan against growth')}</button>`;
  return `<section class="pl-grow" aria-labelledby="pl-g-h"><h3 class="sub-h" id="pl-g-h">${t('Growth')}</h3>
   <fieldset><legend class="small">${t('Share of the other homes that add an 11 kW charger')}</legend><div class="seg wide radio">${GROWTH_LEVELS.map(opt).join('')}</div></fieldset>
   ${button}
   ${err ? `<p class="bad small" role="alert">${esc(err)} ${t('Press the button to try again.')}</p>` : ''}
   ${g ? `<div class="pl-grow-r" role="status"><p>${esc(g.verdict)}</p><p class="mu small">${t('Holds in {n} of {m} draws at {p} adoption.', { n: held(g), m: g.seeds, p: `${num(g.level * 100, 0)} %` })} ${growthLimit(g)}.</p></div>` : ''}</section>`;
}

/* ---------- rendering ---------- */
// Re-render without motion; keep keyboard focus on the same control, or on the fallback when that one is gone.
function draw(fallback) {
  const a = document.activeElement, act = a?.dataset?.act;
  const same = act ? `[data-act="${act}"]${a.dataset.v ? `[data-v="${CSS.escape(a.dataset.v)}"]` : ''}` : null;
  C.renderAll(false);
  const el = [same, fallback].map((s) => s && document.querySelector(s)).find((x) => x && !x.disabled);
  if (el && (a === document.body || !a?.isConnected)) el.focus();
}
const loading = () => `<div class="loading"><i></i><p>${t('Loading the network…')}</p></div>`;
const stepHead = (n, title) => `<div class="ph"><h2>${title}</h2><span class="mu small">${t('Step {n} of 3', { n })}</span></div>`;
const tooMany = () => (C.S.rows.length > MAX ? `<p class="pl-note" role="status"><span class="g check" aria-hidden="true">◆</span>${t('A plan takes at most 120 requests. This list has {n}. Remove some requests to plan it.', { n: C.S.rows.length })}</p>` : '');
const staleBanner = () => `<div class="banner" role="status"><span><span class="g check" aria-hidden="true">◆</span>${t('The requests changed since this plan was made. Solve again.')}</span>${C.S.mode === 'plan' ? '' : `<button class="btn" data-act="mode" data-v="plan">${t('Open the Plan step')}</button>`}</div>`;
// The one saving (planner.compare): one by one minus the plan as it stands, and only when both connect the same
// requests and the plan holds. The plan as it stands is the solve's view until something changes, then the last check's.
const savingOf = (v) => (v.comparison?.like_for_like && Number.isFinite(v.saving_eur) ? v.saving_eur : null);
function asItStands(P) {
  if (P.view.comparison !== undefined) return P.view;
  return edited(P) ? { ...P.view, comparison: null, saving_eur: null } : { ...P.view, comparison: P.solve.comparison, saving_eur: P.solve.saving_eur };
}
// Why there is no saving, from the comparison's reason and the requests it names.
function whyNot(c, P, mine) {
  if (!c) return [t('Not comparable with one by one.')];
  const ids = (xs) => xs.map(esc).join(', '), one = (xs, a, b) => t(xs.length === 1 ? a : b, { ids: ids(xs) });
  if (c.reason === 'joint_fix') return [t('Not comparable: one by one checks each feeder alone and misses what all feeders need together: {m}.', { m: (P.solve.joint_check.fixed_by || []).map((f) => esc(f.title)).join(', ') })];
  if (c.reason === 'does_not_hold') return [mine ? t('Not comparable: your plan does not hold.') : t('Not comparable: the feeder plans do not hold together.')];
  if (c.reason === 'power_unknown') return [t('Not comparable: this plan does not say what power one by one gives each request. Solve again.')];
  const out = [];
  if (c.plan_rejects?.length) out.push(one(c.plan_rejects, 'Not comparable: your plan rejects {ids}, one by one connects it.', 'Not comparable: your plan rejects {ids}, one by one connects them.'));
  if (c.plan_leaves?.length) out.push(one(c.plan_leaves, 'Not comparable: the plan leaves {ids} unconnected, one by one connects it.', 'Not comparable: the plan leaves {ids} unconnected, one by one connects them.'));
  if (c.one_by_one_leaves?.length) out.push(one(c.one_by_one_leaves, 'Not comparable: one by one leaves {ids} unconnected, the plan connects it.', 'Not comparable: one by one leaves {ids} unconnected, the plan connects them.'));
  if (c.plan_less_power?.length) out.push(t('Not comparable: the plan delivers less power to {ids} than one by one.', { ids: ids(c.plan_less_power) }));
  if (c.plan_more_power?.length) out.push(t('Not comparable: the plan delivers more power to {ids} than one by one.', { ids: ids(c.plan_more_power) }));
  if (!out.length && !('plan_rejects' in c)) {   // a plan solved before the comparison named its requests
    const n1 = (c.one_by_one_unresolved || []).length, n2 = (c.joint_unresolved || []).length;
    if (n1) out.push(n1 === 1 ? t('Not comparable: one by one leaves 1 request unconnected.') : t('Not comparable: one by one leaves {n} requests unconnected.', { n: n1 }));
    if (n2) out.push(n2 === 1 ? t('Not comparable: the plan leaves 1 request unconnected.') : t('Not comparable: the plan leaves {n} requests unconnected.', { n: n2 }));
  }
  return out.length ? out : [t('Not comparable with one by one.')];
}
// Total budget of the plan as it stands and its saving against one by one (the area's one by one is the sum over its
// feeders, each walked one by one on its own). Once the plan is changed, the solver's own saving is said once, apart.
function totals(P) {
  const v = asItStands(P), one = P.solve.one_by_one_total_eur, now = v.total_eur, mine = edited(P), save = savingOf(v);
  const solver = savingOf({ comparison: P.solve.comparison, saving_eur: P.solve.saving_eur });
  const money = (x) => `<span class="num">${x < 0 ? signedEur(x) : eur(x)}</span>`;
  const why = () => whyNot(v.comparison, P, mine).map((x) => `<p class="pl-cmp small pl-nc">${x}</p>`).join('');
  let lines;
  if (!mine) lines = save !== null ? `<p class="pl-cmp small">${t('Planned together: {a} · One by one: {b} · Saving: {c}', { a: money(now), b: money(one), c: money(save) })}</p>${save < -0.5 ? costsMore(P) : ''}` : why();
  else {
    lines = save !== null ? `<p class="pl-cmp small">${t('Your plan: {a} · One by one: {b} · Saving: {c}', { a: money(now), b: money(one), c: money(save) })}</p>` : why();
    if (solver !== null) lines += `<p class="pl-cmp small pl-solver">${solver >= -0.5 ? t("The solver's plan saves {x} against one by one.", { x: money(Math.max(solver, 0)) }) : t("The solver's plan costs {x} more than one by one.", { x: money(-solver) })}</p>`;
  }
  return `<div class="tiles two pl-tot"><div class="tile"><span class="tl">${t('Total budget')}</span><span class="tv"><span class="num">${eur(now)}</span></span></div>
   <div class="tile"><span class="tl">${t('Saving vs. one by one')}</span><span class="tv ${save > 0 ? 'ok' : ''}">${save !== null ? money(save) : `<span class="pl-nct">${t('Not comparable')}</span>`}</span></div></div>
   ${lines}
   ${Math.abs(now - P.solve.total_eur) >= 0.5 ? `<p class="small pl-cmp">${t('Your changes: {d} against the solved plan.', { d: `<span class="num">${signedEur(now - P.solve.total_eur)}</span>` })}</p>` : ''}`;
}
// Why planning together costs more, said only when the response shows it: the joint check's own measures cost at
// least the difference. Otherwise the numbers stand alone.
function costsMore(P) {
  const more = -P.solve.saving_eur, fix = (P.solve.joint_check.fixed_by || []).filter((f) => f.cost_eur > 0);
  const x = `<span class="num">${eur(more)}</span>`, fixCost = fix.reduce((a, f) => a + f.cost_eur, 0);
  if (fix.length && fixCost >= more - 0.5) {
    const m = fix.map((f) => `${esc(f.title)} (<span class="num">${eur(f.cost_eur)}</span>)`).join(', ');
    return `<p class="pl-cmp small">${t('Planning together costs {x} more here, because the joint check added this measure: {m}.', { x, m })}</p>`;
  }
  return `<p class="pl-cmp small">${t('Planning together costs {x} more here.', { x })}</p>`;
}
function planStatus(P) {
  const open = P.view.requests.filter((r) => r.decision.key === 'unresolved').length;
  if (open) return `<p class="pl-st bad"><span class="g" aria-hidden="true">▲</span>${t(open === 1 ? '1 request has no allowed option. Change it or try another policy.' : '{n} requests have no allowed option. Change them or try another policy.', { n: open })}</p>`;
  const rej = P.view.requests.filter((r) => r.decision.key === 'reject').length, n = P.view.requests.length - rej;
  const holds = !rej ? t('The plan holds: every request in it fits together.') : !n ? t('No request is connected: all {m} are rejected.', { m: rej })
    : t(n === 1 ? 'The plan holds for the 1 connected request; {m} rejected.' : 'The plan holds for the {n} connected requests; {m} rejected.', { n, m: rej });
  return P.view.holds ? `<p class="pl-st ok"><span class="g" aria-hidden="true">●</span>${holds}</p>`
    : `<p class="pl-st bad"><span class="g" aria-hidden="true">▲</span>${t('The plan does not hold with these decisions. Change a decision back, or solve again.')}</p>`;
}
// The solver's note describes the solved plan; once a decision is changed it no longer does.
const edited = (P) => P.history.some((h) => h.kind === 'change' || h.kind === 'seed' || h.kind === 'switch');
const editedLine = (P) => (edited(P) ? `<p class="pl-note"><span class="g check" aria-hidden="true">◆</span>${t('You changed the solved plan. The totals below are for your version.')}</p>` : '');
const capped = (P) => P.solve.feeders.some((f) => f.capped);
const searchLine = (P) => (edited(P) ? '' : `<p class="foot">${capped(P) ? t('Best plan found within the search limit.') : t('Cheapest plan built from the measures the one-by-one options offered.')}</p>`);
const decidedCount = (P) => P.view.requests.filter((r) => Decisions.state(r.id) !== 'open').length;
const allAccepted = (P) => P.view.requests.every((r) => P.accepted[r.id] || r.decision.key === 'unresolved');
function policyPick() {
  const opt = (p) => { const [title, line] = policyText(p); return `<label class="pl-pol"><input type="radio" name="pl-policy" value="${p}" ${policy === p ? 'checked' : ''} ${work ? 'disabled' : ''}><span><b>${title}</b><span class="mu small">${line}</span></span></label>`; };
  return `<fieldset class="pl-pols"><legend class="sub-h">${t('What may the plan use?')}</legend>${POLICIES.map(opt).join('')}</fieldset>`;
}
function solveButton(P) {
  if (work === 'solve') return `<button class="btn pri pl-solve" disabled aria-busy="true"><span class="spin" aria-hidden="true"></span>${t('Solving…')}</button><p class="mu small" role="status">${t('Solving the area plan. This can take about a minute.')}</p>`;
  return `<button class="btn pri pl-solve" data-act="pl-solve" ${work || C.S.rows.length > MAX ? 'disabled' : ''}>${P ? t('Solve again') : t('Solve')}</button>`;
}
export function left() {
  const S = C.S;
  if (!S.topo) return loading();
  const { P, stale } = current();
  if (S.mode === 'report') return reportLeft(P, stale);
  if (!S.rows.length) return `${stepHead(2, t('Plan'))}<div class="empty-state"><p class="lead">${t('There are no requests to plan yet.')}</p><button class="btn" data-act="mode" data-v="requests">${t('Go to Requests')}</button></div>`;
  return `${stepHead(2, t('Plan'))}
  <p class="foot">${t('Plan all requests, feeder by feeder. The tool looks for the cheapest grid measures on each feeder, then checks all feeders together.')}</p>
  ${policyPick()}${tooMany()}${solveButton(P)}
  ${P && !stale ? `${proposalNote(P, !!work)}${editedLine(P)}${totals(P)}${robustLine(P)}${searchLine(P)}${planStatus(P)}${growthBlock(P, !!work)}<button class="btn" data-act="mode" data-v="report">${t('Next: Report')}</button>` : ''}`;
}
export function right() {
  const S = C.S;
  if (!S.topo) return loading();
  const { P, stale } = current();
  if (S.mode === 'report') return reportRight(P, stale);
  if (!P) return `<div class="empty-state pl"><p class="lead">${t('No plan yet.')}</p><p class="mu">${t('Choose what the plan may use, then press Solve.')}</p>${mineList()}</div>`;
  const off = stale || !!work;
  return `<div class="pl">${stale ? staleBanner() : ''}${!stale && pendingMine(P) ? mineNote(off) : ''}
  <section aria-labelledby="pl-d-h"><div class="pl-hrow"><h3 class="sub-h" id="pl-d-h">${t('Decisions')} <span class="mu">${t('{n} of {m} decided', { n: decidedCount(P), m: P.view.requests.length })}</span></h3>
   <button class="btn" data-act="pl-acceptall" ${off || allAccepted(P) ? 'disabled' : ''}>${t('Accept all')}</button></div>
   ${work === 'check' ? `<p class="mu small" role="status"><span class="spin" aria-hidden="true"></span>${t('Checking the plan with the new decision…')}</p>` : ''}
   <div class="pl-fds">${groups(P).map((g) => feederSection(P, g, off)).join('')}${stationSection(P)}</div></section>
  ${jointPanel(P)}
  <section aria-labelledby="pl-h-h">${historyList(P, off)}</section></div>`;
}
/* ---------- decisions from the Requests step ---------- */
function mineList() {
  const ids = rows().map((r) => r.id).filter((id) => Decisions.get(id));
  if (!ids.length) return '';
  return `<section class="pl-mine" aria-labelledby="pl-m-h"><h3 class="sub-h" id="pl-m-h">${t('Decided on the Requests step')}</h3>
   <ul class="pl-ms">${ids.map((id) => `<li class="card" data-id="${esc(id)}"><span class="num">${esc(id)}</span> ${Decisions.statusHtml(id)}</li>`).join('')}</ul>
   <p class="mu small">${t('The plan starts from these decisions. Solve to plan the other requests and check all of them together.')}</p></section>`;
}
const mineNote = (off) => `<div class="banner" role="status"><span><span class="g check" aria-hidden="true">◆</span>${t('Your decisions on the Requests step changed since this plan was made.')}</span><button class="btn" data-act="pl-seed" ${off ? 'disabled' : ''}>${t('Check them with the plan')}</button></div>`;
/* ---------- feeders ---------- */
// One group per planned feeder, in feeder order: its request rows and the grid measures on its cables.
function groups(P) {
  return P.solve.feeders.map((f) => ({ feeder: f.feeder, requests: P.view.requests.filter((r) => r.feeder === f.feeder),
    measures: P.view.measures.filter((m) => m.feeder === f.feeder) }));
}
const stationMeasures = (P) => P.view.measures.filter((m) => m.feeder === STATION);
const costOf = (ms) => ms.reduce((a, m) => a + m.cost_eur, 0);
const byFeeder = (list) => [...list].sort((a, b) => a.feeder - b.feeder);
const andList = (xs) => (xs.length < 2 ? `${xs[0] ?? ''}` : t('{a} and {b}', { a: xs.slice(0, -1).join(', '), b: xs.at(-1) }));
const requestCount = (n) => (n === 1 ? t('1 request') : t('{n} requests', { n }));
// Native <details>: open unless the planner folded it; the fold survives every re-render.
function fold(key, summary, body) {
  return `<details class="pl-fd" data-feeder="${esc(key)}" ${closed.has(String(key)) ? '' : 'open'}><summary>${summary}</summary><div class="pl-fd-b">${body}</div></details>`;
}
function feederSection(P, g, off) {
  const summary = `<span class="pl-fd-t"><b>${t('Feeder {f}', { f: g.feeder })}</b> · ${requestCount(g.requests.length)} · <span class="num">${eur(costOf(g.measures))}</span></span>`;
  const measures = g.measures.length ? measureList(g.measures) : `<p class="mu small">${t('No grid measure on this feeder.')}</p>`;
  return fold(g.feeder, summary, `${measures}<ol class="pl-rows">${g.requests.map((r) => decisionRow(P, r, off)).join('')}</ol>`);
}
function stationSection(P) {
  const ms = stationMeasures(P);
  if (!ms.length) return '';
  const summary = `<span class="pl-fd-t"><b>${t('Station (shared by all feeders)')}</b> · <span class="num">${eur(costOf(ms))}</span></span>`;
  return fold(STATION, summary, measureList(ms));
}
// Where a measure comes from: added by the joint check, or chosen by one or more feeder plans (then needed once).
function origin(m) {
  if (m.label === JOINT_LABEL) return `<span class="tag soft pl-jt"><span aria-hidden="true">✚ </span>${t('Added by the joint check')}</span>`;
  const by = m.chosen_by || [];
  if (by.length > 1) return `<span class="small">${t('Chosen by feeders {list}, needed once', { list: andList(by) })}</span>`;
  return by.length ? `<span class="small">${t('Chosen by feeder {f}', { f: by[0] })}</span>` : '';
}
const where = (m) => (m.feeder === STATION ? t('Station') : t('Feeder {f}', { f: m.feeder }));
function measureList(ms, withFeeder = false) {
  return `<ul class="pl-ms">${ms.map((m) => `<li class="card"><div class="pl-hrow"><b class="srv">${esc(m.title)}</b><span class="num">${eur(m.cost_eur)}</span></div>
   ${withFeeder || origin(m) ? `<div class="pl-hrow">${withFeeder ? `<span class="tag soft">${where(m)}</span>` : ''}${origin(m)}</div>` : ''}<div class="mu small">${servesText(m)}</div></li>`).join('')}</ul>`;
}
// "All feeders together": the verdict of the last joint run of all feeder plans, never colour alone.
function jointVerdict(j) {
  if (j.holds) return `<p class="pl-st ok"><span class="g" aria-hidden="true">✓</span>${t('All plans hold together.')}</p>`;
  const more = j.problem_count - j.problems.length;
  return `<p class="pl-st bad"><span class="g" aria-hidden="true">✗</span>${t('The plans do not hold together:')}</p>
   <ul class="pl-probs">${j.problems.map((p) => `<li class="srv">${esc(p.text)}</li>`).join('')}</ul>
   ${more > 0 ? `<p class="mu small">${more === 1 ? t('1 more problem.') : t('{n} more problems.', { n: more })}</p>` : ''}`;
}
const fixLine = (j) => (j.fixed_by ? `<p class="small">${t('Fixed by the joint check: {label}', { label: j.fixed_by.map((f) => esc(f.title)).join(', ') })}</p>` : '');
function runsLine(j) {
  if (j.after === 'requests') return j.runs ? t('Checked with your decisions from the Requests step: 1 calculation.') : t('Your decisions from the Requests step leave no request in the plan.');
  if (j.after === 'change') return j.runs === 1 ? t('Checked again after your change: 1 calculation.') : t('Checked again after your change: {n} calculations.', { n: j.runs });
  return j.runs === 1 ? t('Checked when the plan was solved: 1 calculation.') : t('Checked when the plan was solved: {n} calculations.', { n: j.runs });
}
function jointPanel(P) {
  const j = P.view.joint;
  return `<section class="pl-joint ${j.holds ? 'is-ok' : 'is-bad'}" aria-labelledby="pl-j-h" data-after="${esc(j.after)}">
   <h3 class="sub-h" id="pl-j-h">${t('All feeders together')}</h3>
   <div role="status">${jointVerdict(j)}${fixLine(j)}<p class="mu small pl-runs">${runsLine(j)}</p></div></section>`;
}
function decisionRow(P, r, off) {
  const d = r.decision, decided = !!P.accepted[r.id], mine = Decisions.get(r.id) && P.history.some((h) => h.kind === 'seed' && h.ids?.includes(r.id));
  const acts = edit?.id === r.id ? changeForm(r)
    : `<div class="pl-acts"><button class="btn" data-act="pl-accept" data-v="${esc(r.id)}" ${off || decided || d.key === 'unresolved' ? 'disabled' : ''}>${t('Accept')}</button><button class="btn ghost" data-act="pl-change" data-v="${esc(r.id)}" ${off ? 'disabled' : ''}>${t('Change')}</button></div>`;
  return `<li class="pl-row" data-id="${esc(r.id)}"><div class="pl-hrow"><span><span class="num">${esc(r.id)}</span> · ${esc(reqTitle(r.request))} · <span class="mu">${esc(busName(r.request.bus_id))}</span></span>
   <span class="tag soft">${Decisions.stateHtml(Decisions.state(r.id))}</span></div>
   ${mine ? `<div class="small pl-mine-l">${t('Your choice: {d}', { d: esc(Decisions.short(Decisions.get(r.id))) })}</div>` : ''}
   <div class="pl-dec"><span>${esc(label(d, r.request))}</span><span class="num mu">${t('Cost share {v}', { v: eur(shareOf(r)) })}</span></div>
   <div class="small">${pill(status(r, P))}</div>${acts}</li>`;
}
function changeForm(r) {
  const req = r.request, cur = edit.key, opt = (key, text, extra = '') => `<label class="pl-opt"><input type="radio" name="pl-dec" value="${key}" ${cur === key ? 'checked' : ''}><span>${text}</span>${extra}</label>`;
  const kw = edit.kw ?? Math.max(0.1, Math.round(req.p_kw * 5) / 10), max = Number.isFinite(+req.p_kw) ? +req.p_kw : 0;
  return `<form class="pl-edit" data-form="pl-edit" data-v="${esc(r.id)}"><fieldset><legend class="sr">${t('Decision for {id}', { id: esc(r.id) })}</legend>
   ${opt('as_requested', t('Full power ({p})', { p: kwOf(req.p_kw) }))}
   ${req.kind === 'ev' && req.p_kw > DIM_KW ? opt('dim_14a', t('Dimming to {p} when the grid is stressed (§14a)', { p: kwOf(DIM_KW) })) : ''}
   ${opt('limit_power', t('Limit to'), `<input class="pl-kw num" name="pl-kw" type="number" inputmode="decimal" min="0.1" max="${max}" step="0.1" value="${kw}" aria-label="${esc(t('Power limit in kW'))}"><span class="mu">kW</span>`)}
   ${opt('reject', t('Reject the request'))}</fieldset>
   <div class="pl-acts"><button class="btn pri" type="submit">${t('Check and apply')}</button><button class="btn ghost" type="button" data-act="pl-cancel">${t('Cancel')}</button></div></form>`;
}
function historyText(h) {
  if (h.kind === 'switch') return h.n === 1 ? t("Switched to the solver's plan: 1 decision changed") : t("Switched to the solver's plan: {n} decisions changed", { n: h.n });
  if (h.kind === 'seed') return h.n === 1 ? t('Took 1 decision from the Requests step') : t('Took {n} decisions from the Requests step', { n: h.n });
  if (h.kind === 'accept_all') return t('Accepted all open decisions ({n})', { n: h.n });
  if (h.kind === 'accept') return t('Accepted: {d}', { d: esc(label(h.to, h.request)) });
  return `${esc(label(h.from, h.request))} → ${esc(label(h.to, h.request))}`;
}
function historyList(P, off) {
  const time = (iso) => new Date(iso).toLocaleTimeString(getLang() === 'de' ? 'de-DE' : 'en-GB', { hour: '2-digit', minute: '2-digit' });
  const head = `<div class="pl-hrow"><h3 class="sub-h" id="pl-h-h">${t('History')}</h3><button class="btn ghost" data-act="pl-undo" ${off || !P.history.at(-1)?.before ? 'disabled' : ''}>${t('Undo last action')}</button></div>`;
  if (!P.history.length) return `${head}<p class="mu small">${t('No changes yet. Each Accept or Change is listed here.')}</p>`;
  return `${head}<ol class="pl-hist" reversed>${P.history.slice().reverse().map((h) => `<li><span class="num mu">${time(h.at)}</span><span class="num">${h.id ? esc(h.id) : t('All')}</span><span>${historyText(h)}</span><span class="num">${signedEur(h.delta)}</span></li>`).join('')}</ol>`;
}

/* ---------- report ---------- */
function reportLeft(P, stale) {
  const head = stepHead(3, t('Report'));
  if (!P) return `${head}<div class="empty-state"><p class="lead">${t('There is no plan yet. Make one in the Plan step.')}</p><button class="btn pri" data-act="mode" data-v="plan">${t('Go to the Plan step')}</button></div>`;
  const j = P.view.joint;
  return `${head}${editedLine(P)}${totals(P)}${planStatus(P)}
  <div class="pl-jl"><p class="small"><b>${t('All feeders together')}</b></p>${jointVerdict(j)}${fixLine(j)}</div>
  <p class="small pl-cmp">${t('{n} of {m} decisions made.', { n: decidedCount(P), m: P.view.requests.length })}</p>
  ${P.growth ? `<p class="small pl-cmp pl-grow-l">${t('Growth test at {p} adoption: holds in {n} of {m} draws.', { p: `${num(P.growth.level * 100, 0)} %`, n: held(P.growth), m: P.growth.seeds })} ${growthLimit(P.growth)}.</p>` : ''}
  <button class="btn pri pl-pdf" data-act="pl-pdf" ${work ? 'disabled' : ''} ${work === 'pdf' ? 'aria-busy="true"' : ''}>${work === 'pdf' ? '<span class="spin" aria-hidden="true"></span>' : ''}${t('Download area report (PDF)')}</button>
  ${searchLine(P)}${stale ? `<p class="foot">${t('This report shows the old plan.')}</p>` : ''}`;
}
function reportRight(P, stale) {
  if (!P) return `<div class="empty-state pl"><p class="mu">${t('The report lists every decision, the grid measures and the budget once a plan exists.')}</p></div>`;
  const row = (r) => `<tr><td class="num">${esc(r.feeder)}</td><td><span class="num">${esc(r.id)}</span> ${esc(reqTitle(r.request))}<br><span class="mu small">${esc(busName(r.request.bus_id))}</span></td>
    <td>${pill(aloneText(r))}</td><td>${esc(label(r.decision, r.request))}</td><td class="num">${kwOf(delivered(r.decision))}</td>
    <td>${esc(whoPays(r.decision))}</td><td class="num">${eur(shareOf(r))}</td><td data-status>${Decisions.stateHtml(Decisions.state(r.id))}</td></tr>`;
  return `<div class="pl">${stale ? staleBanner() : ''}
  <section aria-labelledby="rp-o-h"><h3 class="sub-h" id="rp-o-h">${t('Overview')}</h3>
   <div class="scroll pl-scroll"><table class="tbl wrap pl-tbl"><thead><tr><th>${t('Feeder')}</th><th>${t('Request')}</th><th>${t('Alone')}</th><th>${t('Decision')}</th><th>${t('Delivered')}</th><th>${t('Who pays')}</th><th>${t('Cost share')}</th><th>${t('Status')}</th></tr></thead>
   <tbody>${byFeeder(P.view.requests).map(row).join('')}</tbody></table></div></section>
  <section aria-labelledby="rp-m-h"><h3 class="sub-h" id="rp-m-h">${t('Grid measures')}</h3>${P.view.measures.length ? measureList(P.view.measures, true) : `<p class="mu">${t('No grid measure is needed.')}</p>`}</section>
  <section aria-labelledby="rp-a-h"><h3 class="sub-h" id="rp-a-h">${t('Assumptions')}</h3><ul class="pl-asm srv">${(P.solve.assumptions || []).map((a) => `<li>${esc(a)}</li>`).join('')}</ul>
   <p class="foot srv">${esc(P.solve.note || '')}</p></section></div>`;
}

/* ---------- interaction: called from the app's delegated click handler ---------- */
export function onAct(act, v) {
  if (!act.startsWith('pl-')) return false;
  const { P, stale } = current();
  if (act === 'pl-solve') { solve(); return true; }
  if (!P) return true;
  if (act === 'pl-pdf') { pdf(P); return true; }
  if (act === 'pl-grow') { if (!stale) growthTest(P); return true; }
  if (stale || work) return true;
  if (act === 'pl-seed') { seed(P); return true; }
  if (act === 'pl-switch') { switchToSolver(P); edit = null; draw('[data-act="pl-undo"]'); return true; }
  if (act === 'pl-keep') { P.kept = viewSig(P); commit(P); draw('[data-act="pl-solve"]'); return true; }
  if (act === 'pl-accept') accept(P, v);
  else if (act === 'pl-acceptall') acceptAll(P);
  else if (act === 'pl-undo') { undo(P); edit = null; }
  else if (act === 'pl-change') { const d = P.decisions[v]; edit = { id: v, key: d.key === 'unresolved' ? 'as_requested' : d.key, kw: d.key === 'limit_power' ? d.kw : null }; }
  else if (act === 'pl-cancel') edit = null;
  draw(v ? `[data-act="pl-change"][data-v="${CSS.escape(v)}"]` : '[data-act="pl-undo"]');
  if (act === 'pl-change') document.querySelector(`.pl-edit input[name="pl-dec"]:checked`)?.focus();
  return true;
}
// A feeder section folded by the planner stays folded; opened with a pointer, its body eases in (not on keys).
document.addEventListener('pointerdown', (e) => { pointerOpen = !!e.target.closest?.('details.pl-fd > summary'); }, true);
document.addEventListener('keydown', () => { pointerOpen = false; }, true);
document.addEventListener('toggle', (e) => {
  const d = e.target;
  if (!d.matches?.('details.pl-fd')) return;
  if (d.open) closed.delete(d.dataset.feeder); else closed.add(d.dataset.feeder);
  if (d.open && pointerOpen) d.querySelector(':scope > .pl-fd-b')?.classList.add('pl-in');
  pointerOpen = false;
}, true);
document.addEventListener('change', (e) => {
  if (e.target.name === 'pl-policy') policy = e.target.value;
  if (e.target.name === 'pl-glevel') growthLevel = +e.target.value;
  if (e.target.name === 'pl-dec' && edit) edit.key = e.target.value;
});
document.addEventListener('input', (e) => { if (e.target.name === 'pl-kw' && edit) { edit.kw = +e.target.value; const r = e.target.closest('label')?.querySelector('input[type="radio"]'); if (r) { r.checked = true; edit.key = 'limit_power'; } } });
document.addEventListener('submit', (e) => {
  if (e.target.dataset?.form !== 'pl-edit') return;
  e.preventDefault();
  const { P, stale } = current(), d = readEdit(e.target), id = e.target.dataset.v;
  if (!P || stale || work || !d) return;
  const req = P.view.requests.find((r) => r.id === id)?.request;
  if (d.key === 'limit_power' && !(d.kw > 0 && d.kw <= req.p_kw)) { C.toast(t('Enter a limit above 0 and at most {p}.', { p: kwOf(req.p_kw) }), 'check'); return; }
  change(P, id, d);
});
