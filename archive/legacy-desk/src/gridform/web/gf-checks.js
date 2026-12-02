// Extra checks for a selected request: the Rules tab (VDE-AR-N 4105 voltage change, single-phase connection,
// short circuit), "Compare by cost" under Fixes and the Year view in the Day tab.
// The app hands over its state and request helpers through init(). Results are cached per request list.
import { esc, busName, marginBar, xyChart, monthBars, batteryChart } from './gf-viz.js';
import { t, num, getLang } from './gf-i18n.js';

let A = null;   // { S, patientJson, devices, render(animate) }
export function init(app) { A = app; }

const stores = new WeakMap();   // request list -> results; a new list starts empty
function store() {
  let s = stores.get(A.S.batch);
  if (!s) stores.set(A.S.batch, (s = { vc: {}, ph: {}, sc: {}, phases: {}, cost: {}, costIn: {}, draft: {}, editOpen: {}, open: {}, year: {}, batt: {} }));
  return s;
}
let view = 'day';                 // Day tab: 'day' | 'year'
let chain = Promise.resolve();    // the server runs one calculation at a time: ask one after another

const G = { ok: '●', check: '◆', bad: '▲' };
const status = (tone, word) => `<span class="${tone}"><span class="g" aria-hidden="true">${G[tone]}</span>${word}</span>`;
// English text with the German term beside it; in German the term would only repeat, so it is left out.
const de = (en, term) => (getLang() === 'de' ? en : `${en} <span class="mu" lang="de">${esc(term)}</span>`);
// Server texts with a stable key are translated by that key in German; English shows the server text unchanged.
const keyed = (labels, key, server) => (getLang() === 'de' && labels[key] ? labels[key] : server);
// Long explanations from the server stay English; in German one muted line above them says so.
const enNote = () => (getLang() === 'de' ? `<p class="mu small srv-en">${t('Explanations from the calculation engine are shown in English.')}</p>` : '');
const date = (iso) => (getLang() === 'de' && /^\d{4}-\d{2}-\d{2}$/.test(iso || '') ? new Date(`${iso}T12:00:00`).toLocaleDateString('de-DE', { day: '2-digit', month: '2-digit', year: 'numeric' }) : iso || '');
const N = (v, d = 1) => `<span class="num">${num(v, d)}</span>`;
const eur = (v) => `${num(v, 0)} €`;
const loading = (text) => `<div class="loading"><i></i><p>${text}</p></div>`;
const failed = (err, slot) => `<p class="bad">${esc(err)}</p><div class="actions-row"><button class="btn" data-act="ck-retry" data-v="${slot}">${t('Try again')}</button></div>`;
const assumptions = (list, extra = '', note = true) => `${note ? enNote() : ''}<details class="skipped ck-ass"><summary>${t('Assumptions behind this check')}</summary>${list.map((a) => `<div>${esc(a)}</div>`).join('')}${extra}</details>`;
const card = (cls, head, tag, body) => `<section class="card ck ${cls}"><div class="ck-h"><h3>${head}</h3>${tag ? `<span class="tag soft">${esc(tag)}</span>` : ''}</div>${body}</section>`;
const settled = (d, slot, text, fn) => (!d || d === 'loading' ? loading(text) : d.error ? failed(d.error, slot) : fn(d));
const reqBody = (r, extra) => ({ network_id: A.S.net, request: { kind: r.kind, bus_id: r.bus, p_kw: r.p }, existing: A.devices(r), ...extra });
const variant = () => A.S.batch.variants[A.S.sel];

function load(slot, key, url, body) {
  const st = store(), { batch, gen, sel, tab } = A.S;
  st[slot][key] = 'loading';
  chain = chain.then(async () => {
    if (batch !== A.S.batch || gen !== A.S.gen) { delete st[slot][key]; return; }
    try { st[slot][key] = await A.patientJson(url, gen, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) }); }
    catch (e) { st[slot][key] = { error: e.message }; }
    if (A.S.batch === batch && (A.S.mode === 'requests' || A.S.mode === 'project') && A.S.sel === sel && A.S.tab === tab) A.render(false);
  });
}

export const rulesLabel = () => t('Rules');

/* ---------- Rules tab ---------- */
const phasesOf = (id) => store().phases[id] ?? (A.S.meta?.[id]?.phases === 1 ? 1 : 3);
export function rulesTab({ req }) {
  const id = A.S.sel, st = store(), ph = phasesOf(id), pk = `${id}|${ph}`, m = { measures: req.measures || [] };
  if (st.vc[id] === undefined) load('vc', id, '/api/rules/voltage-change', reqBody(req, m));
  if (st.ph[pk] === undefined) load('ph', pk, '/api/phase', reqBody(req, { ...m, phases: ph }));
  if (st.sc[id] === undefined) load('sc', id, '/api/shortcircuit', reqBody(req, m));
  return `<p class="foot">${t('Three checks from the German connection rules. Each one is its own calculation and loads in turn.')}</p>
  ${vcCard(st.vc[id])}${phaseCard(req, st.ph[pk], ph)}${scCard(st.sc[id])}`;
}

function vcCard(d) {
  return card('ck-vc', de(t('3 % voltage change'), 'Spannungsänderung'), 'VDE-AR-N 4105', settled(d, 'vc', t('Calculating the voltage change from all generators…'), (d) => {
    if (!d.applies) return `<p class="mu">${t('This rule is for generators, such as solar plants. An EV charger is a load, so it does not apply here.')}</p>`;
    const lim = d.limit_percent, mb = lim - d.before.max_rise_percent, ma = lim - d.after.max_rise_percent;
    const largest = d.largest_pv_kw == null ? t('none') : d.largest_pv_capped ? t('{kw} kW or more', { kw: num(d.largest_pv_kw, 1) }) : `${num(d.largest_pv_kw, 1)} kW`;
    return `<div class="ck-st">${status(d.holds ? 'ok' : 'bad', d.holds ? t('Fits the 3 % rule') : t('Does not fit the 3 % rule'))}</div>
    <p>${t('Voltage rise from all generators: {before} % today, {after} % with this request. The limit is {limit} %.', { before: N(d.before.max_rise_percent, 2), after: N(d.after.max_rise_percent, 2), limit: N(lim, 0) })}</p>
    <div class="margin"><div class="mrow"><span>${t('Room before the request')}</span><span class="num">${t('{v} pp', { v: num(mb, 2) })}</span></div>
     ${marginBar(mb, ma, 'pp')}
     <div class="mrow"><span>${ma >= 0 ? t('Room left') : t('Over the limit by')}</span><span class="num ${ma >= 0 ? 'ok' : 'bad'}">${t('{v} pp', { v: num(Math.abs(ma), 2) })}</span></div>
     <div class="legend-row"><span><i class="sw used"></i>${t('added by the request')}</span><span><i class="sw left"></i>${t('left')}</span>${ma < 0 ? `<span><i class="sw short"></i>${t('over the limit')}</span>` : ''}</div></div>
    <div class="kv"><span>${t('Largest solar that fits here')}</span><span class="num">${largest}</span><span>${t('Highest rise at')}</span><span>${esc(busName(d.after.bus))}</span></div>
    ${assumptions(d.assumptions)}`;
  }));
}

function phaseCard(req, d, ph) {
  const sw = `<div class="seg wide ck-seg" role="group" aria-label="${t('How the device is connected')}"><button data-act="ck-phases" data-v="3" aria-pressed="${ph === 3}">${t('Three-phase')}</button><button data-act="ck-phases" data-v="1" aria-pressed="${ph === 1}">${t('Single-phase')}</button></div>`;
  return card('ck-ph', de(t('Single-phase connection'), 'einphasiger Anschluss'), 'VDE-AR-N 4100 / 4105', sw + settled(d, 'ph', t('Calculating each phase on its own…'), (d) => {
    const ev = req.kind === 'ev', ext = ev ? 'lowest' : 'highest', lim = ev ? d.limits.min_voltage_pu : d.limits.max_voltage_pu;
    const vt = (s) => { const v = s[ext].vm_pu, out = ev ? v < lim : v > lim; return { v, phase: s[ext].phase, tone: out ? 'bad' : Math.abs(v - lim) < 0.01 ? 'check' : 'ok' }; };
    const WORD = { ok: t('within limit'), check: t('near limit'), bad: t('outside limit') };
    const vtile = (label, s) => { const x = vt(s); return `<div class="tile"><span class="tl">${label}</span><span class="tv ${x.tone}"><span class="g" aria-hidden="true">${G[x.tone]}</span><span class="num">${num(x.v, 3)}</span><small>p.u.</small></span><span class="td">${t('phase {p}', { p: esc(x.phase) })} · <span class="${x.tone}">${WORD[x.tone]}</span></span></div>`; };
    const three = d.summary.three_phase, one = d.summary.single_phase, r = d.rule, ul = d.unbalance_limit_percent;
    const vLabel = ev ? t('Lowest phase voltage') : t('Highest phase voltage');
    const note = `<p class="foot">${t('This check covers voltage and unbalance, not cable loading.')}</p>`;
    if (ph === 3 || !one) {
      return `<div class="ck-st">${status(three.holds ? 'ok' : 'bad', three.holds ? t('Fits on three phases') : t('Outside a limit even on three phases'))}</div>
      <div class="kv"><span>${vLabel}</span><span class="num ${vt(three).tone}">${num(vt(three).v, 3)} p.u.</span><span>${t('Phase rule')}</span><span>${status('ok', t('Allowed'))}</span></div>
      <p class="mu">${t('Switch to “Single-phase” to see this device on one phase, and whether the {lim} kVA rule allows it.', { lim: num(r.limit_kva, 1) })}</p>${note}${assumptions(d.assumptions)}`;
    }
    const ut = one.max_unbalance_percent > ul ? 'bad' : 'ok';
    const meaning = !r.holds ? t('The connection rules do not allow {kva} kVA on one phase. A device this size must be connected to all three phases.', { kva: num(r.apparent_power_kva, 1) })
      : one.holds ? t('On one phase this device stays inside the voltage and unbalance limits.')
      : three.holds ? t('On one phase this device breaks a limit that it keeps on three phases. Connect it to all three phases.')
      : t('It breaks a limit even on three phases, so the choice of phases alone does not solve it.');
    return `<div class="ck-st" data-ck-rule>${status(r.holds ? 'ok' : 'bad', r.holds ? t('Allowed on one phase') : t('Not allowed on one phase'))}</div>
    <p>${t('{kva} kVA on one phase; the limit is {lim} kVA ({std}).', { kva: N(r.apparent_power_kva, 1), lim: N(r.limit_kva, 1), std: esc(r.standard) })}</p>
    <div class="sub-h">${vLabel}</div>
    <div class="tiles two">${vtile(t('Single-phase'), one)}${vtile(t('Three-phase'), three)}</div>
    <div class="kv"><span>${de(t('Voltage unbalance'), 'Spannungsunsymmetrie')}</span><span>${status(ut, `<span class="num">${num(one.max_unbalance_percent, 2)} %</span>`)} <span class="mu">${t('limit {l} %', { l: num(ul, 0) })}</span></span></div>
    <div class="plain"><span class="eyebrow">${t('What it means')}</span><p>${meaning}</p></div>${note}${assumptions(d.assumptions)}`;
  }));
}

const SC = () => ({ ok: ['ok', t('Passes')], check: ['check', t('Check with real fuse data')], fails: ['bad', t('Fails')] });
const SC_TITLE = () => ({ feeder_fuse_carries_load: t('Feeder fuse carries the load'), connection_fuse_trips: t('House connection fuse trips on a fault at the home'),
  feeder_reach: t('Feeder fuse trips on a fault at the home'), switchgear_withstands: t('Station switchgear withstands the fault current') });
const SC_NOTE = () => ({ ok: t('Every check holds.'), check: t("A check fails only against a fuse size this tool assumed. Repeat it with the operator's real fuse data."),
  fails: t('A check fails against a rating that was entered or is fixed.') });
function scCard(d) {
  return card('ck-sc', de(t('Short circuit and protection'), 'Kurzschluss und Schutz'), 'IEC 60909', settled(d, 'sc', t('Calculating fault currents along the feeder…'), (d) => {
    const [tone, word] = SC()[d.status] || SC().fails, fb = d.fault_currents.before, fa = d.fault_currents.after;
    const ff = d.feeder_fuse, cf = d.connection_fuse, gs = d.grid_strength;
    const assumed = (on) => (on ? ` <span class="tag soft">${t('assumed')}</span>` : '');
    const ctile = (label, v, sub) => `<div class="tile"><span class="tl">${label}</span><span class="tv"><span class="num">${v}</span></span><span class="td">${sub}</span></div>`;
    const item = (c) => {
      const info = !c.counts, dg = c.unit === 'kA' ? 2 : 0;
      const [ct, cw] = c.holds ? ['ok', t('passes')] : info ? ['check', t('does not pass')] : c.assumed_limit ? ['check', t('fails with an assumed fuse')] : ['bad', t('fails')];
      return `<li><span class="ck-row">${status(ct, cw)}${info ? `<span class="tag soft">${t('information')}</span>` : ''}${c.assumed_limit ? `<span class="tag soft">${t('assumed limit')}</span>` : ''}</span>
      <b>${esc(keyed(SC_TITLE(), c.key, c.title.replace(/\s*\(information\)\s*$/i, '')))}</b>
      <span class="num small">${t('{v} {u}, limit {l} {u}', { v: num(c.value, dg), l: num(c.limit, dg), u: esc(c.unit) })}${c.value_before != null ? ' · ' + t('before {v} {u}', { v: num(c.value_before, dg), u: esc(c.unit) }) : ''}</span>
      <span class="mu small">${esc(c.detail)}</span></li>`;
    };
    const reach = d.checks.find((c) => c.key === 'feeder_reach');
    const pts = (k) => d.profile.map((p) => [p.dist_m, p[k]]);
    const last = d.profile[d.profile.length - 1] || {};
    const step = (last.dist_m || 0) > 600 ? 200 : (last.dist_m || 0) > 250 ? 100 : 50;
    const xt = []; for (let x = 0; x <= (last.dist_m || 0) - step * 0.4; x += step) xt.push([x, String(x)]);
    const chart = d.profile.length > 1 ? xyChart([
      { cls: 'xy-a', pts: pts('ik3_max_ka'), label: `Ik3 max ${num(last.ik3_max_ka, 2)} kA` },
      { cls: 'xy-b', pts: pts('ik1_min_ka'), label: `Ik1 min ${num(last.ik1_min_ka, 2)} kA` }],
    { label: t('Fault current along the cable from the substation to {home}', { home: busName(last.bus) }), log: true, h: 190, xTicks: xt, xUnit: t('metres from substation · kA, log scale'),
      limits: reach ? [{ v: reach.limit, below: true, text: t('feeder fuse needs {v} kA', { v: num(reach.limit, 2) }) }] : [] }) : '';
    return `<div class="ck-st">${status(tone, word)}</div>${d.status_note ? `<p class="mu small">${esc(keyed(SC_NOTE(), d.status, d.status_note))}</p>` : ''}
    <div class="tiles">${ctile(t('Ik1 min at the home'), num(fa.ik1_min_ka, 2) + '<small>kA</small>', t('before {v}', { v: num(fb.ik1_min_ka, 2) }))}
     ${ctile(t('Ik3 max at the home'), num(fa.ik3_max_ka, 2) + '<small>kA</small>', t('station {v} kA', { v: num(d.station.ik3_max_ka, 1) }))}
     ${ctile(t('Grid strength'), num(gs.ratio, 0) + '<small>×</small>', `Sk ${num(gs.sk_kva, 0)} kVA`)}</div>
    <p class="mu small">${t('Ik1 min is the smallest fault current (one phase to earth): a fuse must still blow. Ik3 max is the largest (all three phases): equipment must withstand it.')}</p>
    ${enNote()}<ul class="ck-list">${d.checks.map(item).join('')}</ul>
    <div class="kv"><span>${de(t('Feeder fuse'), 'Abgangssicherung')}</span><span><span class="num">${num(ff.rating_a, 0)} A</span>${assumed(ff.assumed)}</span>
     <span>${de(t('House connection fuse'), 'Hausanschlusssicherung')}</span><span><span class="num">${num(cf.rating_a, 0)} A</span>${assumed(cf.assumed)}</span></div>
    ${chart ? `<div class="sub-h">${t('Fault current along the feeder')}</div>${chart}
    <div class="legend-row"><span><i class="ln xy-a"></i>${t('Ik3 max, largest')}</span><span><i class="ln xy-b"></i>${t('Ik1 min, smallest')}</span>${reach ? `<span><i class="ln xy-lim"></i>${t('trip level of the feeder fuse')}</span>` : ''}</div>` : ''}
    ${assumptions(d.assumptions, '', false)}`;
  }));
}

/* ---------- Fixes tab: compare by cost ---------- */
const COST_FIELDS = () => [['cable_eur_per_m', t('Cable incl. civil works, € per metre')], ['tap_site_visit_eur', t('Tap change site visit, €')],
  ...[400, 630, 800, 1000].map((k) => [`transformer_${k}_kva_eur`, t('Transformer {kva} kVA, €', { kva: k })])];
// Option names, payers, lead times and cost items by their keys (German only; English shows the server text).
const measure = (o, kind) => (o.measures || []).filter((m) => m.kind === kind).pop();
export function optTitle(o, bus = variant().bus) {
  if (getLang() !== 'de') return o.title;
  const p = num(o.delivered_kw, 1), tap = measure(o, 'tap_step'), size = measure(o, 'transformer_size'), cable = o.cost_breakdown?.[0];
  const label = {
    tap_step: tap && (tap.steps < 0 ? t('Move the transformer tap one step to raise the voltage') : t('Move the transformer tap one step to lower the voltage')),
    limit_power: t('Limit the device to {p} kW', { p }),
    dim_14a: t('Allow the operator to dim the charger to {p} kW (§14a EnWG)', { p }),
    parallel_cable: t('Lay a second cable from the substation to {home}', { home: busName(bus) }),
    parallel_cable_section: cable && t('Lay a second cable on the overloaded section only ({m} m)', { m: num(cable.quantity, cable.quantity % 1 ? 1 : 0) }),
    transformer_size: size && t('Replace the transformer with a {kva} kVA unit', { kva: size.sn_kva }),
    tap_and_limit: t('Move the tap one step and limit the device to {p} kW', { p }),
  }[o.key];
  return label || o.title;
}
const WHO = () => ({ 'grid operator': t('grid operator'), customer: t('customer') });
const WHEN = () => ({ immediate: t('immediate'), weeks: t('weeks'), months: t('months') });
const UNIT = () => ({ visit: t('visit'), unit: t('unit') });
const costItem = (o, b) => keyed({ visit: t('Site visit to change the tap'), m: t('Second cable including civil works'),
  unit: measure(o, 'transformer_size') && t('Transformer swap to {kva} kVA', { kva: measure(o, 'transformer_size').sn_kva }) }, b.unit, b.item);
function loadCost(req, id) {
  const st = store(), costs = st.costIn[id];
  load('cost', id, '/api/reinforce', reqBody(req, { applied: req.measures || [], assumption: A.S.batch?.assumption || 'default', ...(costs ? { costs } : {}) }));
}
// For the Decide form (gf-decisions.js): the options of a request, loaded on demand like "Compare options by cost".
export const costData = (id) => store().cost[id];
export function ensureCost(id) { if (store().cost[id] === undefined) loadCost(A.S.batch.variants[id], id); }
export function costSection({ req }) {
  const id = A.S.sel, d = store().cost[id];
  const body = d === undefined ? `<div class="actions-row"><button class="btn" data-act="ck-cost">${t('Compare options by cost')}</button></div><p class="foot">${t('Every option is calculated again with its cost. This takes several seconds.')}</p>`
    : d === 'loading' ? loading(t('Calculating every option and its cost. This takes several seconds.'))
    : d.error ? failed(d.error, 'cost') : costTable(id, d);
  return `<section class="ck-cost"><div class="sub-h">${t('Compare by cost')}</div><p class="foot ck-fixed">${t('Costs are planning assumptions, not official prices.')}</p>${body}</section>`;
}
function costTable(id, d) {
  const st = store(), best = d.options.find((o) => o.key === d.cheapest_full_power);
  const lead = d.request_fits_already ? (d.options.length ? t('The request already fits, so no measure is needed. The options are shown for comparison.') : t('The request already fits, so no measure is needed.'))
    : best ? t('Cheapest option that gives the full power: {title}, {cost}.', { title: `<b>${esc(optTitle(best))}</b>`, cost: `<span class="num">${eur(best.cost_eur)}</span>` })
    : t('No option gives the full requested power.');
  const rows = d.options.map((o) => {
    const open = !!st.open[`${id}|${o.key}`], top = o.key === d.cheapest_full_power;
    const parts = o.cost_breakdown.length ? `<ul class="plainlist">${o.cost_breakdown.map((b) => `<li>${esc(costItem(o, b))}: <span class="num">${num(b.quantity, b.quantity % 1 ? 1 : 0)} ${esc(keyed(UNIT(), b.unit, b.unit))} × ${eur(b.unit_cost_eur)} = ${eur(b.eur)}</span></li>`).join('')}</ul>` : `<p class="mu">${t('No construction cost.')}</p>`;
    return `<tr class="${top ? 'best' : ''}" data-ck-row="${esc(o.key)}"><td><button class="ck-opt" data-act="ck-row" data-v="${esc(o.key)}" aria-expanded="${open}"><span class="ck-caret" aria-hidden="true">${open ? '▾' : '▸'}</span>
      <span class="ck-ot"><span>${esc(optTitle(o))}</span>${top ? `<span class="tag soft ok">${t('cheapest, full power')}</span>` : ''}<span class="mu small">${esc(keyed(WHO(), o.who_pays, o.who_pays))} · ${esc(keyed(WHEN(), o.lead_time, o.lead_time))}</span></span></button></td>
      <td>${status(o.holds ? 'ok' : 'bad', o.holds ? t('fits') : t('does not fit'))}</td><td class="num">${num(o.delivered_kw, 1)} kW</td><td class="num ck-eur">${eur(o.cost_eur)}</td></tr>
      ${open ? `<tr class="ck-detail"><td colspan="4"><p>${esc(o.what)}</p>${parts}</td></tr>` : ''}`;
  }).join('');
  const val = (k) => st.draft[id]?.[k] ?? st.costIn[id]?.[k] ?? d.costs?.[k] ?? '';
  const editor = `<details class="ck-edit"${st.editOpen[id] ? ' open' : ''}><summary>${t('Edit cost assumptions')}</summary>
    <div class="ck-form">${COST_FIELDS().map(([k, l]) => `<label><span>${l}</span><input type="number" min="0" step="any" inputmode="decimal" data-ck-cost="${k}" value="${esc(val(k))}"></label>`).join('')}</div>
    <div class="actions-row"><button class="btn pri" data-act="ck-recalc">${t('Recalculate')}</button></div></details>`;
  return `<p class="lead">${lead}</p>${enNote()}
  ${d.options.length ? `<div class="scroll"><table class="tbl ck-tbl"><thead><tr><th>${t('Option · who pays · lead time')}</th><th>${t('Fits')}</th><th>${t('Power')}</th><th>${t('Cost')}</th></tr></thead><tbody>${rows}</tbody></table></div>
  <p class="foot">${t('Select an option to see what it is and how the cost is made up.')}</p>` : ''}
  ${d.skipped.length ? `<ul class="plainlist small">${d.skipped.map((s) => `<li>${t('Not offered: {reason}', { reason: esc(s.reason) })}</li>`).join('')}</ul>` : ''}
  ${editor}
  ${assumptions(d.assumptions, d.note ? `<div>${esc(d.note)}</div>` : '', false)}`;
}

/* ---------- Day tab: Day | Year ---------- */
const MONTHS = () => (getLang() === 'de' ? ['Jan', 'Feb', 'Mär', 'Apr', 'Mai', 'Jun', 'Jul', 'Aug', 'Sep', 'Okt', 'Nov', 'Dez'] : ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']);
export function dayTab(cur, dayView) {
  if (!A.S.topo.has_day_profiles) return dayView(cur);
  const b = (v, l) => `<button data-act="ck-view" data-v="${v}" aria-pressed="${view === v}">${l}</button>`;
  return `<div class="seg wide ck-seg" role="group" aria-label="${t('Time span')}">${b('day', t('Day'))}${b('year', t('Year'))}</div>` + (view === 'day' ? dayView(cur, batterySection(cur)) : yearView(cur));
}
function yearView({ req }) {
  const id = A.S.sel, st = store(), scale = A.S.dayOpt.scale, key = `${id}|${scale}`, D = st.year[key];
  const ob = (v, l) => `<button data-act="dayopt" data-v="scale:${v}" aria-pressed="${scale === v}">${l}</button>`;
  const controls = `<div class="dayopts"><div><span class="sub-h">${t('Household demand')}</span><div class="seg wide" role="group" aria-label="${t('Household demand')}">${ob(1, t('As today'))}${ob(1.5, `× ${num(1.5, 1)}`)}${ob(2, '× 2')}</div></div></div>`;
  if (D === undefined) load('year', key, '/api/year', reqBody(req, { measures: req.measures || [], control: true, demand_scale: scale }));
  return `<div class="ck-year">${controls}${settled(D, 'year', t('Simulating the whole year, every quarter-hour of every day. This takes a few seconds.'), (D) => yearBody(D))}</div>`;
}
const WHY = (ev, passes) => ({ outside_without_request: t('Outside the limits without the request too. Controlling this device cannot remove them.'),
  outside_at_minimum: ev ? t('Still outside with the charger dimmed to 4.2 kW.') : t('Still outside with the solar output curtailed.'),
  outside_only_in_check: t('Outside only in the pandapower check, so control did not act there.'),
  pass_limit: passes && t('Control stopped after {n} passes before it reached these.', { n: passes }) });
function yearBody(D) {
  const by = Object.fromEntries(D.scenarios.map((s) => [s.key, s])), ev = D.request.kind === 'ev';
  const rq = by.request.summary, ct = (by.controlled || by.request).summary, today = by.today?.summary;
  const ctrl = ev ? t('§14a dimming') : t('curtailment');
  const htone = (s) => (s.fits ? 'ok' : 'bad'), days = (n) => (n === 1 ? t('1 day') : t('{d} days', { d: num(n, 0) }));
  const ytile = (label, v, d, unit, tone, sub) => `<div class="tile"><span class="tl">${label}</span><span class="tv ${tone}"><span class="g" aria-hidden="true">${G[tone]}</span><span class="num">${num(v, d)}</span><small>${unit}</small></span><span class="td">${sub}</span></div>`;
  const lead = rq.fits ? `${status('ok', '')}${t('Over the whole year the request stays inside every limit.')}`
    : ct.fits ? `${status('check', '')}${t('Uncontrolled, the request is outside a limit for {h} hours on {d} days. With {c} none remain, and {e} kWh a year is not delivered.', { h: N(rq.hours_outside, 1), d: N(rq.days_affected, 0), c: ctrl, e: N(ct.energy_missing_kwh, 0) })}`
    : `${status('bad', '')}${t('Even with {c}, {h} hours a year stay outside a limit.', { c: ctrl, h: N(ct.hours_outside, 1) })}`;
  const daily = by.request.daily[ev ? 'v_min' : 'v_max'], lim = ev ? D.limits.min_voltage_pu : D.limits.max_voltage_pu;
  const y0 = Date.UTC(+D.year.start.slice(0, 4), 0, 1), doy = (m) => (Date.UTC(+D.year.start.slice(0, 4), m, 1) - y0) / 864e5, months = MONTHS();
  const strip = xyChart([{ cls: 'xy-a', pts: daily.map((v, i) => [i, v]) }], { label: ev ? t('Lowest voltage in the network, each day of the year') : t('Highest voltage in the network, each day of the year'),
    digits: 3, h: 150, xTicks: [0, 3, 6, 9].map((m) => [doy(m), months[m]]), xUnit: t('day of the year · p.u.'), limits: [{ v: lim, text: t('limit {v}', { v: num(lim, 2) }) }] });
  const trafoLim = D.limits.max_transformer_loading_percent, dur = by.request.duration.trafo, hrs = D.duration_hours;
  const durSeries = [{ cls: 'xy-a', pts: dur.map((v, i) => [hrs[i], v]) }];
  if (by.today) durSeries.push({ cls: 'xy-base', pts: by.today.duration.trafo.map((v, i) => [hrs[i], v]) });
  const duration = xyChart(durSeries, { label: t('Transformer loading, sorted from the highest quarter-hour of the year'), yMin: 0, yMax: Math.max(trafoLim, ...dur) * 1.08, digits: 0,
    xTicks: [0, 2000, 4000, 6000, 8000].map((h) => [h, num(h, 0)]), xUnit: t('hours per year at or above · %'), limits: [{ v: trafoLim, text: t('limit {v} %', { v: num(trafoLim, 0) }) }] });
  const why = ct.still_outside_because || [];
  const c = D.confirmed || {};
  const diff = c.largest_voltage_difference_pu == null ? '–' : c.largest_voltage_difference_pu < 1e-4 ? t('below {v}', { v: num(0.0001, 4) }) : num(c.largest_voltage_difference_pu, 4);
  return `<p class="lead">${lead}${today && !today.fits ? ' ' + t('The grid is already outside a limit for {h} hours a year before the request.', { h: N(today.hours_outside, 1) }) : ''}</p>
  <div class="sub-h">${t('Per year · {from} to {to}', { from: esc(date(D.year.start)), to: esc(date(D.year.end)) })}</div>
  <div class="tiles">${ytile(t('Hours outside, with the request'), rq.hours_outside, 1, 'h', htone(rq), days(rq.days_affected))}
   ${ytile(t('Hours outside, with control'), ct.hours_outside, 1, 'h', htone(ct), days(ct.days_affected))}
   ${ytile(t('Energy not delivered'), ct.energy_missing_kwh, 0, 'kWh', ct.energy_missing_kwh > 0 ? 'check' : 'ok', t('{p} % of {w} kWh', { p: num(ct.energy_missing_percent, 1), w: num(ct.energy_wanted_kwh, 0) }))}</div>
  <div class="sub-h">${t('Quarter-hours outside a limit, per month')}</div>
  ${monthBars(rq.monthly_quarter_hours, ct.monthly_quarter_hours, { label: t('Quarter-hours outside a limit per month, uncontrolled and with control'), months, empty: t('No quarter-hour outside a limit in any month') })}
  <div class="legend-row"><span><i class="sw ck-bar-a"></i>${t('request, uncontrolled')}</span><span><i class="sw ck-bar-b"></i>${t('with {c}', { c: ctrl })}</span></div>
  <div class="sub-h">${ev ? t('Lowest voltage, each day') : t('Highest voltage, each day')}</div>${strip}
  <div class="sub-h">${t('Transformer loading over the year')} · ${t('duration curve')}</div>${duration}
  <div class="legend-row"><span><i class="ln xy-a"></i>${t('with the request')}</span>${by.today ? `<span><i class="ln xy-base"></i>${t('today')}</span>` : ''}</div>
  ${why.length ? `<div class="sub-h">${t('Still outside with control, because')}</div><ul class="plainlist">${why.map((w) => `<li>${esc(keyed(WHY(ev, by.controlled?.passes?.length), w.reason, w.text))}</li>`).join('')}</ul>` : ''}
  <p class="foot">${t('Screened all {n} quarter-hours; {m} re-solved with pandapower; largest difference {d} p.u.', { n: num(D.year.quarter_hours, 0), m: num(c.power_flows ?? 0, 0), d: diff })}</p>
  ${enNote()}${D.verdict_label ? `<p class="foot">${esc(D.verdict_label)}</p>` : ''}
  ${assumptions(D.assumptions, c.note ? `<div>${esc(c.note)}</div>` : '', false)}`;
}

/* ---------- Day view: smallest battery ---------- */
const battKey = () => `${A.S.sel}|${A.S.dayOpt.scale}`;
const loadBatt = (req) => load('batt', battKey(), '/api/battery/optimise', reqBody(req, { measures: req.measures || [], day: 'auto', demand_scale: A.S.dayOpt.scale }));
function batterySection({ req }) {
  const d = store().batt[battKey()];
  const body = d === undefined ? `<div class="actions-row"><button class="btn" data-act="ck-batt">${t('Find the smallest battery')}</button></div>
    <p class="foot">${t('Plans charging and discharging for every quarter-hour of the day, then checks the plan again with the power flow. This takes 15 to 20 seconds.')}</p>`
    : settled(d, 'batt', t('Finding the smallest battery and checking its plan with the power flow. This takes 15 to 20 seconds.'), battBody);
  return card('ck-batt', de(t('Smallest battery'), 'Batteriespeicher'), t('this day'), body);
}
function battBody(d) {
  const kwh = (v) => `${num(v, 1)} kWh`, qh = (n) => status(n ? 'bad' : 'ok', `<span class="num">${num(n, 0)}</span>`);
  const alone = d.request_alone?.quarter_hours_outside ?? 0;
  if (d.needed === false) return `<div class="ck-st">${status('ok', t('No battery is needed on this day: the request stays inside every limit.'))}</div>
    ${enNote()}${d.verdict_label ? `<p class="foot">${esc(d.verdict_label)}</p>` : ''}${assumptions(d.assumptions || [], '', false)}`;
  const without = `<p>${t('Without a battery the request is outside a limit in {n} quarter-hours ({when}).', { n: N(alone, 0), when: esc((d.request_alone?.when || []).join(', ')) })}</p>`;
  if (d.feasible === false) return `<div class="ck-st">${status('bad', t('No battery up to this size solves this day'))}</div>${without}${enNote()}<p>${esc(d.reason || '')}</p>
    ${d.cannot_cover?.length ? `<p class="mu small">${t('Times a battery cannot cover: {when}', { when: esc(d.cannot_cover.join(', ')) })}</p>` : ''}
    ${d.verdict_label ? `<p class="foot">${esc(d.verdict_label)}</p>` : ''}${assumptions(d.assumptions || [], '', false)}`;
  const b = d.battery, sc = d.schedule, v = d.verified || {}, f = d.fixed_rule, e = d.energy, ev = d.request.kind === 'ev';
  const fixedNeed = !f ? t('not calculated') : f.smallest_working_kwh === 'none' || f.smallest_working_kwh == null
    ? t('none up to {v} kWh', { v: num(Math.max(...(f.sizes_tried_kwh || [0])), 0) })
    : t('{kwh} at {kw} kW', { kwh: kwh(f.smallest_working_kwh), kw: num(f.kw_for_sizes, 0) });
  const fixedOut = f?.same_size ? `${qh(f.same_size.quarter_hours_outside)} <span class="mu small">${t('at {kwh} / {kw} kW', { kwh: kwh(f.same_size.kwh), kw: num(f.same_size.kw, 1) })}</span>` : '–';
  const chart = sc ? batteryChart([
    { cls: 'bt-dev', values: sc.device_kw, label: ev ? t('charger') : t('solar') },
    { cls: 'bt-cap', values: sc.cap_kw, label: t('allowed') },
    { cls: 'bt-grid', values: sc.grid_kw, label: t('grid') }],
  { cls: 'bt-soc', values: sc.soc_kwh, label: t('stored') },
  { label: t('Battery plan over the day: device power, allowed grid power, grid exchange and stored energy'), unit: ev ? t('kW drawn') : t('kW fed in'), storeUnit: t('kWh stored') }) : '';
  return `<div class="ck-st" data-ck-batt>${t('Smallest battery: {kwh} / {kw}', { kwh: `<span class="num">${kwh(b.kwh)}</span>`, kw: `<span class="num">${num(b.kw, 1)} kW</span>` })}</div>
  ${without}
  <div class="scroll"><table class="tbl ck-tbl ck-btbl"><thead><tr><th>${t('Plan')}</th><th>${t('Battery needed')}</th><th>${t('Quarter-hours outside')}</th></tr></thead><tbody>
   <tr><td>${t('Optimised schedule')}</td><td class="num">${kwh(b.kwh)} / ${num(b.kw, 1)} kW</td><td>${qh(v.quarter_hours_outside ?? 0)}</td></tr>
   <tr><td>${t('Fixed rule')} <span class="mu small">${ev ? t('fill at night, supply the charger') : t('store output above 60 % of the rating')}</span></td><td class="num">${fixedNeed}</td><td>${fixedOut}</td></tr></tbody></table></div>
  ${chart ? `<div class="sub-h">${t('The day with this battery')} · ${esc(date(d.day?.date))}</div>${chart}
  <div class="legend-row"><span><i class="ln bt-dev"></i>${ev ? t('charger power') : t('solar output')}</span><span><i class="ln bt-cap"></i>${de(t('allowed grid power'), 'zulässige Netzleistung')}</span><span><i class="ln bt-grid"></i>${t('grid exchange')}</span><span><i class="ln bt-soc"></i>${t('stored energy')}</span></div>` : ''}
  <p class="foot">${t('Checked again with the power flow: {n} quarter-hours outside limits', { n: num(v.quarter_hours_outside ?? 0, 0) })} · ${(v.rounds ?? 1) === 1 ? t('1 round, {p} power flows', { p: num(v.power_flows ?? 0, 0) }) : t('{r} rounds, {p} power flows', { r: num(v.rounds, 0), p: num(v.power_flows ?? 0, 0) })}</p>
  ${e ? `<div class="kv"><span>${t('Energy wanted')}</span><span class="num">${kwh(e.wanted_kwh)}</span><span>${t('Energy delivered')}</span><span class="num">${kwh(e.delivered_kwh)}</span><span>${t('Lost in the battery')}</span><span class="num">${num(e.losses_kwh, 2)} kWh</span></div>` : ''}
  ${enNote()}${d.verdict_label ? `<p class="foot">${esc(d.verdict_label)}</p>` : ''}
  ${assumptions(d.assumptions || [], '', false)}`;
}

/* ---------- interaction: called from the app's delegated click handler ---------- */
export function onAct(act, v, el) {
  if (!A?.S.batch || !A.S.sel) return false;
  const st = store(), id = A.S.sel, req = variant();
  switch (act) {
    case 'ck-retry': {
      const key = v === 'ph' ? `${id}|${phasesOf(id)}` : v === 'year' || v === 'batt' ? `${id}|${A.S.dayOpt.scale}` : id;
      delete st[v][key];
      if (v === 'cost') loadCost(req, id);
      if (v === 'batt') loadBatt(req);
      break;
    }
    case 'ck-phases': st.phases[id] = +v; break;
    case 'ck-cost': loadCost(req, id); break;
    case 'ck-batt': loadBatt(req); break;
    case 'ck-recalc': {
      const costs = {};
      el.closest('details').querySelectorAll('[data-ck-cost]').forEach((i) => { if (i.value.trim() !== '' && Number.isFinite(+i.value)) costs[i.dataset.ckCost] = +i.value; });
      st.costIn[id] = costs; delete st.draft[id]; st.editOpen[id] = true;
      loadCost(req, id);
      break;
    }
    case 'ck-row': st.open[`${id}|${v}`] = !st.open[`${id}|${v}`]; break;
    case 'ck-view': view = v; break;
    default: return false;
  }
  A.render(false);
  return true;
}
// Typed cost values and the editor's open state survive re-renders while results arrive.
document.addEventListener('input', (e) => {
  if (!e.target.matches?.('[data-ck-cost]') || !A?.S.batch) return;
  const st = store(); (st.draft[A.S.sel] ||= {})[e.target.dataset.ckCost] = e.target.value;
});
document.addEventListener('toggle', (e) => { if (e.target.matches?.('details.ck-edit') && A?.S.batch) store().editOpen[A.S.sel] = e.target.open; }, true);
