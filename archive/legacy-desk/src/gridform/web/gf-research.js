// Research: growth scenarios for the current network (/api/growth/scenarios). More homes get a charger, level by
// level, with random draws of which homes; three strategies are compared: no action, §14a dimming, reinforcement.
// Results are kept per network and settings for this browser session.
import { esc, xyChart } from './gf-viz.js';
import { t, num, getLang } from './gf-i18n.js';

let C = null;              // context from gf-app.js: S, patientJson, renderAll, toast, busy
const KW = [11, 22];
const SEEDS = [3, 5, 10];
const PREFIX = 'gridform-research:';
const opts = { kw: 11, seeds: 5 };
let work = null;           // key of the run in progress
const errors = {};         // key -> message of the last failed run
const mem = new Map();

export function init(ctx) { C = ctx; }
export const isMode = (mode) => mode === 'research';

/* ---------- cache ---------- */
const keyOf = () => `${C.S.net}|${opts.kw}|${opts.seeds}`;
function cached(key) {
  if (!mem.has(key)) { try { const R = JSON.parse(sessionStorage.getItem(PREFIX + key)); if (R) mem.set(key, R); } catch { /* storage blocked */ } }
  return mem.get(key) || null;
}
function keep(key, R) {
  mem.set(key, R);
  try { sessionStorage.setItem(PREFIX + key, JSON.stringify(R)); } catch { /* storage blocked or full: memory only */ }
}

/* ---------- labels (also used by the Plan step) ---------- */
export function limitName(kind) {
  if (kind === 'voltage_low') return t('low voltage');
  if (kind === 'voltage_high') return t('high voltage');
  if (kind === 'line_loading') return t('cable loading');
  if (kind === 'transformer_loading') return t('transformer loading');
  if (kind === 'calculation_failed') return t('the calculation did not finish');
  return kind ? esc(String(kind)) : '—';
}
const pctOf = (v) => `${num(v, 0)} %`;
const eur = (v) => `${num(v, 0)} €`;
const enNote = () => (getLang() === 'de' ? `<p class="mu small">${t('Explanations from the calculation engine are shown in English.')}</p>` : '');

/* ---------- run ---------- */
const post = (body) => ({ method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) });
async function run() {
  if (work) return;
  const key = keyOf(), body = { network_id: C.S.net, seeds: opts.seeds, charger_kw: opts.kw };
  work = key; delete errors[key];
  C.busy(true, t('Running the growth scenarios. This takes a few seconds.')); draw();
  try { keep(key, await C.patientJson('/api/growth/scenarios', C.S.gen, post(body))); }
  catch (e) { errors[key] = e.message; C.toast(e.message, 'bad'); }
  finally { work = null; C.busy(false); draw(); }
}
// Re-render without motion and keep keyboard focus on the same control (a radio by name and value, a button by action).
function draw() {
  const a = document.activeElement, act = a?.dataset?.act, sel = act ? `[data-act="${act}"]` : a?.name ? `input[name="${a.name}"][value="${a.value}"]` : null;
  C.renderAll(false);
  if (sel && !a.isConnected) document.querySelector(sel)?.focus();
}

/* ---------- rendering ---------- */
const radios = (name, legend, values, on, text) => `<fieldset class="rs-f"><legend class="sub-h">${legend}</legend>
  <div class="seg wide radio">${values.map((v) => `<label><input type="radio" class="sr" name="${name}" value="${v}" ${v === on ? 'checked' : ''} ${work ? 'disabled' : ''}>${text(v)}</label>`).join('')}</div></fieldset>`;
export function left() {
  const key = keyOf(), R = cached(key);
  const button = work
    ? `<button class="btn pri rs-run" disabled aria-busy="true"><span class="spin" aria-hidden="true"></span>${t('Running…')}</button><p class="mu small" role="status">${t('Running the growth scenarios. This takes a few seconds.')}</p>`
    : `<button class="btn pri rs-run" data-act="rs-run">${R ? t('Run again') : t('Run')}</button>`;
  return `<div class="ph"><h2>${t('Research')}</h2></div>
  <p class="lead">${t('What happens to this grid as more homes get an {kw} kW charger?', { kw: opts.kw })}</p>
  <p class="foot">${t('Each level adds chargers at randomly chosen homes and checks the grid without action, with dimming and with reinforcement.')}</p>
  ${radios('rs-kw', t('Charger power'), KW, opts.kw, (v) => `${v} kW`)}
  ${radios('rs-seeds', t('Random draws per level'), SEEDS, opts.seeds, (v) => String(v))}
  ${button}`;
}
export function right() {
  const key = keyOf(), R = cached(key), err = errors[key];
  if (work === key) return `<div class="empty-state pl"><p class="mu" role="status"><span class="spin" aria-hidden="true"></span>${t('Running the growth scenarios. This takes a few seconds.')}</p></div>`;
  if (err && !R) return `<div class="empty-state pl"><p class="bad" role="alert">${esc(err)}</p><div><button class="btn" data-act="rs-run">${t('Try again')}</button></div></div>`;
  if (!R) return `<div class="empty-state pl"><p class="lead">${t('No results yet.')}</p><p class="mu">${t('Choose the charger power and the number of random draws, then press Run.')}</p></div>`;
  return results(R);
}
function spread(s, fmt) {
  if (!s) return '—';
  return s.min === s.max ? fmt(s.median) : `${fmt(s.median)}<br><span class="mu small">${t('{a} to {b}', { a: fmt(s.min), b: fmt(s.max) })}</span>`;
}
function results(R) {
  const lv = R.levels, same = lv.every((l) => JSON.stringify(l.strategies.none) === JSON.stringify(l.strategies.dimming));
  const pts = (s) => lv.map((l) => [l.share_percent, l.strategies[s].holds_share * 100]);
  const series = [{ cls: 'xy-a', pts: pts('none'), label: t('No action') }, { cls: 'xy-b', pts: pts('reinforce'), label: t('Reinforcement') }];
  if (!same) series.push({ cls: 'xy-base', pts: pts('dimming'), label: t('Dimming') });
  const chart = xyChart(series, { label: t('Share of random draws within limits, by adoption level'), yMin: 0, yMax: 100, digits: 0,
    xTicks: lv.map((l) => [l.share_percent, pctOf(l.share_percent)]), xUnit: t('homes with a charger') });
  const row = (l) => {
    const n = l.strategies.none, r = l.strategies.reinforce;
    const first = n.holds_share === 1 ? t('None (closest: {x})', { x: limitName(n.first_limit) }) : limitName(n.first_limit);
    const cost = r.cost_eur ? spread(r.cost_eur, eur) : '—';
    return `<tr><td class="num">${pctOf(l.share_percent)}</td><td class="num">${l.chargers}</td>
     <td class="num">${spread(n.worst_voltage_pu, (v) => `${num(v, 3)} p.u.`)}</td><td class="num">${spread(n.max_line_loading_percent, pctOf)}</td>
     <td class="num">${spread(n.transformer_loading_percent, pctOf)}</td><td>${first}</td>
     <td class="num">${cost}${r.all_solved ? '' : `<br><span class="check small">${t('not every draw solved')}</span>`}</td></tr>`;
  };
  return `<div class="pl rs">
  <section aria-labelledby="rs-f-h"><h3 class="sub-h" id="rs-f-h">${t('Findings')}</h3>
   <ul class="rs-find">${R.conclusions.map((c) => `<li>${esc(c)}</li>`).join('')}</ul>
   <p class="mu small">${t('{homes} homes · {kw} kW chargers · {n} random draws per level', { homes: R.homes, kw: num(R.charger_kw, 0), n: R.seeds })}</p>${enNote()}</section>
  <section aria-labelledby="rs-c-h"><h3 class="sub-h" id="rs-c-h">${t('Share of draws within limits (%)')}</h3>
   <div class="rs-chart">${chart}</div>
   <div class="legend-row"><span><i class="ln xy-a"></i>${t('No action (solid)')}</span><span><i class="ln xy-b"></i>${t('Reinforcement (dashed)')}</span>${same ? '' : `<span><i class="ln xy-base"></i>${t('Dimming (dotted)')}</span>`}</div>
   ${same ? `<p class="small">${t('In this screening dimming gives the same result as no action; use the year simulation to judge dimming.')}</p>` : ''}</section>
  <section aria-labelledby="rs-t-h"><h3 class="sub-h" id="rs-t-h">${t('Per adoption level')}</h3>
   <p class="mu small">${t('Values without action: the median over the draws, with the lowest to highest value below it.')}</p>
   <div class="scroll pl-scroll"><table class="tbl rs-tbl"><thead><tr><th>${t('Adoption')}</th><th>${t('Chargers')}</th><th>${t('Lowest voltage')}</th><th>${t('Highest cable loading')}</th><th>${t('Transformer loading')}</th><th>${t('First limit to break')}</th><th>${t('Reinforcement cost')}</th></tr></thead>
   <tbody>${lv.map(row).join('')}</tbody></table></div></section>
  <section><details class="skipped ck-ass"><summary>${t('Assumptions')}</summary><ul class="pl-asm">${R.assumptions.map((a) => `<li>${esc(a)}</li>`).join('')}</ul></details>
   <p class="foot">${esc(R.note)}</p></section></div>`;
}

/* ---------- interaction ---------- */
export function onAct(act) {
  if (!act.startsWith('rs-')) return false;
  if (act === 'rs-run') run();
  return true;
}
document.addEventListener('change', (e) => {
  if (e.target.name === 'rs-kw') opts.kw = +e.target.value;
  else if (e.target.name === 'rs-seeds') opts.seeds = +e.target.value;
  else return;
  draw();
});
