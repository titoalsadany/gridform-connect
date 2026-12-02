// Reference circuit: a two-bus 400 V circuit calculated by hand formulas and by the solver (/api/reference-circuit),
// shown side by side so a reviewer can check the numbers with a calculator.
import { esc } from './gf-viz.js';
import { t, num } from './gf-i18n.js';

let C = null;              // context from gf-app.js: renderAll, toast
const FIELDS = [           // key, label, min, max, unit
  ['p_kw', () => t('Load power'), 0.1, 250, 'kW'],
  ['length_m', () => t('Cable length'), 1, 2000, 'm'],
  ['r_ohm_per_km', () => t('Resistance R'), 0.01, 5, 'Ω/km'],
  ['x_ohm_per_km', () => t('Reactance X'), 0, 2, 'Ω/km'],
  ['cos_phi', () => t('Power factor cos φ'), 0.8, 1, ''],
];
const form = { p_kw: '11', length_m: '100', r_ohm_per_km: '0.206', x_ohm_per_km: '0.08', cos_phi: '1' };
let R = null, err = '', work = false, seq = 0;

export function init(ctx) { C = ctx; }
export const isMode = (mode) => mode === 'reference';
export function enter() { if (!R && !work) run(); }

const bad = (k) => { const f = FIELDS.find((x) => x[0] === k), v = form[k].trim(); return v === '' || !Number.isFinite(+v) || +v < f[2] || +v > f[3]; };
async function run() {
  const wrong = FIELDS.filter((f) => bad(f[0]));
  if (wrong.length) { err = t('Enter values within the ranges shown: {list}.', { list: wrong.map((f) => f[1]()).join(', ') }); R = null; draw(); return; }
  const mine = ++seq; work = true; err = ''; draw();
  try {
    const res = await fetch('/api/reference-circuit', { method: 'POST', headers: { 'content-type': 'application/json' },
      body: JSON.stringify(Object.fromEntries(FIELDS.map((f) => [f[0], +form[f[0]]]))) });
    if (!res.ok) {
      const body = await res.json().catch(() => null), msg = res.status === 422 && body?.error?.message;
      throw new Error(msg || t('The calculation could not be done. Check the values.'));
    }
    const data = await res.json();
    if (mine === seq) R = data;
  } catch (e) { if (mine === seq) { err = e.message; R = null; } }
  finally { if (mine === seq) { work = false; draw(); } }
}
function draw() {
  const a = document.activeElement, id = a?.id?.startsWith('rf-') ? a.id : null;
  C.renderAll(false);
  if (id) document.getElementById(id)?.focus();
}

/* ---------- rendering ---------- */
export function left() {
  const field = ([k, label, min, max, unit]) => `<div class="fld"><label for="rf-${k}">${label()}${unit ? ` (${unit})` : ''}</label>
    <input id="rf-${k}" type="number" inputmode="decimal" step="any" min="${min}" max="${max}" value="${esc(form[k])}" ${bad(k) ? 'aria-invalid="true"' : ''} aria-describedby="rf-${k}-h">
    <span class="foot" id="rf-${k}-h">${t('{a} to {b}', { a: num(min, min % 1 ? 2 : 0), b: num(max, max % 1 ? 2 : 0) })}</span></div>`;
  return `<div class="ph"><h2>${t('Reference circuit')}</h2></div>
  <p class="lead">${t('Check the solver against a hand calculation on one cable and one load.')}</p>
  <p class="foot">${t('Three-phase, 400 V. Change a value and the table updates.')}</p>
  ${FIELDS.map(field).join('')}
  ${err ? `<p class="bad" role="alert">${esc(err)}</p>` : ''}`;
}
function diagram(R) {
  const i = R.inputs;
  const cable = `${num(i.length_m, 0)} m`, rx = `R ${num(i.r_ohm, 3)} Ω · X ${num(i.x_ohm, 3)} Ω`;
  return `<svg class="rf-svg" viewBox="0 0 360 120" role="img" aria-label="${esc(t('One-line diagram: source, cable, load'))}">
   <g fill="none" stroke="currentColor" stroke-width="1.6">
    <circle cx="40" cy="60" r="20"/><path d="M30 60q5-8 10 0t10 0"/>
    <path d="M60 60h50M250 60h40"/><rect x="110" y="48" width="140" height="24"/>
    <path d="M290 60l-10-10v20z" fill="currentColor"/><path d="M290 48v24"/></g>
   <g fill="currentColor" font-size="11" text-anchor="middle">
    <text x="40" y="96">${esc(t('Source'))}</text><text x="40" y="110" class="mu">${num(i.u_kv * 1000, 0)} V</text>
    <text x="180" y="40">${esc(t('Cable'))} ${esc(cable)}</text><text x="165" y="92">${esc(rx)}</text>
    <text x="305" y="40" text-anchor="end">${esc(t('Load'))}</text><text x="352" y="92" text-anchor="end">${num(i.p_kw, 1)} kW</text><text x="352" y="106" text-anchor="end">cos φ ${num(i.cos_phi, 2)}</text></g></svg>`;
}
export function right() {
  if (!R) return `<div class="empty-state pl"><p class="${err ? 'bad' : 'mu'}" role="${err ? 'alert' : 'status'}">${work ? `<span class="spin" aria-hidden="true"></span>${t('Calculating…')}` : esc(err || t('No results yet.'))}</p></div>`;
  const h = R.hand, s = R.solver, d = R.difference;
  const row = (label, a, b, c) => `<tr><th scope="row">${label}</th><td class="num">${a}</td><td class="num">${b}</td><td class="num">${c}</td></tr>`;
  const sign = (v, digits, unit) => `${v > 0 ? '+' : v < 0 ? '−' : ''}${num(Math.abs(v), digits)}${unit}`;
  return `<div class="pl rf">
  <section><h3 class="sub-h">${t('One-line diagram')}</h3><div class="rs-chart">${diagram(R)}</div></section>
  <section aria-labelledby="rf-t-h"><h3 class="sub-h" id="rf-t-h">${t('Hand calculation and solver')}</h3>
   <div class="scroll pl-scroll"><table class="tbl rf-tbl"><thead><tr><th></th><th>${t('Hand calculation')}</th><th>${t('Solver')}</th><th>${t('Difference')}</th></tr></thead><tbody>
    ${row(t('Current'), `${num(h.current_a, 3)} A`, `${num(s.current_a, 3)} A`, `${sign(d.current_a, 3, ' A')} (${sign(d.current_percent, 2, ' %')})`)}
    ${row(t('Voltage drop'), `${num(h.drop_v, 3)} V`, `${num(s.drop_v, 3)} V`, `${sign(d.drop_v, 3, ' V')} (${sign(d.drop_percent_of_hand, 2, ' %')})`)}
    ${row(t('Voltage drop, % of U'), `${num(h.drop_percent, 3)} %`, `${num(s.drop_percent, 3)} %`, sign(s.drop_percent - h.drop_percent, 3, ' %'))}
    ${row(t('Receiving voltage'), '—', `${num(s.receiving_voltage_v, 1)} V (${num(s.receiving_voltage_pu, 4)} p.u.)`, '—')}
    ${row(t('Cable losses'), '—', `${num(s.losses_w, 1)} W`, '—')}
   </tbody></table></div></section>
  <section><h3 class="sub-h">${t('Formulas used')}</h3>
   <ul class="rs-find"><li><code>${esc(h.formulas.current)}</code></li><li><code>${esc(h.formulas.drop)}</code></li><li><code>${esc(h.formulas.drop_percent)}</code></li></ul>
   <p class="mu small">${t('R and X are the per-km values times the length. U is the line-to-line voltage.')}</p></section>
  <section><h3 class="sub-h">${t('Why the numbers differ')}</h3>
   <p>${t('The hand formula takes the current from the sending voltage and ignores that the current rises as the receiving voltage drops, so the solver finds a slightly larger voltage drop.')} ${t('The gap grows with load and cable length.')}</p></section>
  <section><details class="skipped ck-ass"><summary>${t('Assumptions')}</summary><ul class="pl-asm">
   <li>${t('Balanced three-phase circuit, solved as a single-phase equivalent.')}</li>
   <li>${t('No shunt (capacitance) in the cable.')}</li>
   <li>${t('The load is constant power: it draws more current as the voltage falls.')}</li>
   <li>${t('The default resistance of 0.206 Ω/km is an example value for a cable of about 150 mm² aluminium, not a claim about a specific product.')}</li></ul></details></section></div>`;
}

/* ---------- interaction ---------- */
document.addEventListener('change', (e) => {
  const k = e.target.id?.startsWith('rf-') ? e.target.id.slice(3) : null;
  if (!k || !(k in form)) return;
  form[k] = e.target.value; R = null; run();
});
