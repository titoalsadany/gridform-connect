import { drawNetworkMap } from './gf-network-map.js';
// GRIDFORM Connect workspace: state, rendering and interaction.
import { esc, dec, fix, pu, puDigits, puAt, pct, signed, kw, busName, TONE, profileChart, marginBar, capacityStrip, dayChart, outside } from './gf-viz.js';
import * as Learn from './gf-learn.js';
import { createScene } from './gf-scene.js';
import * as Checks from './gf-checks.js';
import * as Form from './gf-form.js';
import * as Account from './gf-account.js';
import * as Plan from './gf-plan.js';
import * as Decisions from './gf-decisions.js';
import * as Research from './gf-research.js';
import * as Reference from './gf-reference.js';
import * as Project from './gf-project.js';
import * as Lang from './gf-lang.js';
import { t, getLang } from './gf-i18n.js';

const N_ = (s) => s;   // marks an English dictionary key in a label table; translated with t() where shown

const NETWORKS = {
  simbench_rural3_v1: { label: N_('Village · today'), sub: 'SimBench rural benchmark', group: N_('Village') },
  simbench_rural3_2024_v1: { label: N_('Village · 2024 scenario'), sub: 'SimBench rural benchmark, scenario 1', group: N_('Village'), year: 2024 },
  simbench_rural3_2034_v1: { label: N_('Village · 2034 scenario'), sub: 'SimBench rural benchmark, scenario 2', group: N_('Village'), year: 2034 },
  simbench_urban6_v1: { label: N_('City · today'), sub: 'SimBench urban benchmark', group: N_('City') },
  simbench_urban6_2024_v1: { label: N_('City · 2024 scenario'), sub: 'SimBench urban benchmark, scenario 1', group: N_('City'), year: 2024 },
  simbench_urban6_2034_v1: { label: N_('City · 2034 scenario'), sub: 'SimBench urban benchmark, scenario 2', group: N_('City'), year: 2034 },
  five_house_v1: { label: N_('Training street · 5 houses'), sub: 'Hand-built test feeder', group: N_('Other') },
};
const VERDICT = {
  within_limits_all_samples: { tone: 'ok', glyph: '●', short: N_('Fits'), long: N_('Fits in every tested case') },
  mixed_across_samples: { tone: 'check', glyph: '◆', short: N_('Check'), long: N_('Depends on the household load') },
  violation_all_samples: { tone: 'bad', glyph: '▲', short: N_('Does not fit'), long: N_('Does not fit in any tested case') },
  indeterminate: { tone: 'muted', glyph: '○', short: N_('Failed'), long: N_('The calculation did not finish') },
};
// Label tables hold English keys; translate with t() where they are shown.
const PLAIN = {
  vlow: N_('Every metre of cable costs a little voltage, and every kilowatt drawn makes that loss bigger. Homes at the far end of a long feeder feel it most, so the same charger can fit near the substation and not at the end of the street.'),
  vhigh: N_('Solar panels push power back towards the substation. That lifts the voltage instead of lowering it, and on a sunny day with little demand the far end of the feeder rises the most.'),
  line: N_('Each cable can carry only so much current before it overheats. A new device adds current to every cable between the substation and the home.'),
  trafo: N_('All homes share one transformer. When total demand or feed-in gets close to its rating, any new device pushes it over.'),
};
const CAP_CLASSES = {
  ev: { thresholds: [11, 22], names: [N_('Below 11 kW: a standard wallbox does not fit'), N_('11 to 21 kW'), N_('22 kW or more')] },
  pv: { thresholds: [10, 30], names: [N_('Below 10 kW'), N_('10 to 29 kW'), N_('30 kW or more')] },
};
const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;
const $ = (id) => document.getElementById(id);

const S = {
  net: 'simbench_rural3_v1', mode: 'requests', topo: null, batch: null, hosting: {}, scene: null,
  sel: null, scen: 'auto', load: null, tab: 'why', fixes: {}, preview: null, filter: 'all',
  capKind: 'ev', capSel: null, feeder: null, errors: [], prevNums: {}, keyboard: false,
  gen: 0, hostingState: {}, enter: true, cmode: 'independent', source: null,
  day: {}, dayOpt: { battery: 0, scale: 1 }, validation: null, rows: [], meta: {},
  learn: { chapter: 'tour', both: true, term: null, show: null, answers: {}, where: 'far', kind: 'ev', p: 11, runs: {} },
};
const SAMPLE_FILE = { five_house_v1: 'sample_requests.csv', simbench_rural3_v1: 'sample_requests_village.csv', simbench_urban6_v1: 'sample_requests_urban.csv',
  simbench_rural3_2024_v1: 'sample_requests_village.csv', simbench_rural3_2034_v1: 'sample_requests_village.csv',
  simbench_urban6_2024_v1: 'sample_requests_urban.csv', simbench_urban6_2034_v1: 'sample_requests_urban.csv' };
const BATTERY = { 0: [0, 0], 5: [5, 3], 10: [10, 5], 15: [15, 11] };   // kWh: [kWh, kW]
const CMODE = {
  independent: { label: N_('Each alone'), foot: N_('Each request is checked alone on the existing grid.'), busy: N_('Checking the request list…') },
  queue: { label: N_('Arrival order'), foot: N_('Like a grid operator: requests are checked in file order, and each one that fits is added to the grid before the next is checked.'), busy: N_('Checking the requests in arrival order…') },
  auto: { label: N_('Auto-resolve'), foot: N_('Arrival order, and the tool solves what it can on its own. For a request that does not fit it first tries one transformer tap step, then the largest power that still fits. Whatever it chooses is calculated again before it is approved.'), busy: N_('Checking, resolving and re-checking the requests…') },
};
let IDX = null; // per-network lookups
// The request panel: on Requests, and inside a grid project for one of its requests (gf-project.js lends S.batch).
const reqView = () => S.mode === 'requests' || Project.requestOpen();
// Voltages on map labels: 4 decimals in a project, where the lists show them so near a limit (0.8986, not 0.899).
const puMap = (v) => (Project.isMode(S.mode) ? fix(v, 4) : pu(v));

/* ---------- data helpers ---------- */
function index(topo) {
  const bus = new Map(topo.buses.map((b, i) => [b.id, i]));
  const byId = new Map(topo.buses.map((b) => [b.id, b]));
  const homes = topo.buses.filter((b) => b.kind === 'home');
  const lineOf = new Map(topo.lines.map((l, i) => [l.from + '>' + l.to, i]).concat(topo.lines.map((l, i) => [l.to + '>' + l.from, i])));
  const path = (id) => { const out = []; let b = byId.get(id); while (b && b.kind !== 'source') { out.unshift(b); b = byId.get(b.parent); } return out; };
  return { bus, byId, homes, lineOf, path };
}
const caseKeys = () => {
  if (S.batch) return Object.keys(S.batch.base);
  const sw = S.topo?.profile?.sweep; if (!sw) return [];   // no results yet: the study plan from the network profile
  const loads = Array.from({ length: sw.samples }, (_, i) => +(sw.load_scale_min + (sw.load_scale_max - sw.load_scale_min) * i / Math.max(1, sw.samples - 1)).toFixed(4));
  return ['last', 'pv'].flatMap((sc) => loads.map((l) => `${sc}_${l}`));
};
const scenOf = (k) => k.split('_')[0];
const loadOf = (k) => parseFloat(k.split('_')[1]);
// The four further SimBench study cases (docs/simbench.md); 'last' and 'pv' are hL and lPV.
const MORE_CASES = { n1: 'High load (n-1)', hW: 'High load, high wind', hPV: 'High load, high PV', lW: 'Low load, high wind' };
const caseName = (k) => t('{case} · {p} % household load', { case: MORE_CASES[scenOf(k)] || t(scenOf(k) === 'last' ? 'High load' : 'High solar'), p: Math.round(loadOf(k) * 100) });
// One English word with two meanings gets a context key 'Check|column'; English shows the word itself.
const tc = (en, ctx) => { const k = `${en}|${ctx}`, v = t(k); return v === k ? en : v; };
// Long texts from the calculation engine stay in English; in German one muted line says so above them.
const srvNote = () => (getLang() === 'de' ? `<p class="mu small srvnote">${t('Explanations from the calculation engine are shown in English.')}</p>` : '');
const limits = () => S.batch.limits;
const toneOf = (id) => (VERDICT[S.batch.variants[id].rob] || VERDICT.indeterminate).tone;
const inFilter = (id) => { const tn = toneOf(id); return S.filter === 'all' || tn === S.filter || (S.filter === 'check' && tn === 'muted'); };
const counts = () => {
  const c = { all: 0, bad: 0, check: 0, ok: 0 };
  for (const id of S.batch.order) { const tn = toneOf(id); c.all++; c[tn === 'muted' ? 'check' : tn]++; }
  return c;
};

// The constraint closest to (or furthest past) its limit, using the engine's normalised margin. An element the server
// flags as outside its limit has a margin below zero even where its rounded value sits on the limit.
function binding(c, L = limits()) {
  let best = null;
  const consider = (kind, i, value, limit, margin, unitMargin, out) => {
    if (out && margin >= 0) { margin = -1e-9; unitMargin = -1e-9; }
    const norm = margin / limit;
    if (!best || norm < best.norm) best = { kind, i, value, limit, norm, margin: unitMargin };
  };
  const mid = (L.min_voltage_pu + L.max_voltage_pu) / 2;
  c.V.forEach((v, i) => {
    const out = outside(c, 'V', i, L);
    consider('vlow', i, v, L.min_voltage_pu, v - L.min_voltage_pu, (v - L.min_voltage_pu) * 100, out && v < mid);
    consider('vhigh', i, v, L.max_voltage_pu, L.max_voltage_pu - v, (L.max_voltage_pu - v) * 100, out && v >= mid);
  });
  c.L.forEach((l, i) => consider('line', i, l, L.max_line_loading_percent, L.max_line_loading_percent - l, L.max_line_loading_percent - l, outside(c, 'L', i, L)));
  consider('trafo', 0, c.T, L.max_transformer_loading_percent, L.max_transformer_loading_percent - c.T, L.max_transformer_loading_percent - c.T, outside(c, 'T', 0, L));
  return best;
}
const worstKey = (run) => caseKeys().filter((k) => run.cases[k]).reduce((a, k) => (!a || binding(run.cases[k]).norm < binding(run.cases[a]).norm ? k : a), null);

function current() {
  const req = S.batch.variants[S.sel]; if (!req) return null;
  const run = S.preview || req;
  if (!run.cases || !Object.keys(run.cases).length) return { req, run, key: null };
  let key = worstKey(run);
  if (S.scen !== 'auto') { const want = S.load ?? loadOf(key); key = caseKeys().find((x) => scenOf(x) === S.scen && Math.abs(loadOf(x) - want) < 1e-6 && run.cases[x]) || caseKeys().find((x) => scenOf(x) === S.scen && run.cases[x]) || key; }
  const prop = run.cases[key], base = (run.base && run.base[key]) || S.batch.base[key];
  return { req, run, key, prop, base, bind: binding(prop), baseBind: null };
}
// How far the binding element of a request already sits from its limit before the request (same unit as bind.margin).
function marginBefore(base, bind) {
  const b0 = binding(base);
  return b0.kind === bind.kind && b0.i === bind.i ? b0.margin : bind.kind.startsWith('v')
    ? (bind.kind === 'vlow' ? (base.V[bind.i] - bind.limit) * 100 : (bind.limit - base.V[bind.i]) * 100)
    : bind.kind === 'line' ? bind.limit - base.L[bind.i] : bind.limit - base.T;
}
const bindValue = (bind) => bind.kind.startsWith('v') ? `${pu(bind.value)} p.u.` : pct(bind.value);
// The limit the request is judged on is already broken before the request: { bind, before, base } or null.
function preBroken(run) {
  if (!run.cases || !Object.keys(run.cases).length) return null;
  const key = worstKey(run); if (!key) return null;
  const prop = run.cases[key], base = (run.base && run.base[key]) || S.batch.base[key]; if (!base) return null;
  const bind = binding(prop), before = marginBefore(base, bind);
  return before < 0 ? { bind, before, base, prop } : null;
}
// The baseline's worst limit when it is already broken, from the grid values every case carries (no request involved).
function baselineBroken() {
  let w = null;
  for (const k of Object.keys(S.batch.base || {})) { const b = binding(S.batch.base[k]); if (b.margin < 0 && (!w || b.norm < w.norm)) w = b; }
  return w;
}
const reqTitle = (r) => t(r.kind === 'ev' ? '{p} kW EV charger' : '{p} kW solar system', { p: dec(+r.p) });
const procOf = (r) => r.kind === 'ev'
  ? (r.p > 12 ? { tag: t('Approval'), text: t('Wallboxes above 12 kVA need the grid operator’s approval before use (NAV §19(2)).') }
    : { tag: t('Notification'), text: t('Wallboxes up to 12 kVA only have to be registered with the grid operator (NAV §19(2)).') })
  : { tag: t('Connection request'), text: t('Solar systems are connected after the operator checks them under the low-voltage connection rule VDE-AR-N 4105.') };
// Which household-load samples the request holds at; describes a 'check' verdict from the results.
function verdictText(run) {
  const v = VERDICT[run.rob] || VERDICT.indeterminate;
  if (run.rob !== 'mixed_across_samples') return t(v.long);
  const loads = [...new Set(Object.keys(run.cases).map(loadOf))].sort((a, b) => a - b);
  const ok = loads.map((l) => Object.keys(run.cases).filter((k) => Math.abs(loadOf(k) - l) < 1e-6).every((k) => run.cases[k].ok));
  const pctl = (l) => Math.round(l * 100) + ' %';
  const okLoads = loads.filter((_, i) => ok[i]);
  if (ok.every((x, i) => i === 0 || x <= ok[i - 1])) return t('Fits only up to {p} household load', { p: pctl(okLoads[okLoads.length - 1]) });
  if (ok.every((x, i) => i === 0 || x >= ok[i - 1])) return t('Fits only from {p} household load', { p: pctl(okLoads[0]) });
  return t('Fits at {list} household load only', { list: okLoads.map(pctl).join(', ') });
}
const where = (busId) => { const b = IDX.byId.get(busId); return b ? t('Feeder {f} · {d} m from substation', { f: b.feeder, d: Math.round(b.dist_m) }) : ''; };
const feederOf = (busId) => { const b = IDX.byId.get(busId); return b ? t('Feeder {f}', { f: b.feeder }) : ''; };
const elementName = (bd) => bd.kind === 'line' ? t('Cable {n}', { n: S.topo.lines[bd.i].id.replace('line_', '') }) : bd.kind === 'trafo' ? t('Substation transformer') : busName(S.topo.buses[bd.i].id);

// Scenario note for a SimBench 2024/2034 network (top of the request list, not the header).
function netNote() {
  const dc = S.topo?.device_counts, yr = NETWORKS[S.net]?.year;
  return yr && dc ? `<p class="net-note" id="net-note">${t('SimBench {year} scenario: {ev} EV chargers, {hp} heat pumps, {bat} batteries', { year: yr, ev: dc.ev ?? 0, hp: dc.heat_pump ?? 0, bat: dc.battery ?? 0 })}</p>` : '';
}

/* ---------- top bar ---------- */
function renderTop() {
  const opt = ([id, n]) => `<option value="${esc(id)}" ${id === S.net ? 'selected' : ''}>${esc(n.sub ? t(n.label) : n.label)}</option>`;
  const groups = [...new Set(Object.values(NETWORKS).map((n) => n.group).filter(Boolean))];
  const ungrouped = Object.entries(NETWORKS).filter(([, n]) => !n.group);
  $('net').innerHTML = groups.map((g) => `<optgroup label="${esc(t(g))}">${Object.entries(NETWORKS).filter(([, n]) => n.group === g).map(opt).join('')}</optgroup>`).join('')
    + (ungrouped.length ? `<optgroup label="${esc(t('Imported'))}">${ungrouped.map(opt).join('')}</optgroup>` : '')
    + `<option value="__import">${t('Import a network…')}</option>`;
  const nav = S.mode === 'project' ? 'projects' : S.mode;   // the workspace of a project belongs to Projects
  document.querySelectorAll('#modes [data-act="mode"]').forEach((b) => b.setAttribute('aria-current', b.dataset.v === nav ? 'page' : 'false'));
  $('net').disabled = S.mode === 'project';   // a project's network is part of the project
  // in a project its own bar is the navigation: the network, ①②③ and the File menu step aside (More › Leave project goes back)
  document.body.classList.toggle('in-project', Project.isMode(S.mode));
  $('net').title = S.mode === 'project' ? t('The network is part of the project.') : '';
  $('more-btn').classList.toggle('on', !!$('more-menu').querySelector('[aria-current="page"]'));
  moveIndicator($('modes'));
  $('sample').href = SAMPLE_FILE[S.net] || '';
  $('sample').hidden = !hasSample(S.net);
  Account.render();
  Project.renderBar();
}
function moveIndicator(group) {
  const on = group.querySelector('.more-btn.on') || group.querySelector('[aria-current="page"],[aria-selected="true"]'); const ind = group.querySelector('.ind');
  if (!on || !ind) return;
  ind.style.transform = `translateX(${on.offsetLeft}px) scaleX(${on.offsetWidth})`;
}

/* ---------- left panel ---------- */
function renderLeft() {
  const el = $('left');
  if (Project.isMode(S.mode)) el.innerHTML = Project.left();
  else if (Plan.isMode(S.mode)) el.innerHTML = Plan.left();
  else if (Research.isMode(S.mode)) el.innerHTML = Research.left();
  else if (Reference.isMode(S.mode)) el.innerHTML = Reference.left();
  else if (S.mode === 'learn') el.innerHTML = leftLearn();
  else if (!S.topo) { el.innerHTML = skeleton(t(S.mode === 'requests' ? 'Connection requests' : S.mode === 'capacity' ? 'Hosting capacity' : 'Grid data')); return; }
  else if (S.mode === 'requests') el.innerHTML = leftRequests();
  else if (S.mode === 'capacity') el.innerHTML = leftCapacity();
  else el.innerHTML = leftGrid();
  el.classList.toggle('enter', S.enter && !S.keyboard && !reduced); S.enter = false;
}
function leftRequests() {
  if (!S.batch) return S.source || document.body.classList.contains('busy') ? skeleton(t('Connection requests')) : `<div class="ph"><h2>${t('Connection requests')}</h2></div>
   <div class="empty-state"><p class="lead">${t('No requests for this network yet.')}</p>
   <p class="mu">${t('Upload a request list (CSV or Excel with the columns id, kind, bus, p_kw; bus is the home number), or open the Capacity map and check one home.')}</p>
   <div class="actions-row"><label class="btn pri" tabindex="0">${t('Upload a request list')}<input type="file" accept=".csv,.xlsx" hidden data-upload></label>${Form.newButton()}<button class="btn" data-act="mode" data-v="capacity">${t('Open the Capacity map')}</button></div></div>`;
  const c = counts();
  const show = S.batch.order.filter(inFilter);
  const chip = (k, label, n) => `<button class="chip" data-act="filter" data-v="${k}" aria-pressed="${S.filter === k}">${label} <span class="num">${n}</span></button>`;
  const qs = (v) => `<button data-act="cmode" data-v="${v}" aria-pressed="${S.cmode === v}">${t(CMODE[v].label)}</button>`;
  const badge = (r, v) => r.resolution ? (r.resolution.method === 'tap_step' ? `<span class="ok">● ${t('Tap step')}</span>` : r.resolution.approved_kw ? `<span class="ok">● ${t('At {p} kW', { p: dec(+r.resolution.approved_kw) })}</span>` : `<span class="${v.tone}">${v.glyph} ${t('Grid measure')}</span>`)
    : v.tone !== 'ok' && preBroken(r) ? `<span class="${v.tone}">${v.glyph} ${t('Grid already overloaded')}</span>`
    : `<span class="${v.tone}">${r.approved ? `● ${t('Approved')}` : t(v.short)}</span>`;
  const bb = baselineBroken();
  return `<div class="ph"><h2>${t('Connection requests')}</h2><span class="num mu">${c.all}</span></div>
  ${netNote()}${bb ? `<p class="banner-line bad" id="base-banner"><span class="g" aria-hidden="true">▲</span>${t('This network already breaks a limit before any request: {name} {value}. Every request is judged against that.', { name: esc(elementName(bb)), value: bindValue(bb) })}</p>` : ''}
  ${S.source ? `<div class="seg wide" role="group" aria-label="${esc(t('How requests are checked'))}">${qs('independent')}${qs('queue')}${qs('auto')}</div>
  <p class="foot">${t(CMODE[S.cmode].foot)}</p>` : `<p class="foot">${t('Quick checks: each is checked alone on the existing grid. Upload a request list to check requests in arrival order.')}</p>`}
  <div class="chips">${chip('all', t('All'), c.all)}${chip('bad', '▲ ' + t('Does not fit'), c.bad)}${chip('check', '◆ ' + t('Check'), c.check)}${chip('ok', '● ' + t('Fits'), c.ok)}</div>
  ${Form.newButton(true)}
  ${Decisions.progressBlock()}
  <ol class="queue" role="listbox" aria-label="${esc(t('Connection requests'))}">${show.map((id, i) => {
    const r = S.batch.variants[id], v = VERDICT[r.rob] || VERDICT.indeterminate;
    return `<li style="--i:${Math.min(i, 8)}"><button class="req" role="option" data-act="select" data-v="${esc(id)}" aria-selected="${id === S.sel}">
      <span class="g ${v.tone}" aria-hidden="true">${v.glyph}</span>
      <span class="req-main"><span class="req-t">${esc(reqTitle(r))}</span><span class="req-m">${esc(busName(r.bus))} · ${esc(feederOf(r.bus))}</span>${Form.metaLine(id)}<span class="req-d small" data-dc-row>${Decisions.statusHtml(id)}</span></span>
      <span class="req-r"><span class="num mu">${r.position ? '#' + r.position + ' · ' : ''}${esc(id)}</span>${badge(r, v)}</span></button>${id === S.sel ? Form.rowActions(id) : ''}</li>`;
  }).join('') || `<li class="empty">${t('No requests in this group.')}</li>`}</ol>
  ${S.errors.length ? `<details class="skipped"><summary>${t(S.errors.length > 1 ? '{n} rows in the file skipped' : '{n} row in the file skipped', { n: S.errors.length })}</summary>${srvNote()}${S.errors.map((e) => `<div class="srv">${t('Row {row} ({id}): {message}', { row: +e.row, id: esc(e.id), message: esc(e.message) })}</div>`).join('')}</details>` : ''}
  ${S.cmode !== 'independent' || !S.source ? '' : `<p class="foot">${t('Two requests on one feeder affect each other: switch to “Arrival order” to see it.')}</p>`}
  ${S.rows.length ? `<button class="btn" data-act="mode" data-v="plan">${t('Next: plan all requests together')}</button>` : ''}`;
}
function capItems() {
  const h = S.hosting[S.net]; if (!h) return null;
  return Object.entries(h[S.capKind]).map(([bus, v]) => ({ bus, v })).sort((a, b) => a.v - b.v || IDX.bus.get(a.bus) - IDX.bus.get(b.bus));
}
function capClass(v, kind = S.capKind) {
  const [a, b] = CAP_CLASSES[kind].thresholds;
  return v < a ? { tone: 'bad', glyph: '▲', color: TONE.bad, n: 0 } : v < b ? { tone: 'check', glyph: '◆', color: TONE.check, n: 1 } : { tone: 'ok', glyph: '●', color: TONE.ok, n: 2 };
}
function leftCapacity() {
  const items = capItems(), h = S.hosting[S.net];
  const seg = `<div class="seg" role="group" aria-label="${esc(t('Device type'))}"><button data-act="capkind" data-v="ev" aria-pressed="${S.capKind === 'ev'}">${t('EV charging')}</button><button data-act="capkind" data-v="pv" aria-pressed="${S.capKind === 'pv'}">${t('Solar')}</button></div>`;
  if (!items) return `<div class="ph"><h2>${t('Hosting capacity')}</h2></div>${seg}` + (S.hostingState[S.net] === 'error'
    ? `<p class="bad">${t('The capacity data could not be loaded.')}</p><button class="btn" data-act="retryhosting">${t('Try again')}</button>`
    : S.hostingState[S.net] === 'computing'
    ? `<div class="loading" data-hosting="computing"><i></i><p role="status">${t('The capacity map for this network is being calculated (about 20 minutes the first time).')} ${t('This view checks again every 15 seconds.')}</p></div>`
    : `<div class="loading"><i></i><p>${t('Loading the capacity of every connection point…')}</p></div>`);
  const low = items.filter((x) => capClass(x.v).n === 0).length, cap = h.cap_kw;
  const lead = S.capKind === 'ev'
    ? (low ? t('{x} homes cannot take a standard 11 kW wallbox without a measure.', { x: `<b class="bad">${t('{low} of {n}', { low, n: items.length })}</b>` }) : t('Every home can take an 11 kW wallbox.'))
    : (items[0].v >= cap ? t('Every home can take at least {cap} kW of new solar.', { cap: dec(cap) }) : t('Every home can take at least {v} of new solar. The search stops at {cap} kW.', { v: `<b>${dec(items[0].v)} kW</b>`, cap: dec(cap) }));
  return `<div class="ph"><h2>${t('Hosting capacity')}</h2></div>${seg}
  <p class="lead">${lead}</p>
  ${capacityStrip(items, cap, CAP_CLASSES[S.capKind].thresholds, (v) => capClass(v), S.capSel)}
  <ol class="queue cap" aria-label="${esc(t('Homes, lowest capacity first'))}">${items.map((it, i) => {
    const c = capClass(it.v), b = IDX.byId.get(it.bus);
    return `<li style="--i:${Math.min(i, 8)}"><button class="req" data-act="cappick" data-v="${esc(it.bus)}" aria-selected="${it.bus === S.capSel}">
      <span class="g ${c.tone}" aria-hidden="true">${c.glyph}</span>
      <span class="req-main"><span class="req-t">${esc(busName(it.bus))}</span><span class="req-m">${t('Feeder {f} · {d} m', { f: b.feeder, d: Math.round(b.dist_m) })}</span></span>
      <span class="req-r"><span class="num ${c.tone}">${it.v >= cap ? '≥ ' + dec(cap) : dec(it.v)} kW</span></span></button></li>`;
  }).join('')}</ol>`;
}
function leftGrid() {
  const tp = S.topo, st = tp.station;
  return `<div class="ph"><h2>${t('Grid data')}</h2></div>
  <div class="card"><div class="eyebrow">${t('Substation')}</div>
   <div class="kv"><span>${t('Transformer')}</span><span class="num">${st.sn_kva} kVA</span><span>${t('Short-circuit voltage')}</span><span class="num">${fix(st.vk_percent, 1)} %</span>
   ${st.tap ? `<span>${t('Tap changer')}</span><span class="num">${t('{n} steps × {p} %', { n: st.tap.max - st.tap.min + 1, p: fix(st.tap.step_percent, 1) })}</span>` : ''}
   <span>${t('Homes')}</span><span class="num">${tp.totals.homes}</span><span>${t('Cable length')}</span><span class="num">${fix(tp.totals.cable_m / 1000, 2)} km</span>
   <span>${t('Peak load (model)')}</span><span class="num">${kw(tp.totals.load_kw)}</span><span>${t('Existing solar')}</span><span class="num">${t('{kw} in {n} systems', { kw: kw(tp.totals.pv_kw), n: tp.totals.pv_systems })}</span></div></div>
  <div class="ph sub"><h3>${t('Feeders')}</h3><span class="mu">${t('select one to highlight it')}</span></div>
  <div class="scroll"><table class="tbl"><thead><tr><th>${t('Feeder')}</th><th>${t('Homes')}</th><th>${t('Far end')}</th><th>${t('Load')}</th><th>${t('Solar')}</th></tr></thead><tbody>
  ${tp.feeders.map((f) => `<tr data-act="feeder" data-v="${f.id}" class="${S.feeder === f.id ? 'on' : ''}" tabindex="0"><td>F${f.id}</td><td class="num">${f.homes}</td><td class="num">${Math.round(f.far_end_m)} m</td><td class="num">${kw(f.load_kw)}</td><td class="num">${kw(f.pv_kw)}</td></tr>`).join('')}
  </tbody></table></div>`;
}
const skeleton = (title) => `<div class="ph"><h2>${title}</h2></div><div class="skel">${'<i></i>'.repeat(7)}</div>`;

/* ---------- right panel ---------- */
function renderRight(animate) {
  const el = $('right');
  if (S.mode === 'projects') { if (!Project.keepRight()) el.innerHTML = Project.right(); return; }
  if (!S.topo && S.mode !== 'learn') { el.innerHTML = `<div class="loading"><i></i><p>${t('Loading the network…')}</p></div>`; return; }
  el.innerHTML = Project.requestOpen() ? Project.requestTop() + rightRequests() : Project.isMode(S.mode) ? Project.right() : Plan.isMode(S.mode) ? Plan.right() : Research.isMode(S.mode) ? Research.right() : Reference.isMode(S.mode) ? Reference.right() : S.mode === 'requests' ? rightRequests() : S.mode === 'capacity' ? rightCapacity() : S.mode === 'learn' ? rightLearn() : rightGrid();
  el.classList.remove('swap');
  if (animate && !reduced && !S.keyboard) { void el.offsetWidth; el.classList.add('swap'); }
  const tabs = el.querySelector('.tabs'); if (tabs) moveIndicator(tabs);
  countUp(el, animate && !S.keyboard);
}
function tile(k, label, value, digits, unit, delta, tone, note) {
  return `<div class="tile"><span class="tl">${label}</span>
  <span class="tv ${tone}"><span class="g" aria-hidden="true">${tone === 'bad' ? '▲' : tone === 'check' ? '◆' : '●'}</span><span class="num" data-k="${k}" data-v="${value}" data-d="${digits}">${fix(value, digits)}</span><small>${unit}</small></span>
  <span class="td num">${delta}</span><span class="td ${tone}">${t(tone === 'bad' ? 'outside limit' : tone === 'check' ? 'near limit' : 'within limit')}</span></div>`;
}
function rightRequests() {
  if (!S.batch) return S.source || document.body.classList.contains('busy') ? `<div class="loading"><i></i><p>${t('Checking connection requests…')}</p></div>` : `<div class="head"><div class="eyebrow srv">${esc(S.topo.name)}</div><h2>${t('Ready for requests')}</h2></div><p>${t('The network has been loaded and checked. Its data report is under Grid data.')}</p>`;
  const cur = current(); if (!cur) return `<p class="mu pad">${t('Select a request on the left.')}</p>`;
  const { req, run, key, prop, base, bind } = cur, v = VERDICT[run.rob] || VERDICT.indeterminate, proc = procOf(req), L = limits();
  if (!key) return `<div class="pad"><h2>${esc(reqTitle(req))}</h2><p class="bad">${t('The calculation for this request did not finish, so no result is shown.')}</p></div>`;
  const homes = IDX.homes.map((h) => IDX.bus.get(h.id));
  const isPv = scenOf(key) === 'pv';
  const pick = (c, f) => homes.reduce((a, i) => (f(c.V[i], c.V[a]) ? i : a), homes[0]);
  const vi = isPv ? pick(prop, (x, y) => x > y) : pick(prop, (x, y) => x < y);
  const vTone = outside(prop, 'V', vi, L) ? 'bad' : (isPv ? L.max_voltage_pu - prop.V[vi] : prop.V[vi] - L.min_voltage_pu) < 0.01 ? 'check' : 'ok';
  const li = prop.L.reduce((a, x, i) => (x > prop.L[a] ? i : a), 0);
  const ldTone = (x, lim, out) => (out ? 'bad' : x > lim * 0.8 ? 'check' : 'ok');
  const tiles = `<div class="tiles">
    ${tile('v', t(isPv ? 'Highest voltage' : 'Lowest voltage'), prop.V[vi], puDigits(prop.V[vi], L.min_voltage_pu, L.max_voltage_pu), 'p.u.', t('{d} pp at {bus}', { d: signed((prop.V[vi] - base.V[vi]) * 100), bus: esc(busName(S.topo.buses[vi].id).replace(/^(Home|Haus) /, 'H')) }), vTone)}
    ${tile('l', t('Busiest cable'), prop.L[li], 1, '%', `${signed(prop.L[li] - base.L[li], 1)} pp`, ldTone(prop.L[li], L.max_line_loading_percent, outside(prop, 'L', li, L)))}
    ${tile('t', t('Transformer'), prop.T, 1, '%', `${signed(prop.T - base.T, 1)} pp`, ldTone(prop.T, L.max_transformer_loading_percent, outside(prop, 'T', 0, L)))}</div>`;
  const tab = (id, label) => `<button role="tab" data-act="tab" data-v="${id}" aria-selected="${S.tab === id}">${label}</button>`;
  return `${S.preview ? `<div class="banner"><span>${t('Previewing fix: {title}', { title: `<b>${esc(fixText(S.preview)[0])}</b>` })}</span><span class="mu small">${t('Only a preview. Nothing is saved until you use it.')}</span><span><button class="btn pri" data-act="dc-use" data-v="${esc(S.preview.key)}">${t('Use this fix')}</button> <button class="lnk" data-act="unpreview">${t('Back to the request')}</button></span></div>` : ''}
  <div class="head">
    <div class="eyebrow"><span class="num">${esc(S.sel)}</span> · ${esc(busName(req.bus))} · <span class="tag">${proc.tag}</span></div>
    <h2>${esc(reqTitle(run))}</h2>
    <div class="verdict ${v.tone}" aria-live="polite"><span class="g" aria-hidden="true">${v.glyph}</span>${esc(verdictText(run))}</div>
    ${(() => { const pb = S.preview ? null : preBroken(run); if (!pb) return ''; const bv = bindValue({ ...pb.bind, value: pb.bind.kind.startsWith('v') ? pb.base.V[pb.bind.i] : pb.bind.kind === 'line' ? pb.base.L[pb.bind.i] : pb.base.T });
      return `<p class="pre-broken bad"><span class="g" aria-hidden="true">▲</span>${t('The grid already breaks this limit before the request: {name} at {value}. This request adds {d} pp.', { name: esc(elementName(pb.bind)), value: bv, d: fix(pb.before - pb.bind.margin, 1) })}</p>`; })()}
    ${S.preview ? '' : Decisions.decideBlock(S.sel)}
    ${firstView(cur)}
    <div class="mu small">${esc(where(req.bus))}</div>
    ${pdfControl()}
    ${req.alone ? `<div class="queue-note">${t('Checked alone on the existing grid (quick check).')}</div>`
      : req.position ? `<div class="queue-note">${req.existing.length ? t(req.existing.length > 1 ? 'Checked on the existing grid plus {n} approved earlier: {ids}.' : 'Checked on the existing grid plus 1 approved earlier: {ids}.', { n: req.existing.length, ids: req.existing.map((x) => esc(x.id)).join(', ') }) : t('First in the queue: checked on the existing grid.')} ${t(req.approved ? 'Approved, so later requests see it in the grid.' : 'Not approved, so later requests do not include it.')}${resolutionText(req)}</div>` : ''}
  </div>
  <h3 class="sub-h details-h">${t('Details')}</h3>
  ${tiles}
  <div class="caseline"><span class="mu">${t('Showing')}</span> ${esc(caseName(key))}${S.scen === 'auto' ? ` <span class="tag soft">${t('worst case')}</span>` : ''}</div>
  <div class="tabs" role="tablist">${tab('why', t('Why'))}${tab('fixes', t('Fixes'))}${tab('rules', Checks.rulesLabel())}${tab('day', t('Day'))}${tab('evidence', t('Evidence'))}<span class="ind" aria-hidden="true"></span></div>
  <div class="tabbody">${S.tab === 'why' ? whyTab(cur) : S.tab === 'fixes' ? fixesTab(cur) + Checks.costSection(cur) : S.tab === 'rules' ? Checks.rulesTab(cur) : S.tab === 'day' ? Checks.dayTab(cur, dayTab) : evidenceTab(cur)}</div>`;
}
// The first view of a request: one line on why, and the fix to take (only what is already known; no new calculation).
function reasonLine(bd) {
  const name = esc(elementName(bd));
  if (bd.margin >= 0) return t('Closest to a limit: {name}, {m} {unit} left.', { name, m: fix(bd.margin, 2), unit: bd.kind.startsWith('v') ? t('pp') : t('pp of rating') });
  if (bd.kind === 'vlow') return t('The voltage at {name} drops below the limit.', { name });
  if (bd.kind === 'vhigh') return t('The voltage at {name} rises above the limit.', { name });
  return bd.kind === 'line' ? t('{name} is overloaded.', { name }) : t('The substation transformer is overloaded.');
}
function fixLine(req, run) {
  const res = req.resolution, F = S.fixes[S.sel], planned = Project.requestOpen() ? null : Plan.decisionFor(S.sel);
  if (run.rob === 'within_limits_all_samples' && !res) return t('No fix needed.');
  if (res) return res.method === 'tap_step' ? t('Resolved: the transformer tap moved one step.') : res.approved_kw ? t('Resolved: approved at {p} kW.', { p: dec(+res.approved_kw) }) : t('A grid measure is needed.');
  if (planned) return `${t('Area plan: {d}', { d: esc(planned) })} <button class="lnk" data-act="mode" data-v="plan">${t('Open the plan')}</button>`;
  const best = F && F.fixes && F.fixes.find((f) => f.holds);
  if (best) return esc(fixText(best)[0]);
  if (F && F.fixes) return t('No single option fits. Plan all requests together in the Plan step.');
  return `<button class="lnk" data-act="tab" data-v="fixes">${t('Show the options')}</button>`;
}
const firstView = (cur) => `<p class="why1">${reasonLine(cur.bind)}</p><p class="fix1"><span class="eyebrow">${t('Recommended fix')}</span> ${fixLine(cur.req, cur.run)}</p>`;
function whyTab({ req, run, key, prop, base, bind }) {
  const b0 = binding(base);
  const sameEl = (x, y) => x.kind === y.kind && x.i === y.i;
  const before = sameEl(b0, bind) ? b0.margin : bind.kind.startsWith('v')
    ? (bind.kind === 'vlow' ? (base.V[bind.i] - bind.limit) * 100 : (bind.limit - base.V[bind.i]) * 100)
    : bind.kind === 'line' ? bind.limit - base.L[bind.i] : bind.limit - base.T;
  const unit = bind.kind.startsWith('v') ? N_('pp') : N_('pp of rating');
  const name = elementName(bind), over = bind.margin < 0;
  const valueTxt = bind.kind.startsWith('v') ? `${pu(bind.value)} p.u.` : pct(bind.value);
  const limTxt = bind.kind.startsWith('v') ? `${fix(bind.limit, 2)} p.u.` : `${dec(bind.limit)} %`;
  const SAY = over
    ? { vlow: N_('{name} drops to {value}, past the limit of {limit}'), vhigh: N_('{name} rises to {value}, past the limit of {limit}'), line: N_('{name} carries {value}, past the limit of {limit}'), trafo: N_('{name} runs at {value}, past the limit of {limit}') }
    : { vlow: N_('Closest to a limit: {name} drops to {value}, {margin} {unit} inside the {limit} limit.'), vhigh: N_('Closest to a limit: {name} rises to {value}, {margin} {unit} inside the {limit} limit.'), line: N_('Closest to a limit: {name} carries {value}, {margin} {unit} inside the {limit} limit.'), trafo: N_('Closest to a limit: {name} runs at {value}, {margin} {unit} inside the {limit} limit.') };
  const headline = t(SAY[bind.kind], { name: `<b>${esc(name)}</b>`, value: `<span class="num${over ? ' bad' : ''}">${valueTxt}</span>`, limit: limTxt, margin: fix(Math.abs(bind.margin), 2), unit: t(unit) });
  const target = bind.kind.startsWith('v') ? S.topo.buses[bind.i].id : bind.kind === 'line' ? (IDX.byId.get(S.topo.lines[bind.i].to).dist_m > IDX.byId.get(S.topo.lines[bind.i].from).dist_m ? S.topo.lines[bind.i].to : S.topo.lines[bind.i].from) : run.bus;
  const path = IDX.path(target).map((b) => { const i = IDX.bus.get(b.id); return { d: b.dist_m, vb: base.V[i], vp: prop.V[i] }; });
  return `<p class="lead">${headline}</p>
  <div class="margin"><div class="mrow"><span>${t('Margin before the request')}</span><span class="num">${signed(before)} ${t(unit)}</span></div>
   ${marginBar(before, bind.margin, unit)}
   <div class="mrow"><span>${t(over ? 'Short of the limit' : 'Margin left')}</span><span class="num ${over ? 'bad' : 'ok'}">${signed(bind.margin)} ${t(unit)}</span></div>
   <div class="legend-row"><span><i class="sw used"></i>${t('used by the request')}</span><span><i class="sw left"></i>${t('left')}</span>${over ? `<span><i class="sw short"></i>${t('missing')}</span>` : ''}</div></div>
  <div class="sub-h">${t('Voltage along the cable to {name}', { name: esc(busName(target)) })}</div>
  ${profileChart(path, limits(), { label: t('Voltage from the substation to {name}', { name: busName(target) }) })}
  <div class="legend-row"><span><i class="ln base"></i>${t('today')}</span><span><i class="ln prop"></i>${t('with the request')}</span><span><i class="sq"></i>${t('outside the limit')}</span></div>
  <div class="plain"><span class="eyebrow">${t('In plain words')}</span><p>${t(PLAIN[bind.kind])}</p></div>`;
}
function fixesTab({ req, run }) {
  const F = S.fixes[S.sel];
  const res = S.batch.variants[S.sel].resolution;
  if (res && res.method === 'tap_step') return `<p class="lead">${t('Already resolved by the tool: the transformer tap was moved one step and the full {p} kW was approved.', { p: dec(+res.requested_kw) })}</p><p class="mu">${t('To compare this with the other options (a power limit, a second cable), switch the list to “Arrival order” and open this request again.')}</p>`;
  if (res && res.approved_kw) return `<p class="lead">${t('Already resolved: approved at {p} instead of the requested {req} kW.', { p: `<span class="num">${dec(+res.approved_kw)} kW</span>`, req: dec(+res.requested_kw) })}</p><p class="mu">${t('To see what the full {p} kW would need (a second cable, a bigger transformer), switch the list to “Arrival order” and open this request again.', { p: dec(+res.requested_kw) })}</p>`;
  if (S.batch.variants[S.sel].rob === 'within_limits_all_samples') return `<p class="lead">${t('This request fits in every tested case. No fix is needed.')}</p>`;
  if (!F) { loadFixes(S.sel); return fixLoading(); }
  if (F === 'loading') return fixLoading();
  if (F.error) return `<p class="bad srv">${esc(F.error)}</p><button class="btn" data-act="retryfix">${t('Try again')}</button>`;
  const ok = F.fixes.filter((f) => f.holds).length;
  return `<p class="lead">${ok ? t(ok === 1 ? '1 of {n} options fit in every tested case.' : '{ok} of {n} options fit in every tested case.', { ok, n: F.fixes.length }) : t('No single option fits in every tested case.')}</p>
  <ol class="fixes">${F.fixes.map((f, i) => {
    const k = worstKey(f), bd = k && binding(f.cases[k]), unit = bd && (bd.kind.startsWith('v') ? N_('pp') : N_('pp of rating')), [title, why] = fixText(f);
    return `<li><button class="fix" data-act="preview" data-v="${i}" aria-pressed="${S.preview === f}">
      <span class="fix-t">${esc(title)}</span><span class="g ${f.holds ? 'ok' : 'check'}">${f.holds ? '● ' + t('fits') : '◆ ' + t('not enough')}</span>
      <span class="fix-w">${esc(why)}</span>
      ${bd ? `<span class="fix-n num">${t('Worst margin {m} {unit} · study {hash}', { m: signed(bd.margin), unit: t(unit), hash: esc(f.hash) })}</span>` : ''}</button></li>`;
  }).join('')}</ol>
  <p class="foot">${t('Click an option to see its calculated result in the view. Every option is its own set of {n} power-flow studies.', { n: caseKeys().length })}</p>`;
}
// Fix options come from the engine in English; in German their title and reason are translated by their key.
const FIX = {
  limit_power: [N_('Limit the device to {p} kW'), N_('The largest power, in 0.1 kW steps, that stays inside the limits in every tested case.')],
  dim: [N_('Let the operator dim it to {dim} kW when the grid is stressed'), N_('German rule §14a allows temporary dimming of chargers to no less than 4.2 kW. This checks the dimmed state.')],
  reactive: [N_('Inverter absorbs reactive power (cos φ {cos})'), N_('Absorbing reactive power lowers the voltage rise a little. It also increases cable current.')],
  parallel_cable: [N_('Lay a second cable from the station to this house'), N_('Two cables in parallel halve the resistance on the way to the house, so less voltage is lost.')],
  tap_raise: [N_('Move the transformer tap one step (raise the village voltage by about {percent} %)'), N_('The station transformer can shift every voltage in the village up or down. It helps one worst case and costs margin in the other.')],
  tap_lower: [N_('Move the transformer tap one step (lower the village voltage by about {percent} %)'), N_('The station transformer can shift every voltage in the village up or down. It helps one worst case and costs margin in the other.')],
  reinforce: [N_('Replace the street cable with a larger one (150 mm²)'), N_('A thicker cable has about a third of the resistance, so less voltage is lost along the street.')],
};
function fixText(f) {
  const step = (f.measures || []).find((m) => m.kind === 'tap_step')?.steps;
  const k = FIX[f.key === 'tap' ? (step < 0 ? 'tap_raise' : 'tap_lower') : f.key];
  if (getLang() !== 'de' || !k) return [f.title, f.why];
  return [t(k[0], { p: dec(+f.p), dim: dec(4.2), cos: fix(0.9, 2), percent: dec(+(S.topo.station.tap?.step_percent ?? 0)) }), t(k[1])];
}
const fixLoading = () => `<div class="loading"><i></i><p>${t('Calculating the options. Each one is a full set of power-flow studies, so this takes about ten seconds.')}</p></div>`;
function resolutionText(req) {
  const r = req.resolution, tap = (req.measures || []).find((m) => m.kind === 'tap_step');
  const onTap = tap && !(r && r.method === 'tap_step') ? ' ' + t('Checked with the transformer tap moved one step, a setting the tool took for an earlier request.') : '';
  if (!r) return onTap;
  const BLOCK = { voltage_low: N_('the lowest voltage'), voltage_high: N_('the highest voltage'), line_loading: N_('a cable’s loading'), transformer_loading: N_('the transformer’s loading') };
  const kwSpan = `<span class="num">${dec(+r.approved_kw)} kW</span>`, n = caseKeys().length;
  if (r.method === 'tap_step') return ` <b>${t('Resolved by the tool:')}</b> ${t(r.tap_steps < 0 ? 'the request did not fit, so it moved the transformer tap one step (every voltage in the network about {p} % higher), ran all {n} studies again with everything approved before, and approved the full {kw}. The tap stays for every later request.' : 'the request did not fit, so it moved the transformer tap one step (every voltage in the network about {p} % lower), ran all {n} studies again with everything approved before, and approved the full {kw}. The tap stays for every later request.', { p: fix(r.tap_percent, 1), n, kw: kwSpan })}`;
  if (r.method === 'limit_power') return `${onTap} <b>${t('Resolved by the tool:')}</b> ${t('the requested {req} kW did not fit, so it searched the largest power that fits with a reserve ({v} pp voltage, {l} % loading), ran all {n} studies again at that power and approved {kw}.', { req: dec(+r.requested_kw), v: fix(r.reserve.voltage_pu * 100, 1), l: dec(r.reserve.loading_percent), n, kw: kwSpan })}`;
  return `${onTap} <b>${t('The tool could not resolve this one.')}</b> ${t('A tap step is not available or not enough, and no power from {p} kW upward fits with the reserve. It is blocked by {what}.', { p: dec(+r.min_useful_kw), what: t(BLOCK[r.blocked_by?.kind] || 'a limit') })}${r.second_cable_fits === undefined ? '' : ' ' + t(r.second_cable_fits ? 'A second cable to this home would be enough (calculated).' : 'A second cable to this home would not be enough either (calculated), so the limit is upstream.')}`;
}
const dayKey = () => `${S.sel}|${S.dayOpt.battery}|${S.dayOpt.scale}`;
function dayTab({ req }, below = '') {
  if (!S.topo.has_day_profiles) return `<p class="lead">${t('The day simulation needs load and solar profiles over time.')}</p><p class="mu">${t('They come with the two SimBench networks (village and urban district). This network has none, so only the worst-case check is available here.')}</p>`;
  const o = S.dayOpt, D = S.day[dayKey()];
  const ob = (group, v, l) => `<button data-act="dayopt" data-v="${group}:${v}" aria-pressed="${o[group] === v}">${l}</button>`;
  const controls = `<div class="dayopts"><div><span class="sub-h">${t('Battery at the home')}</span><div class="seg wide" role="group" aria-label="${esc(t('Battery size'))}">${ob('battery', 0, t('None'))}${ob('battery', 5, '5 kWh')}${ob('battery', 10, '10 kWh')}${ob('battery', 15, '15 kWh')}</div></div>
   <div><span class="sub-h">${t('Household demand')}</span><div class="seg wide" role="group" aria-label="${esc(t('Household demand'))}">${ob('scale', 1, t('As today'))}${ob('scale', 1.5, '× ' + dec(1.5))}${ob('scale', 2, '× 2')}</div></div></div>${below}`;
  if (!D) { loadDay(S.sel); return controls + dayLoading(); }
  if (D === 'loading') return controls + dayLoading();
  if (D.error) return controls + `<p class="bad srv">${esc(D.error)}</p><button class="btn" data-act="retryday">${t('Try again')}</button>`;
  const ev = D.request.kind === 'ev', L = D.limits, by = Object.fromEntries(D.scenarios.map((x) => [x.key, x]));
  const field = ev ? 'v_min' : 'v_max', sumKey = ev ? 'lowest_v' : 'highest_v';
  const NAME = Object.fromEntries(Object.entries({ today: N_('before the request'), request: N_('request, uncontrolled'), controlled: ev ? N_('with §14a dimming') : N_('with curtailment'), battery: N_('with battery') }).map(([k, x]) => [k, t(x)]));
  const dev = by.request.series.device_kw, on = dev.map((x, i) => (Math.abs(x) > 0.01 ? i : -1)).filter((i) => i >= 0);
  const volt = dayChart(D.scenarios.map((x) => ({ key: x.key, values: x.series[field], bad: x.key === 'today' ? null : x.series.ok.map((k) => !k) })),
    { lo: L.min_voltage_pu, hi: L.max_voltage_pu }, { label: t(ev ? 'Lowest voltage in the network over the day' : 'Highest voltage in the network over the day'), window: ev && on.length ? [on[0], on[on.length - 1]] : null, unit: 'p.u.' });
  const power = dayChart(D.scenarios.filter((x) => x.key !== 'today').map((x) => ({ key: x.key, values: x.series.device_kw })), null, { label: t('Power at the connection point over the day'), digits: 1, minPad: 1, unit: t('kW at the connection point (+ draws, − feeds in)') });
  const legend = `<div class="legend-row">${D.scenarios.map((x) => `<span><i class="ln d-${x.key}"></i>${NAME[x.key]}</span>`).join('')}<span><i class="sq"></i>${t('quarter-hour outside a limit')}</span></div>`;
  const row = (x) => `<tr><td>${NAME[x.key]}</td><td class="num ${x.summary.fits ? 'ok' : 'bad'}">${x.summary.fits ? '● 0' : '▲ ' + x.summary.quarter_hours_outside}</td><td class="num">${pu(x.summary[sumKey])} <span class="mu">${x.summary[sumKey + '_at']}</span></td><td class="num">${x.key === 'today' ? '–' : fix(x.summary.energy_kwh, 1)}</td></tr>`;
  const c = by.controlled, verdict = !by.request.summary.fits && c && c.summary.fits
    ? `<span class="ok">●</span> ${t('Uncontrolled, the request breaks a limit in {qh} ({when}). {ctrl} in exactly those quarter-hours removes every one, and the full {kwh} kWh is still delivered.', { qh: `<b>${t(by.request.summary.quarter_hours_outside > 1 ? '{n} quarter-hours' : '{n} quarter-hour', { n: by.request.summary.quarter_hours_outside })}</b>`, when: by.request.summary.when.join(', '), ctrl: ev ? t('Dimming to {p} kW', { p: dec(4.2) }) : t('Curtailing'), kwh: fix(c.summary.energy_kwh, 1) })}`
    : by.request.summary.fits ? `<span class="ok">●</span> ${t('On this day the request stays inside every limit for all 96 quarter-hours, so no control is needed.')}`
    : !by.today.summary.fits ? `<span class="bad">▲</span> ${t('The grid is already outside a limit before the request ({when}). Control of this one device cannot fix that.', { when: by.today.summary.when.join(', ') })}`
    : `<span class="check">◆</span> ${t(ev ? 'The request breaks a limit in {n} quarter-hours, and dimming alone leaves {m}. It needs a grid measure.' : 'The request breaks a limit in {n} quarter-hours, and curtailment alone leaves {m}. It needs a grid measure.', { n: by.request.summary.quarter_hours_outside, m: c ? c.summary.quarter_hours_outside : '?' })}`;
  const d = D.day;
  return `${controls}
  <p class="lead">${verdict}</p>
  <div class="sub-h">${t(ev ? 'Lowest voltage in the network' : 'Highest voltage in the network')} · ${esc(d.date)}</div>${volt}${legend}
  <div class="scroll"><table class="tbl"><thead><tr><th>${t('Scenario')}</th><th>${t('Quarter-hours outside')}</th><th>${t(ev ? 'Lowest voltage' : 'Highest voltage')}</th><th>kWh</th></tr></thead><tbody>${D.scenarios.map(row).join('')}</tbody></table></div>
  ${srvNote()}
  ${c && c.passes ? `<div class="sub-h">${t('What the control loop did on its own')}</div><ol class="passes">${c.passes.map((p) => `<li><span class="num">${t('Pass {n}', { n: p.pass })}</span><span>${t('simulated 96 quarter-hours:')} <b class="${p.quarter_hours_outside ? 'bad' : 'ok'}">${t('{n} outside', { n: p.quarter_hours_outside })}</b> → <span class="srv">${esc(p.action)}</span></span></li>`).join('')}</ol>` : ''}
  <div class="sub-h">${t('Power at the connection point')}</div>${power}
  ${by.battery ? `<p class="mu small">${t('Battery: {kwh} kWh charged over the day. It follows a fixed rule ({rule}), not an optimisation.', { kwh: fix(by.battery.summary.battery_cycled_kwh, 1), rule: t(ev ? 'fill at night, supply the charger' : 'store output above 60 % of the rating, empty in the evening') })}</p>` : ''}
  <div class="plain"><span class="eyebrow">${t('Why this differs from the worst-case check')}</span><p><span class="srv">${esc(d.why)}</span> (${esc(d.date)}): ${t('demand peaks at {peak}, which is {pct} % of the {sum} all households would draw if their individual peaks fell together', { peak: `<span class="num">${kw(d.peak_demand_kw)}</span>`, pct: Math.round(d.coincidence * 100), sum: kw(d.sum_of_rated_demand_kw) })}${d.demand_scale !== 1 ? ' ' + t('(with demand × {s})', { s: dec(d.demand_scale) }) : ''}. ${t('The worst-case check assumes 70 to 90 %.')} ${ev ? t('The charger delivers {kwh} kWh from {start}, placed on the demand peak as the unfavourable timing.', { kwh: dec(D.ev.energy_kwh), start: D.ev.start }) : ''}${D.existing ? ' ' + t(D.existing > 1 ? '{n} requests approved earlier are included.' : '{n} request approved earlier is included.', { n: D.existing }) : ''}</p></div>
  <details class="skipped"><summary>${t('Assumptions of the day simulation · {n} power flows', { n: D.power_flows })}</summary>${srvNote()}${D.assumptions.map((a) => `<div class="srv">${esc(a)}</div>`).join('')}</details>`;
}
const dayLoading = () => `<div class="loading"><i></i><p>${t('Simulating the day: 96 quarter-hours per scenario, and the control loop repeats the day until nothing is outside a limit.')}</p></div>`;
function evidenceTab({ req, run, key }) {
  const tp = S.topo, L = limits(), proc = procOf(req);
  const scen = tp.profile.scenarios.map((s) => `<li><b>${s.id === 'high_demand' ? t('High load') : s.id === 'high_generation' ? t('High solar') : esc(t(s.label || s.id))}:</b> <span class="srv">${esc(s.description)}</span></li>`).join('');
  return `${srvNote()}<div class="tblock">
   <span>${t('Network')}</span><span class="srv">${esc(tp.name)}</span>
   <span>${t('Source')}</span><span>${esc(tp.source)}</span>
   <span>${t('Model')}</span><span class="num">${esc(tp.model_hash.slice(0, 12))}</span>
   <span>${t('Study')}</span><span class="num">${esc(run.hash)}</span>
   <span>${t('Solver')}</span><span>${t('pandapower {v} · Newton-Raphson · balanced three-phase', { v: esc(S.batch.meta.pandapower) })}</span>
   <span>${t('Limits')}</span><span class="num">${t('{lo}–{hi} p.u. · cables ≤ {line} % · transformer ≤ {trafo} %', { lo: fix(L.min_voltage_pu, 2), hi: fix(L.max_voltage_pu, 2), line: dec(L.max_line_loading_percent), trafo: dec(L.max_transformer_loading_percent) })}</span>
   <span>${t('Process')}</span><span>${esc(proc.text)}</span></div>
  <p class="foot srv">${esc(tp.profile.limits_note)}</p>
  <div class="sub-h">${t('Operating cases')}</div><ul class="plainlist">${scen}<li>${t('Each case is run at {list} household load.', { list: caseKeys().filter((k) => scenOf(k) === 'last').map((k) => Math.round(loadOf(k) * 100) + ' %').join(', ') })}</li></ul>
  <div class="sub-h">${t('Covered in the Rules tab')}</div><ul class="plainlist"><li>${t('Voltage and unbalance with the device on a single phase.')}</li><li>${t('Short-circuit current and fuse checks, with assumed fuse sizes.')}</li><li>${t('The 3 % voltage change rule for generators (VDE-AR-N 4105).')}</li></ul>
  <div class="sub-h">${t('Not covered')}</div><ul class="plainlist"><li>${t('Harmonics and flicker.')}</li><li>${t('Cable and transformer loading under unbalanced load.')}</li><li>${t('Protection selectivity and real fuse data from the grid operator.')}</li><li>${t('Thermal behaviour over time: cables and the transformer are checked against fixed ratings only.')}</li><li>${t('Requests checked “Each alone” ignore one another. “Arrival order” adds every approved request on the same feeder before the next is checked.')}</li><li>${t('This is an educational model, not a grid operator’s assessment.')}</li></ul>`;
}
function rightCapacity() {
  const h = S.hosting[S.net];
  if (!h) return `<div class="loading"><i></i><p>${t('Loading…')}</p></div>`;
  if (!S.capSel) return `<div class="head"><div class="eyebrow">${t('Hosting capacity')}</div><h2>${t('How much more can each home connect?')}</h2></div>
    <p>${t('For every home this is the largest single new device that still fits in every tested case, with nothing else added. Pick a home on the map or in the list.')}</p>
    <div class="legend-col">${CAP_CLASSES[S.capKind].names.map((n, i) => `<span><span class="g ${['bad', 'check', 'ok'][i]}">${['▲', '◆', '●'][i]}</span>${t(n)}</span>`).join('')}</div>
    <div class="sub-h">${t('Method')}</div><p class="mu">${t('Bisection in 1 kW steps up to {cap} kW on the case that binds first for each device type. The result is then confirmed with the full set of {n} studies, so every value shown is a verified one.', { cap: dec(h.cap_kw), n: caseKeys().length })}</p>`;
  const b = IDX.byId.get(S.capSel), ev = h.ev[S.capSel], pv = h.pv[S.capSel], cap = h.cap_kw;
  const evC = capClass(ev, 'ev'), pvC = capClass(pv, 'pv');
  const meaning = t(ev < 11 ? 'A standard 11 kW wallbox does not fit here without a measure, such as dimming under §14a or a stronger cable.'
    : ev < 22 ? 'An 11 kW wallbox fits. A 22 kW wallbox does not.' : 'Even a 22 kW wallbox fits here on its own.');
  return `<div class="head"><div class="eyebrow">${t('Hosting capacity')} · ${esc(where(S.capSel))}</div><h2>${esc(busName(S.capSel))}</h2></div>
  <div class="tiles two">
   <div class="tile"><span class="tl">${t('EV charging')}</span><span class="tv ${evC.tone}"><span class="g">${evC.glyph}</span><span class="num" data-k="cev" data-v="${ev}" data-d="0">${ev}</span><small>kW${ev >= cap ? '+' : ''}</small></span></div>
   <div class="tile"><span class="tl">${t('Solar')}</span><span class="tv ${pvC.tone}"><span class="g">${pvC.glyph}</span><span class="num" data-k="cpv" data-v="${pv}" data-d="0">${pv}</span><small>kW${pv >= cap ? '+' : ''}</small></span></div></div>
  <p class="lead">${meaning}</p>
  <div class="kv"><span>${t('Peak load today')}</span><span class="num">${kw(b.load_kw)}</span><span>${t('Existing solar')}</span><span class="num">${b.pv_kw ? kw(b.pv_kw) : t('none')}</span></div>
  <div class="sub-h">${t('Check a request here')}</div>
  <div class="actions"><button class="btn" data-act="quick" data-v="ev:11">${t('{p} kW wallbox', { p: 11 })}</button><button class="btn" data-act="quick" data-v="ev:22">${t('{p} kW wallbox', { p: 22 })}</button><button class="btn" data-act="quick" data-v="pv:10">${t('{p} kW solar', { p: 10 })}</button></div>
  <p class="foot">${t('Runs the full connection check and adds it to the request list.')}</p>`;
}
function rightGrid() {
  const tp = S.topo;
  return `<div class="head"><div class="eyebrow">${t('Data source')}</div><h2 class="srv">${esc(tp.name)}</h2></div>
  ${srvNote()}<p class="srv">${esc(tp.description)}</p>
  <div class="tblock"><span>${t('Source')}</span><span>${tp.source_url ? `<a href="${esc(tp.source_url)}" target="_blank" rel="noopener">${esc(tp.source)}</a>` : esc(tp.source)}</span><span>${t('Licence')}</span><span>${esc(tp.license)}</span><span>${t('Layout')}</span><span class="srv">${esc(tp.layout)}</span><span>${t('Model hash')}</span><span class="num">${esc(tp.model_hash.slice(0, 16))}</span></div>
  <div class="sub-h">${t('What was changed on import')}</div>
  <div class="scroll srv"><table class="tbl wrap"><thead><tr><th>${tc('Check', 'column')}</th><th>${t('Found')}</th><th>${t('Action')}</th></tr></thead><tbody>
  ${tp.data_report.map((r) => `<tr><td>${esc(r.check)}</td><td>${esc(r.found)}</td><td>${esc(r.action)}</td></tr>`).join('')}</tbody></table></div>
  ${S.net.startsWith('upload_') ? `<div class="actions"><a class="btn" href="/api/networks/imported/${S.net}/exchange">Normalized model</a><a class="btn" href="/api/networks/imported/${S.net}/exchange?format=receipt">Conversion receipt</a></div>` : ''}
  <div class="sub-h">${t('Validation')}</div>
  <p class="mu">${t('The same six checks and four standard requests on three networks: is power conserved, does a second algorithm agree, does an independent calculation agree?')}</p>
  <div class="actions"><button class="btn" data-act="validation">${t('Open the validation table')}</button></div>
  <div class="sub-h">${t('Download')}</div>
  <div class="actions"><a class="btn" href="/api/networks/${S.net}/topology" download="gridform-${S.net}-topology.json">${t('Network data (JSON)')}</a><a class="btn" href="/api/networks/${S.net}/hosting" download="gridform-${S.net}-hosting.json">${t('Hosting capacity (JSON)')}</a></div>`;
}

/* ---------- stage: case controls, legend, scene paint ---------- */
function renderStage() {
  renderLayers(); renderInspector();
  if (!S.topo) { $('stage-top').innerHTML = ''; $('legend').innerHTML = ''; return; }
  const top = $('stage-top'), leg = $('legend');
  if (S.mode === 'learn') {
    top.innerHTML = '';
    leg.innerHTML = S.learn.chapter === 'try' && tryRun()
      ? `<span><i class="ln" style="background:${TONE.ok}"></i>${t('cable, brighter = more current')}</span><span><i class="sq" style="border-color:${TONE.bad}"></i>${t('roof: voltage outside limit')}</span><span><i class="ln" style="background:${TONE.check};width:3px;height:12px"></i>${t('the device you added')}</span>`
      : `<span><i class="ln" style="background:${TONE.ok}"></i>${t('highlighted for the term you opened')}</span><span class="mu">${t('open a term under “Words you need” to see it here')}</span>`;
    return;
  }
  if (reqView() && S.batch && current()?.key) {
    const { key } = current(), loads = [...new Set(caseKeys().map(loadOf))];
    const sb = (v, l) => `<button data-act="scen" data-v="${v}" aria-pressed="${S.scen === v}">${l}</button>`;
    const lb = (v) => `<button data-act="load" data-v="${v}" aria-pressed="${loadOf(key) === v && S.scen !== 'auto'}" ${S.scen === 'auto' ? `data-auto="${loadOf(key) === v}"` : ''}>${Math.round(v * 100)} %</button>`;
    top.innerHTML = `<div class="seg" role="group" aria-label="${esc(t('Operating case'))}">${sb('auto', t('Worst case'))}${sb('last', t('High load'))}${sb('pv', t('High solar'))}</div>
      <div class="seg" role="group" aria-label="${esc(t('Household load'))}">${loads.map(lb).join('')}</div>`;
    leg.innerHTML = gridLegend() + `<span><i class="ln" style="background:${TONE.check};width:3px;height:12px"></i>${t('request')}</span>`;
  } else if (S.mode === 'project') {
    top.innerHTML = Project.stageTop();
    leg.innerHTML = S.scene ? gridLegend() : t('Connection points · select a home');
  } else if (Plan.isMode(S.mode)) {
    top.innerHTML = '';
    leg.innerHTML = `<span>${ICON.tick(TONE.ok)}${t('teal tick: decided or in the plan')}</span><span>${ICON.tri(TONE.bad)}${t('coral triangle: no option, or the plan does not hold')}</span><span>${ICON.ring(TONE.check)}${t('amber ring: still open')}</span><span>${ICON.cross(TONE.muted)}${t('grey cross: rejected')}</span>
      <span>${ICON.cable()}${t('new cable')}</span><span>${ICON.station()}${t('larger box = larger transformer')}</span>`;
  } else if (S.mode === 'capacity') {
    top.innerHTML = '';
    leg.innerHTML = CAP_CLASSES[S.capKind].names.map((n, i) => `<span><span class="g ${['bad', 'check', 'ok'][i]}">${['▲', '◆', '●'][i]}</span>${t(n)}</span>`).join('') + `<span class="mu">${t('pillar height = capacity')}</span>`;
  } else {
    top.innerHTML = '';
    leg.innerHTML = `<span><i class="ln" style="background:${TONE.ok}"></i>${t('selected feeder')}</span><span><i class="sq" style="background:${TONE.ok};border-color:${TONE.ok}"></i>${t('home with existing solar')}</span><span class="mu">${t('buildings drawn larger than real')}</span>`;
  }
}
const gridLegend = () => `<span><i class="ln" style="background:${TONE.ok}"></i>${t('cable, brighter = more current')}</span><span><i class="ln" style="background:${TONE.check}"></i>${t('above 80 %')}</span><span><i class="ln" style="background:${TONE.bad}"></i>${t('overloaded')}</span><span><i class="sq" style="border-color:${TONE.bad}"></i>${t('roof: voltage outside limit')}</span>`;
const mix = (a, b, t) => { const c = (x, s) => (x >> s) & 255; const m = (s) => Math.round(c(a, s) + (c(b, s) - c(a, s)) * t) << s; return m(16) | m(8) | m(0); };
const HEX = { ok: 0x3DE0BE, check: 0xF5B454, bad: 0xFF7A6B, dimRoof: 0x3a474c, dimCable: 0x1c2a2d };
function paintScene() {
  if (!S.scene || !S.topo) return;
  const T = S.topo, L = S.batch && limits();
  if (S.mode === 'learn') return paintLearn();
  if (reqView() && S.batch && current()?.key) {
    const { req, prop, key, bind } = current();
    const { cables, roof, labels } = gridLook(prop, L, scenOf(key) === 'pv', req.bus);
    // the verdict next to the problem: value / limit · margin at the limiting cable or bus
    const bl = bindLabel(bind), lb = labels.filter((o) => o.bus !== bl.bus);
    lb.push(bl);
    // in a project the request is calculated on the project's repairs, so the map draws them
    paint({ cables, roof, labels: lb, beacon: req.bus, selected: req.bus, ...measureObjects(Project.requestOpen() ? req.measures || [] : Decisions.get(S.sel)?.measures || []) });
  } else if (S.mode === 'project') {
    paintProject();
  } else if (Plan.isMode(S.mode)) {
    paintPlan();
  } else if (S.mode === 'capacity' && S.hosting[S.net]) {
    const h = S.hosting[S.net][S.capKind], roof = new Map(), pillar = new Map();
    for (const [bus, v] of Object.entries(h)) { const c = capClass(v); roof.set(bus, parseInt(c.color.slice(1), 16)); pillar.set(bus, { h: 6 + v * 2.2, color: parseInt(c.color.slice(1), 16) }); }
    const labels = capItems().slice(0, 3).map((it) => ({ bus: it.bus, tone: capClass(it.v).tone === 'bad' ? 'bad' : '', html: `<em>${esc(busName(it.bus))}</em>${dec(it.v)} kW` }));
    if (S.capSel && !labels.some((l) => l.bus === S.capSel)) labels.push({ bus: S.capSel, tone: 'sel', html: `<em>${esc(busName(S.capSel))}</em>${dec(h[S.capSel])} kW` });
    paint({ cables: T.lines.map(() => ({ color: HEX.dimCable, speed: 0, dir: 1 })), roof, pillar, labels, selected: S.capSel });
  } else {
    const roof = new Map(IDX.homes.filter((h) => hasPv(h.id)).map((h) => [h.id, HEX.ok]));
    const cables = T.lines.map((l) => ({ color: S.feeder == null ? 0x2c6a60 : l.feeder === S.feeder ? HEX.ok : HEX.dimCable, speed: 0, dir: 1 }));
    const labels = T.feeders.filter((f) => f.homes > 0).map((f) => {
      const far = IDX.homes.filter((h) => h.feeder === f.id).sort((a, b) => b.dist_m - a.dist_m)[0];
      return far && (S.feeder == null || S.feeder === f.id) ? { bus: far.id, tone: S.feeder === f.id ? 'sel' : '', html: `<em>F${f.id}</em>${esc(t('{n} homes', { n: f.homes }))}` } : null;
    }).filter(Boolean);
    paint({ cables, roof, labels, selected: S.house });
  }
}

// One case on the map: cables by loading, a red roof where the voltage is outside its limit, labels at the worst
// homes and overloaded cables. With req, that home is marked as the request and labelled first.
function gridLook(prop, L, pv, req = null) {
  const T = S.topo;
  const cables = T.lines.map((l, i) => {
    const x = prop.L[i], a = prop.V[IDX.bus.get(l.from)], b = prop.V[IDX.bus.get(l.to)];
    const color = outside(prop, 'L', i, L) ? HEX.bad : x > 0.8 * L.max_line_loading_percent ? HEX.check : mix(0x1f4f47, 0x3DE0BE, Math.min(1, x / 55));
    return { color, speed: x < 0.5 ? 0 : 10 + x * 0.9, dir: a >= b ? 1 : -1 };
  });
  const roof = new Map(), out = [];
  IDX.homes.forEach((h) => {
    const v = prop.V[IDX.bus.get(h.id)];
    if (outside(prop, 'V', IDX.bus.get(h.id), L)) { roof.set(h.id, HEX.bad); out.push({ id: h.id, d: Math.max(L.min_voltage_pu - v, v - L.max_voltage_pu) }); }
    else if (pv && hasPv(h.id)) roof.set(h.id, HEX.ok);
  });
  const labels = [];
  if (req) {
    if (!roof.has(req)) roof.set(req, HEX.check);
    labels.push({ bus: req, tone: 'rq', html: `<em>${esc(busName(req))}</em>${puMap(prop.V[IDX.bus.get(req)])}` });
  }
  out.sort((a, b) => b.d - a.d).filter((o) => o.id !== req).slice(0, 3)
    .forEach((o) => labels.push({ bus: o.id, tone: 'bad', html: `<em>${esc(busName(o.id))}</em>${puMap(prop.V[IDX.bus.get(o.id)])}` }));
  T.lines.map((l, i) => ({ l, i, x: prop.L[i] })).filter((o) => outside(prop, 'L', o.i, L)).sort((a, b) => b.x - a.x).slice(0, 2)
    .forEach((o) => labels.push({ bus: farEnd(o.l), tone: 'bad', html: `<em>${esc(t('Cable {n} overloaded', { n: o.l.id.replace('line_', '') }))}</em>${pct(o.x)}` }));
  return { cables, roof, labels };
}
// A project step on the map: the worst case of its grid-health result (or of the previewed option), with the
// step's grid measures; a dim grid while the result loads.
function paintProject() {
  const st = Project.sceneState(), T = S.topo, objs = measureObjects(st?.measures || []);
  const keys = st?.cases ? Object.keys(st.cases) : [];
  if (!keys.length) return paint({ cables: T.lines.map(() => ({ color: HEX.dimCable, speed: 0, dir: 1 })), roof: new Map(), labels: [], selected: S.house, ...objs });
  const L = T.profile.limits, key = keys.reduce((a, k) => (binding(st.cases[k], L).norm < binding(st.cases[a], L).norm ? k : a));
  const prop = st.cases[key], bind = binding(prop, L), { cables, roof, labels } = gridLook(prop, L, scenOf(key) === 'pv');
  const bl = bindLabel(bind), lb = labels.filter((o) => o.bus !== bl.bus);
  lb.push(bl);
  if (st.highlight) highlightLook(st.highlight, cables, roof, lb);
  paint({ cables, roof, labels: lb, selected: S.house, ...objs });
}
// A problem or a plan picked in the project panel: its cable in the overload colour with a bright pulse, and the homes
// of the requests it concerns with an amber roof and a label (their request, or the power they get).
function highlightLook(hl, cables, roof, labels) {
  const lines = new Set(hl.lines);
  S.topo.lines.forEach((l, i) => { if (lines.has(l.id)) cables[i] = { ...cables[i], color: HEX.bad, pulse: 0xffffff, speed: Math.max(cables[i].speed, 40) }; });
  hl.homes.forEach((o) => {
    roof.set(o.bus, HEX.check);
    const lab = { bus: o.bus, tone: 'rq', html: `<em>${esc(busName(o.bus))}</em>${esc(o.text)}` }, k = labels.findIndex((x) => x.bus === o.bus);
    if (k >= 0) labels[k] = lab; else labels.push(lab);
  });
}
const farEnd = (l) => (IDX.byId.get(l.to).dist_m > IDX.byId.get(l.from).dist_m ? l.to : l.from);
// "112 % / 100 % · −12 pp" at a cable or the transformer, "0.889 / 0.900 p.u. · −1.1 pp" at a bus.
function bindLabel(bd) {
  const v = bd.kind.startsWith('v'), name = elementName(bd);
  const bus = v ? S.topo.buses[bd.i].id : bd.kind === 'line' ? farEnd(S.topo.lines[bd.i]) : S.topo.station.lv_bus;
  const near = Project.isMode(S.mode);   // in a project: 4 decimals p.u. and 1 decimal %, as its lists
  const value = v ? `${puMap(bd.value)} / ${fix(bd.limit, near ? 4 : 3)} p.u.` : `${fix(bd.value, near ? 1 : 0)} % / ${fix(bd.limit, 0)} %`;
  return { bus, tone: `bind ${bd.margin < 0 ? 'bad' : 'ok'}`, html: `<em>${esc(name)}</em>${value} · ${signed(bd.margin, v ? (near ? 2 : 1) : near ? 1 : 0)} ${t('pp')}` };
}
// The tone of a request's charger: its decision, or else its verdict.
function decisionTone(id) {
  const d = Decisions.get(id);
  if (d) return d.key === 'reject' ? 'muted' : 'ok';
  const tn = toneOf(id); return tn === 'muted' ? 'check' : tn;
}
// Cables a parallel cable runs along: from its start (the station, or from_bus) to to_bus.
function cableLines(m) {
  const path = IDX.path(m.to_bus), start = m.from_bus ? path.findIndex((b) => b.id === m.from_bus) + 1 : 0;
  return path.slice(start).map((b) => S.topo.lines[IDX.lineOf.get(`${b.parent}>${b.id}`)]?.id).filter(Boolean);
}
// Grid measures as scene objects: new parallel cables and a larger transformer.
function measureObjects(ms) {
  const lines = new Set(), sizes = ms.filter((m) => m.kind === 'transformer_size').map((m) => m.sn_kva);
  ms.filter((m) => m.kind === 'parallel_cable').forEach((m) => cableLines(m).forEach((id) => lines.add(id)));
  return { newCables: [...lines], station: { kva: sizes.length ? Math.max(...sizes) : S.topo.station.sn_kva, upgraded: sizes.length > 0 } };
}
// Plan and Report: the state of one request as [tone, glyph, word, marker shape]. Never colour alone.
function planLook(st, r) {
  return {
    ok: () => ['ok', r.decided ? '✓' : '●', r.decided ? t('Decided') : st.planned ? t('In the plan') : t('Decided'), 'tick'],
    bad: () => ['bad', '▲', t('Plan does not hold'), 'tri'],
    open: () => (st.planned ? ['bad', '▲', t('No option'), 'tri'] : ['check', '○', t('Still open'), 'ring']),
    rejected: () => ['muted', '✕', t('Rejected'), 'cross'],
  }[r.state]();
}

/* ---------- devices, layers and the house inspector on the 3D view ---------- */
const LAYERS = [
  { k: 'pv', name: N_('Solar'), note: N_('Blue panels on the roof. A coloured frame marks a requested system; the frame colour is its status.') },
  { k: 'ev', name: N_('Chargers'), note: N_('Post beside the home. Grey light: existing charger. Coloured light: requested charger, light colour = status.') },
  { k: 'hp', name: N_('Heat pumps'), note: N_('Light box with a fan behind the home.') },
  { k: 'bat', name: N_('Batteries'), note: N_('Small blue block beside the home.') },
  { k: 'plan', name: N_('Plan measures'), note: N_('New cables (light line), a larger transformer, and a marker above each request.') },
  { k: 'names', name: N_('House names'), note: N_('A name above every home.') },
];
const LAYER_KEY = 'gridform.layers';
function loadLayers() {
  const on = Object.fromEntries(LAYERS.map((l) => [l.k, l.k !== 'names']));
  try { const x = JSON.parse(localStorage.getItem(LAYER_KEY)); if (x && typeof x === 'object') LAYERS.forEach((l) => { if (typeof x[l.k] === 'boolean') on[l.k] = x[l.k]; }); } catch { /* private mode: defaults */ }
  return on;
}
function saveLayers() { try { localStorage.setItem(LAYER_KEY, JSON.stringify(S.layers)); } catch { /* not stored */ } }
S.layers = loadLayers(); S.house = null;

// Existing devices at a home: the topology's `devices` when the server sends them, else the solar known from pv_kw.
const DEV_KIND = { pv: 'pv', ev: 'ev', heat_pump: 'hp', battery: 'bat' };
const DEV_TEXT = { pv: N_('solar {p} kW'), ev: N_('EV charger {p} kW'), hp: N_('heat pump {p} kW'), bat: N_('battery {p} kW') };
function existingAt(bus) {
  const b = IDX?.byId.get(bus); if (!b) return [];
  if (!Array.isArray(b.devices)) return b.pv_kw > 0 ? [{ kind: 'pv', p: +b.pv_kw }] : [];
  const sum = new Map();
  b.devices.filter((d) => DEV_KIND[d.kind]).forEach((d) => {
    const k = DEV_KIND[d.kind], o = sum.get(k) || { kind: k, p: 0, e: null };
    o.p += +d.p_kw || 0; if (d.e_kwh != null) o.e = (o.e || 0) + +d.e_kwh; sum.set(k, o);
  });
  return [...sum.values()].map((o) => ({ ...o, p: +o.p.toFixed(1), e: o.e == null ? null : +o.e.toFixed(1) }));
}
const hasPv = (bus) => existingAt(bus).some((d) => d.kind === 'pv');
const devText = (d) => (d.kind === 'bat' && d.e ? t('battery {p} kW · {e} kWh', { p: dec(d.p), e: dec(d.e) }) : t(DEV_TEXT[d.kind], { p: dec(d.p) }));
const requestsAt = (bus) => S.mode === 'project' ? Project.mapRequests().filter(r => r.bus === bus) : (S.batch && !Project.isMode(S.mode) ? S.batch.order.filter((id) => S.batch.variants[id].bus === bus).map((id) => ({ id, ...S.batch.variants[id] })) : []);
const reqShort = (r) => t(r.kind === 'ev' ? '{p} kW EV request' : '{p} kW solar request', { p: dec(+r.p) });
// "Home 24 · 22 kW EV request · solar 9.9 kW"
const identity = (bus) => [busName(bus), ...requestsAt(bus).map(reqShort), ...existingAt(bus).map(devText)].join(' · ');

// Each request with its status on the 3D view: Plan and Report take the plan's state, the other steps the
// decision or else the verdict. A marker shape only where something was decided or planned.
function requestStates() {
  if (Project.isMode(S.mode)) return Project.mapRequests();
  if (Plan.isMode(S.mode)) {
    const st = Plan.sceneState();
    return st.requests.map((r) => { const [tone, glyph, word, shape] = planLook(st, r); return { id: r.id, bus: r.bus, kind: r.kind, tone, glyph, word, shape }; });
  }
  if (!S.batch) return [];
  return S.batch.order.map((id) => {
    const r = S.batch.variants[id], d = Decisions.get(id), [, glyph, word] = Decisions.status(id);
    return { id, bus: r.bus, kind: r.kind, tone: decisionTone(id), glyph, word, shape: d ? (d.key === 'reject' ? 'cross' : 'tick') : null };
  });
}
const selectedHome = () => {
  const sel = S.house || (reqView() && S.batch && S.sel ? S.batch.variants[S.sel]?.bus : null);
  return sel && IDX?.byId.get(sel)?.kind === 'home' ? sel : null;
};
// Every scene paint goes through here: adds the devices, the markers and the names the layers ask for.
function paint(p) {
  const L = S.layers, reqs = requestStates(), d = { pv: [], ev: [], hp: [], bat: [] }, seen = new Set();
  const add = (kind, bus, tone) => { const k = `${kind}|${bus}`; if (d[kind] && !seen.has(k)) { seen.add(k); d[kind].push({ bus, tone }); } };
  reqs.forEach((r) => add(r.kind, r.bus, r.tone));   // a request's frame wins over an existing panel
  IDX.homes.forEach((h) => existingAt(h.id).forEach((x) => add(x.kind, h.id)));
  if (!L.pv) d.pv = [];
  if (!L.ev) d.ev = [];
  if (!L.hp) d.hp = [];
  if (!L.bat) d.bat = [];
  // one marker per home, the worst state of its requests wins (the inspector lists them all)
  const WORST = { tri: 4, ring: 3, cross: 2, tick: 1 }, worst = new Map();
  if (L.plan) reqs.filter((r) => r.shape).forEach((r) => { if (!worst.has(r.bus) || WORST[r.shape] > WORST[worst.get(r.bus).shape]) worst.set(r.bus, r); });
  const markers = [...worst.values()].map((r) => ({ bus: r.bus, shape: r.shape, tone: r.tone }));
  // One label per home: the selected home keeps the label the step gives it (value / limit · margin, a request tag);
  // the device summary is only added when the home has no label and the inspector, which lists it, is closed.
  const sel = selectedHome();
  const labels = (p.labels || []).map((o) => ({ ...o, prio: o.bus === sel ? 3 : /\bbind\b/.test(o.tone || '') ? 2 : 1 }));
  if (sel && !S.house && !labels.some((o) => o.bus === sel)) labels.push({ bus: sel, tone: 'id', prio: 3, html: esc(identity(sel)) });
  if (L.names) IDX.homes.forEach((h) => { if (!labels.some((o) => o.bus === h.id)) labels.push({ bus: h.id, tone: 'nm', prio: 0, html: esc(busName(h.id)) }); });
  S.scene.paint({ ...p, ...(L.plan ? {} : { newCables: [], station: null }), labels, devices: d, markers });
}

// Small symbols for the layers panel and the legend: shape and colour together.
const SVG = (w, h, body) => `<svg class="ic" viewBox="0 0 ${w} ${h}" width="${w}" height="${h}" aria-hidden="true">${body}</svg>`;
const ICON = {
  pv: (rim) => SVG(18, 14, `${rim ? `<rect x="1" y="1" width="16" height="12" rx="1" fill="none" stroke="${rim}" stroke-width="2"/>` : ''}<rect x="3.5" y="3.5" width="11" height="7" fill="#1d3f8f"/><path d="M7.2 3.5v7M10.8 3.5v7M3.5 7h11" stroke="#4d72c9" stroke-width=".8"/>`),
  ev: (led) => SVG(12, 16, `<rect x="3" y="5" width="6" height="10" fill="#55666b"/><rect x="2" y="1" width="8" height="4" fill="${led || '#c9d3d5'}"/>`),
  hp: () => SVG(16, 14, '<rect x="1" y="2" width="14" height="11" fill="#b9c6ca"/><circle cx="8" cy="7.5" r="3.4" fill="#2a3438"/>'),
  bat: () => SVG(12, 16, '<rect x="2" y="3" width="8" height="12" fill="#8FB4FF"/><rect x="4.5" y="1" width="3" height="2" fill="#8FB4FF"/>'),
  tick: (c) => SVG(14, 14, `<path d="M2 7.5l3.5 3.5L12 3" fill="none" stroke="${c}" stroke-width="2.4"/>`),
  tri: (c) => SVG(14, 14, `<path d="M7 1.5l6 11H1z" fill="${c}"/>`),
  ring: (c) => SVG(14, 14, `<circle cx="7" cy="7" r="4.6" fill="none" stroke="${c}" stroke-width="2.2"/>`),
  cross: (c) => SVG(14, 14, `<path d="M2.5 2.5l9 9M11.5 2.5l-9 9" stroke="${c}" stroke-width="2.4"/>`),
  cable: () => SVG(18, 14, '<path d="M1 7h16" stroke="#9ff7e6" stroke-width="2.4"/>'),
  station: () => SVG(16, 14, `<rect x="2" y="4" width="12" height="9" fill="#33403f"/><rect x="1.5" y="2.5" width="13" height="2" fill="${TONE.check}"/>`),
};
const layerIcons = (k) => ({
  pv: ICON.pv() + ICON.pv(TONE.check), ev: ICON.ev() + ICON.ev(TONE.ok), hp: ICON.hp(), bat: ICON.bat(),
  plan: ICON.cable() + ICON.station() + ICON.tick(TONE.ok), names: '<span class="ic nm" aria-hidden="true">Aa</span>',
}[k]);
function renderLayers() {
  const el = $('layers'); if (!el) return;
  el.hidden = !S.topo || S.mode === 'learn' || !S.scene; if (el.hidden) return;
  const open = el.open;
  const none = { hp: S.topo.buses.every((b) => !b.devices?.some((d) => d.kind === 'heat_pump')), bat: S.topo.buses.every((b) => !b.devices?.some((d) => d.kind === 'battery')) };
  el.innerHTML = `<summary>${t('Layers')}</summary><div class="lay-body"><fieldset><legend>${t('Show on the 3D view')}</legend>
    ${LAYERS.map((l) => `<label class="lay"><input type="checkbox" data-layer="${l.k}" ${S.layers[l.k] ? 'checked' : ''}><span class="lay-ic">${layerIcons(l.k)}</span><span><b>${t(l.name)}</b><small>${t(l.note)}${none[l.k] ? ` ${t('None in this network’s data.')}` : ''}</small></span></label>`).join('')}
    </fieldset>
    <p class="lay-key"><b>${t('Status colours')}</b><span><span class="g ok">●</span>${t('fits')}</span><span><span class="g check">◆</span>${t('check')}</span><span><span class="g bad">▲</span>${t('does not fit')}</span><span>${ICON.tick(TONE.ok)}${t('decided or in the plan')}</span></p></div>`;
  el.open = open;
}
function renderInspector() {
  const el = $('inspector'); if (!el) return;
  const b = S.house && IDX?.byId.get(S.house);
  el.hidden = !b || S.mode === 'learn'; if (el.hidden) { el.innerHTML = ''; return; }
  const ex = existingAt(b.id), reqs = requestsAt(b.id), states = new Map(requestStates().map((r) => [r.id, r]));
  const devRow = (d) => `<li><span class="lay-ic">${ICON[d.kind]()}</span><span>${esc(devText(d))}</span><span class="mu">${t('existing')}</span></li>`;
  const reqRow = (r) => {
    if (S.mode === 'project') {
      const icon = r.kind === 'ev' ? ICON.ev(TONE[r.tone] || TONE.check) : ICON.pv(TONE[r.tone] || TONE.check);
      return `<li><span class="lay-ic">${icon}</span><span>${esc(reqShort(r))} · <span class="num">${esc(r.id)}</span></span><span class="mu">${esc(r.word)}</span></li>`;
    }
    const v = VERDICT[r.rob] || VERDICT.indeterminate, st = states.get(r.id), dc = Decisions.get(r.id);
    const icon = r.kind === 'ev' ? ICON.ev(TONE[st?.tone] || TONE.check) : ICON.pv(TONE[st?.tone] || TONE.check);
    return `<li><span class="lay-ic">${icon}</span><span>${esc(reqShort(r))} · <span class="num">${esc(r.id)}</span>
      <span class="insp-v ${v.tone === 'muted' ? 'mu' : v.tone}"><span class="g" aria-hidden="true">${v.glyph}</span>${t(v.short)}</span>
      ${dc || (st && Plan.isMode(S.mode)) ? `<span class="insp-d">${st?.shape ? ICON[st.shape](TONE[st.tone] || TONE.muted) : ''}${esc(Plan.isMode(S.mode) ? st?.word : Decisions.status(r.id)[2])}</span>` : ''}</span>
      <button class="lnk" data-act="insp-open" data-v="${esc(r.id)}">${t('Open')}</button></li>`;
  };
  const lim = [];
  const hc = S.hosting[S.net];
  if (hc?.ev?.[b.id] != null) lim.push(t('Largest new charger here: {p} kW', { p: dec(hc.ev[b.id]) }));
  if (hc?.pv?.[b.id] != null) lim.push(t('Largest new solar system here: {p} kW', { p: dec(hc.pv[b.id]) }));
  const cur = reqView() && S.batch && current();
  if (cur?.prop) lim.push(t('Voltage in the shown case: {v} p.u. (limits {a} to {b})', { v: puAt(cur.prop.V[IDX.bus.get(b.id)], limits().min_voltage_pu, limits().max_voltage_pu), a: fix(limits().min_voltage_pu, 2), b: fix(limits().max_voltage_pu, 2) }));
  el.innerHTML = `<div class="insp-h"><b data-insp-name>${esc(busName(b.id))}</b><button class="x" data-act="insp-close" aria-label="${esc(t('Close'))}" title="${esc(t('Close'))}">×</button></div>
    <p class="mu small">${esc(where(b.id))}</p>
    ${Project.canAddAt(b.id) ? `<button class="btn pri" data-act="pj-home-request" data-v="${esc(b.id)}">${t('Add connection here')}</button>` : ''}
    <h4>${t('Devices')}</h4>
    ${reqs.length > 1 ? `<p class="mu small">${t('{n} requests at this home', { n: reqs.length })}</p>` : ''}
    ${ex.length || reqs.length ? `<ul class="insp-l">${reqs.map(reqRow).join('')}${ex.map(devRow).join('')}</ul>` : `<p class="mu small">${t('No solar, charger, heat pump or battery recorded at this home.')}</p>`}
    <h4>${t('Limit at this home')}</h4>
    ${lim.length ? `<ul class="insp-n">${lim.map((x) => `<li>${esc(x)}</li>`).join('')}</ul>` : `<p class="mu small">${t('Not calculated yet. Open the Capacity map to see the largest charger or solar system this home can take.')}</p>`}`;
  el.dataset.bus = b.id;
  dockInspector();
}
// The inspector sits top right below the Layers button (bottom left on narrow stages). If it would cover the selected
// home it moves to the opposite side; if both sides cover it, the camera pans the home clear of the default side.
function dockInspector() {
  const el = $('inspector'); if (!el || el.hidden || !S.scene?.screenOf) return;
  const host = $('scene').getBoundingClientRect(), covers = () => {
    const at = S.scene.screenOf(el.dataset.bus), r = el.getBoundingClientRect(), g = 28;
    return !!at && at.x > r.left - host.left - g && at.x < r.right - host.left + g && at.y > r.top - host.top - g && at.y < r.bottom - host.top + g;
  };
  el.classList.toggle('narrow', innerWidth <= 980); el.classList.remove('flip');
  if (!covers()) return;
  el.classList.add('flip');
  if (!covers()) return;
  el.classList.remove('flip');
  const r = el.getBoundingClientRect();
  S.scene.reveal(el.dataset.bus, { l: r.left - host.left, r: r.right - host.left, t: r.top - host.top, b: r.bottom - host.top });
}
// Plan and Report: a click on a home with a request opens its row in the plan list.
function pickPlanRow(bus) {
  const r = Plan.sceneState().requests.find((x) => x.bus === bus); if (!r) return;
  const row = document.querySelector(`.pl-row[data-id="${CSS.escape(r.id)}"]`); if (!row) return;
  for (let d = row.closest('details'); d; d = d.parentElement?.closest('details')) d.open = true;
  document.querySelectorAll('.pl-row.picked').forEach((x) => x.classList.remove('picked'));
  row.classList.add('picked'); row.scrollIntoView({ block: 'nearest', behavior: reduced ? 'auto' : 'smooth' });
}

// Plan and Report: requests by state (roof, label with a glyph and a word) and the plan's grid measures.
function paintPlan() {
  const T = S.topo, st = Plan.sceneState(), roof = new Map(), labels = [];
  const many = st.requests.length > 8;
  st.requests.forEach((r) => {
    const [tone, g, word] = planLook(st, r);
    roof.set(r.bus, tone === 'muted' ? HEX.dimRoof : HEX[tone]);
    if (!many || tone === 'bad') labels.push({ bus: r.bus, tone: tone === 'bad' ? 'bad' : tone === 'ok' ? 'sel' : '', html: `<em>${esc(r.id)}</em><span aria-hidden="true">${g} </span>${esc(word)}` });
  });
  const objs = measureObjects(st.measures), on = new Set(objs.newCables);
  const cables = T.lines.map((l) => ({ color: on.has(l.id) ? 0x2c6a60 : HEX.dimCable, speed: 0, dir: 1 }));
  paint({ cables, roof, labels, selected: S.house, ...objs });
}

/* ---------- motion helpers ---------- */
function countUp(root, animate) {
  root.querySelectorAll('[data-k]').forEach((el) => {
    const k = el.dataset.k, to = +el.dataset.v, d = +el.dataset.d, from = S.prevNums[k];
    S.prevNums[k] = to;
    if (!animate || reduced || from === undefined || from === to) return;
    const t0 = performance.now(), ms = 320;
    const step = (now) => { const t = Math.min(1, (now - t0) / ms), e = 1 - Math.pow(1 - t, 3); el.textContent = fix(from + (to - from) * e, d); if (t < 1) requestAnimationFrame(step); };
    requestAnimationFrame(step);
  });
}
function toast(msg, tone = '') {
  const el = document.createElement('div'); el.className = `toast ${tone}`; el.setAttribute('role', 'status'); el.textContent = msg;
  $('toasts').appendChild(el);
  setTimeout(() => { el.classList.add('out'); setTimeout(() => el.remove(), 200); }, 4200);
}
// While busy, the running time is shown after two seconds, so a long calculation visibly keeps going.
let busyTimer = null;
const busy = (on, text = '') => {
  document.body.classList.toggle('busy', on); $('busytext').textContent = text;
  clearInterval(busyTimer); busyTimer = null;
  if (!on) return;
  const start = Date.now();
  busyTimer = setInterval(() => {
    const s = Math.round((Date.now() - start) / 1000);
    if (s >= 2) $('busytext').textContent = `${text} ${s} s`;
  }, 1000);
};

/* ---------- loading ---------- */
async function getJson(url, opt) {
  const r = await fetch(url, opt); let j = null;
  try { j = await r.json(); } catch { /* non-JSON error page */ }
  if (!r.ok) throw new Error((j && j.error && j.error.message) || t('The server answered {status}.', { status: r.status }));
  return j;
}
// The server runs one calculation at a time and answers 409 meanwhile; wait for it instead of failing.
async function patientJson(url, gen, opt) {
  for (let tries = 0; ; tries++) {
    try { return await getJson(url, opt); }
    catch (e) {
      if (!/calculation is running/i.test(e.message) || tries > 90 || gen !== S.gen) throw e;
      await new Promise((r) => setTimeout(r, 1000));
    }
  }
}
const hasSample = (net) => net in SAMPLE_FILE;
// sample: false loads the network without checking its sample requests (a project brings its own).
async function loadNetwork(net, { sample = true } = {}) {
  const gen = ++S.gen;
  S.net = net; S.topo = null; IDX = null; S.batch = null; S.sel = null; S.preview = null; S.fixes = {}; S.errors = []; S.rows = []; S.meta = {};
  S.capSel = null; S.feeder = null; S.house = null; S.prevNums = {}; S.enter = true; S.source = sample && hasSample(net) ? { type: 'sample' } : null;
  S.scene?.dispose(); $('scene').querySelector('.pj-map')?.remove(); S.scene = null; $('scene').classList.remove('no3d'); $('tip').hidden = true;
  busy(true, t('Loading the network…')); renderAll();
  try {
    const topo = await getJson(`/api/networks/${net}/topology`);
    if (gen !== S.gen) return;
    S.topo = topo; IDX = index(topo);
    let scene = null;
    try { scene = await createScene($('scene'), topo, { onPick, onHover, onResize: () => dockInspector() }); } catch {
      if (gen !== S.gen) return;
      $('scene').classList.add('no3d');
      drawNetworkMap($('scene'), topo, onPick);
    }
    if (gen !== S.gen) { scene?.dispose(); return; }
    S.scene = scene; renderAll();
    if (S.mode === 'capacity') ensureHosting();
    if (S.source) await runSource(gen);
  } catch (e) { if (gen === S.gen) toast(e.message, 'bad'); } finally { if (gen === S.gen) { busy(false); if (!S.batch) renderAll(); } }
}
// (Re)check the current request list: the sample, or the last uploaded file, in the chosen mode.
async function runSource(gen = S.gen) {
  const src = S.source, mode = S.cmode;
  if (!src) return;
  busy(true, t(CMODE[mode].busy));
  const t0 = performance.now();
  const res = src.type === 'sample'
    ? await patientJson(`/api/batch/sample?network=${S.net}&mode=${mode}`, gen)
    : await patientJson(`/api/batch?filename=${encodeURIComponent(src.file.name)}&network=${S.net}&mode=${mode}`, gen, { method: 'POST', body: src.file });
  if (gen !== S.gen || src !== S.source) return;
  adopt(res, { focus: true });
  const approved = mode === 'independent' ? '' : ' · ' + t('{n} approved and added to the grid', { n: res.summary.approved }) + (mode === 'auto' ? ', ' + t('{n} of them resolved by the tool', { n: res.summary.resolved }) : '');
  toast(t('{n} requests checked in {s} s', { n: res.summary.total, s: fix((performance.now() - t0) / 1000, 1) }) + approved + (res.errors.length ? ', ' + t(res.errors.length > 1 ? '{n} rows skipped' : '{n} row skipped', { n: res.errors.length }) : ''), res.errors.length ? 'check' : '');
}
function adopt(batch, { focus } = {}) {
  Form.adoptRows(batch);
  S.batch = batch; S.errors = batch.errors || []; S.preview = null; S.fixes = {}; S.day = {}; S.enter = true;
  const firstProblem = batch.order.find((id) => batch.variants[id].rob !== 'within_limits_all_samples');
  S.sel = firstProblem || batch.order[0];
  renderAll(true);
  if (focus && S.scene && S.sel) S.scene.focus(batch.variants[S.sel].bus, 900);
}
// A network without a shipped map is calculated on the server in the background (202 "computing"): ask again every
// 15 s while its Capacity view is open.
const HOSTING_POLL_MS = 15000;
async function ensureHosting() {
  const net = S.net, gen = S.gen;
  if (S.hosting[net] || S.hostingState[net] === 'loading' || S.hostingState[net] === 'computing') return;
  S.hostingState[net] = 'loading';
  try {
    const res = await patientJson(`/api/networks/${net}/hosting`, gen);
    if (res?.status === 'computing') {
      S.hostingState[net] = 'computing';
      setTimeout(() => { S.hostingState[net] = null; if (net === S.net && S.mode === 'capacity') ensureHosting(); }, HOSTING_POLL_MS);
    } else { S.hosting[net] = res; S.hostingState[net] = 'ok'; }
  } catch (e) { S.hostingState[net] = 'error'; if (net === S.net) toast(e.message, 'bad'); }
  if (net === S.net && S.topo && S.mode === 'capacity') { S.enter = true; renderLeft(); renderRight(true); renderStage(); paintScene(); }
}
const devices = (r) => (r.existing || []).map(({ id, ...d }) => d);   // approved earlier in the queue
async function loadFixes(id) {
  const store = S.fixes, batch = S.batch, gen = S.gen;   // results belong to this list only
  store[id] = 'loading';
  const r = batch.variants[id];
  try { store[id] = await patientJson('/api/fixes', gen, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ network_id: S.net, existing: devices(r), applied: r.measures || [], request: { kind: r.kind, bus_id: r.bus, p_kw: r.p }, assumption: batch.assumption || 'default' }) }); }
  catch (e) { store[id] = { error: e.message }; }
  if (S.batch === batch && S.sel === id && S.tab === 'fixes') renderRight(true);
}
async function loadDay(id) {
  const store = S.day, batch = S.batch, gen = S.gen, key = dayKey(), r = batch.variants[id], [kwh, kwp] = BATTERY[S.dayOpt.battery];
  store[key] = 'loading';
  try { store[key] = await patientJson('/api/timeseries', gen, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ network_id: S.net, existing: devices(r), measures: r.measures || [], request: { kind: r.kind, bus_id: r.bus, p_kw: r.p }, battery_kwh: kwh, battery_kw: kwp, demand_scale: S.dayOpt.scale, assumption: batch.assumption || 'default' }) }); }
  catch (e) { store[key] = { error: e.message }; }
  if (S.batch === batch && S.sel === id && S.tab === 'day' && dayKey() === key) renderRight(true);
}
async function openValidation(recompute) {
  const d = $('dlg');
  d.innerHTML = `<form method="dialog" class="dlg"><div class="eyebrow">${t('Validation across networks')}</div><h2 id="dlg-title">${t(recompute ? 'Calculating everything again…' : 'Loading…')}</h2><div class="loading"><i></i><p>${recompute ? t('Every check and every standard request is run again on all three networks. This takes about 40 seconds.') : ''}</p></div><div class="actions-row"><button class="btn" value="close">${t('Close')}</button></div></form>`;
  if (!d.open) d.showModal();
  let V;
  try { V = await patientJson('/api/validation' + (recompute ? '?recompute=true' : ''), S.gen); } catch (e) { d.querySelector('h2').textContent = e.message; return; }
  if (!d.open) return;
  S.validation = V;
  const N = V.networks, short = (n) => ({ simbench_rural3_v1: t('Rural village'), simbench_urban6_v1: t('Urban district'), five_house_v1: t('Training street') }[n.network] || n.name);
  const head = `<tr><th></th>${N.map((n) => `<th>${esc(short(n))}</th>`).join('')}</tr>`;
  const facts = [[N_('Connection points'), (n) => n.homes], [N_('Feeders'), (n) => n.feeders], [N_('Transformer'), (n) => n.transformer_kva + ' kVA'], [N_('Cable length'), (n) => fix(n.cable_m / 1000, 2) + ' km'],
    [N_('EV capacity per home (median)'), (n) => (n.capacity_kw.ev.median >= n.cap_kw ? '≥ ' : '') + dec(n.capacity_kw.ev.median) + ' kW'], [N_('Weakest home, EV'), (n) => (n.capacity_kw.ev.min >= n.cap_kw ? '≥ ' : '') + dec(n.capacity_kw.ev.min) + ' kW']];
  // values only for display: German decimal comma also inside engine-formatted strings such as '0.9512 → 0.9301'
  const val = (c) => typeof c.value === 'number' ? (Math.abs(c.value) < 1e-3 && c.value !== 0 ? dec(c.value.toExponential(1)).replace('e-', ' × 10⁻').replace(/⁻(\d+)/, (m, x) => '⁻' + [...x].map((ch) => '⁰¹²³⁴⁵⁶⁷⁸⁹'[+ch]).join('')) : dec(c.value)) : c.unit === 'hash' || getLang() !== 'de' ? c.value : String(c.value).replace(/(\d)\.(\d)/g, '$1,$2');
  const KIND = { voltage_low: N_('voltage low'), voltage_high: N_('voltage high'), line_loading: N_('cable loading'), transformer_loading: N_('transformer') };
  const std = (s) => { const v = VERDICT[s.rob] || VERDICT.indeterminate; return `<span class="${v.tone}">${v.glyph} ${t(v.short)}</span><br><span class="mu">${t(KIND[s.limit_kind])} ${s.unit === 'pu' ? pu(s.value) + ' p.u.' : pct(s.value)}, ${signed(s.margin_pp)} pp</span>`; };
  // check titles by key; the server's English title is the fallback, its detail stays English
  const CHECK = { power_balance: N_('Power is conserved'), second_solver: N_('A second algorithm agrees'), independent: N_('An independent calculation agrees'), monotonic: N_('More power always moves the voltage further'), capacity_edge: N_('The capacity map is exact at its edge'), reproducible: N_('The same input gives the same result') };
  d.innerHTML = `<form method="dialog" class="dlg wide">
   <div class="eyebrow">${t('Validation across networks')} · ${esc(V.calculated)}</div>
   <h2 id="dlg-title">${N.every((n) => n.passed === n.total) ? t('All {n} checks pass on {m} networks', { n: N.reduce((a, n) => a + n.total, 0), m: N.length }) : t('Some checks do not pass')}</h2>
   <p class="mu">${t('One engine, three different networks. The checks compare the engine with things it shares no code with.')}</p>
   ${srvNote()}
   <div class="scroll"><table class="tbl wrap val"><thead>${head}</thead><tbody>
   ${facts.map(([l, f]) => `<tr><td>${t(l)}</td>${N.map((n) => `<td class="num">${esc(f(n))}</td>`).join('')}</tr>`).join('')}
   <tr class="sep"><td colspan="${N.length + 1}">${t('Checks')}</td></tr>
   ${N[0].checks.map((c, i) => `<tr><td><b>${esc(CHECK[c.key] ? t(CHECK[c.key]) : c.title)}</b><br><span class="mu srv">${esc(c.detail.replace(/home_\d+|house_\d+/, 'the far-end home'))}</span></td>${N.map((n) => { const x = n.checks[i]; return `<td class="num"><span class="${x.pass ? 'ok' : 'bad'}">${x.pass ? '●' : '▲'}</span> ${esc(val(x))} <span class="mu">${x.unit === 'hash' ? '' : esc(x.unit)}</span></td>`; }).join('')}</tr>`).join('')}
   <tr class="sep"><td colspan="${N.length + 1}">${t('Standard requests at the far end of the longest feeder')}</td></tr>
   ${N[0].standard.map((s0, i) => `<tr><td>${t(s0.kind === 'ev' ? '{p} kW EV charger' : '{p} kW solar', { p: dec(s0.p) })}</td>${N.map((n) => `<td>${std(n.standard[i])}</td>`).join('')}</tr>`).join('')}
   </tbody></table></div>
   <p class="foot">${t('Reading it: the village is limited by voltage on its long feeders, the urban district has short cables and room to spare, and the training street is deliberately weak. One method gives three different, explainable answers.')} ${t('Engine {e} · pandapower {p}.', { e: esc(V.engine), p: esc(V.pandapower) })}</p>
   <div class="actions-row"><button class="btn" type="button" data-act="revalidate">${t('Calculate again now')}</button><button class="btn pri" value="close">${t('Close')}</button></div></form>`;
}

async function upload(file) {
  const prev = S.source; S.source = { type: 'file', file }; S.mode = 'requests';
  try { await runSource(); } catch (e) { toast(e.message, 'bad'); if (!S.batch) S.source = prev; } finally { busy(false); if (!S.batch) renderAll(); }
}
async function quickCheck(kind, p) {
  const bus = S.capSel, n = bus.split('_')[1], gen = S.gen, batch = S.batch;
  let id = `Q-${n}-${kind.toUpperCase()}${p}`; let k = 2;
  while (batch && batch.variants[id]) id = `Q-${n}-${kind.toUpperCase()}${p}-${k++}`;
  busy(true, t('Checking {p} kW at {bus}…', { p: dec(p), bus: busName(bus) }));
  try {
    const res = await patientJson(`/api/batch?filename=check.csv&network=${S.net}`, gen, { method: 'POST', body: `id,kind,bus,p_kw\n${id},${kind},${n},${p}\n` });
    if (gen !== S.gen || S.batch !== batch) return;
    res.variants[id].alone = true;               // checked on the existing grid, outside any queue
    if (batch) { batch.variants[id] = res.variants[id]; batch.order.unshift(id); } else { S.batch = res; S.errors = []; }
    S.enter = true; S.mode = 'requests'; S.sel = id; S.preview = null; S.tab = 'why'; S.filter = 'all'; S.scen = 'auto';
    renderAll(true); S.scene?.focus(bus);
  } catch (e) { if (gen === S.gen) toast(e.message, 'bad'); } finally { if (gen === S.gen) busy(false); }
}
async function exportXlsx() {
  busy(true, t('Writing the Excel report…'));
  try {
    const r = await fetch('/api/export/xlsx', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(S.batch) });
    if (!r.ok) throw new Error((await r.json().catch(() => null))?.error?.message || t('The report could not be written.'));
    const a = Object.assign(document.createElement('a'), { href: URL.createObjectURL(await r.blob()), download: `gridform-${S.net}-connection-check.xlsx` });
    a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  } catch (e) { toast(e.message, 'bad'); } finally { busy(false); }
}
/* ---------- PDF report for the selected request ---------- */
let pdfBusy = null;   // { id, lang } while the server writes the report
function pdfControl() {
  const b = (lang, label) => {
    const on = pdfBusy && pdfBusy.id === S.sel && pdfBusy.lang === lang;
    return `<button class="btn pdf-b${on ? ' busy' : ''}" data-act="pdf" data-v="${lang}" ${pdfBusy ? 'disabled' : ''} aria-label="${esc(t('PDF report in {lang}', { lang: label }))}">${on ? '<span class="spin" aria-hidden="true"></span>' : ''}<span>${lang.toUpperCase()}</span></button>`;
  };
  return `<div class="pdf-ctl" role="group" aria-label="${esc(t('PDF report'))}" aria-busy="${!!pdfBusy}"><span class="pdf-l">${t('PDF report')}</span>${b('en', t('English'))}${b('de', t('German'))}${pdfBusy ? `<span class="mu small" role="status">${t('Writing the report…')}</span>` : ''}</div>`;
}
const fileName = (r, fallback) => /filename\*?=(?:UTF-8'')?"?([^";]+)"?/i.exec(r.headers.get('content-disposition') || '')?.[1] || fallback;
async function pdfReport(lang) {
  if (pdfBusy || !S.batch || !S.sel) return;
  const id = S.sel, r = S.batch.variants[id], m = S.meta[id] || {}, gen = S.gen;
  const body = JSON.stringify({ network_id: S.net, request: { kind: r.kind, bus_id: r.bus, p_kw: r.p, q_kvar: r.q ?? 0 }, existing: devices(r), measures: r.measures || [],
    phases: m.phases === 1 ? 1 : 3, lang, reference: String(id).slice(0, 40), applicant: String(m.applicant || '').slice(0, 80) });
  pdfBusy = { id, lang }; renderRight();
  try {
    let res;
    for (let tries = 0; ; tries++) {   // one calculation at a time: wait while the server answers 409, as patientJson does
      res = await fetch('/api/report/pdf', { method: 'POST', headers: { 'content-type': 'application/json' }, body });
      if (res.status !== 409 || tries > 90 || gen !== S.gen) break;
      await new Promise((ok) => setTimeout(ok, 1000));
    }
    if (!res.ok) throw new Error((await res.json().catch(() => null))?.error?.message || t('The report could not be written.'));
    const a = Object.assign(document.createElement('a'), { href: URL.createObjectURL(await res.blob()), download: fileName(res, `gridform-${id}-${lang}.pdf`) });
    a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  } catch (e) { toast(e.message === 'Failed to fetch' ? t('The server could not be reached.') : e.message, 'bad'); }
  finally {
    pdfBusy = null;
    const focused = document.activeElement?.closest?.('.pdf-ctl');
    renderRight();
    if (focused) $('right').querySelector(`[data-act="pdf"][data-v="${lang}"]`)?.focus();
  }
}

/* ---------- File menu in the header ---------- */
let fileOpen = false;
function fileMenuInit() {
  // English keys in data-i18n*; applyStatic() fills in the current language now and on every language change
  $('filemenu').innerHTML = `<button class="btn ghost" id="file-btn" aria-haspopup="menu" aria-expanded="false" aria-controls="file-menu" data-i18n="File">File<span class="caret" aria-hidden="true">▾</span></button>
  <div class="pop-menu" id="file-menu" role="menu" aria-label="File" data-i18n-aria-label="File" hidden>
   <button role="menuitem" data-act="upload" tabindex="-1" data-i18n="Upload requests">Upload requests</button>
   <a role="menuitem" id="sample" download tabindex="-1" data-i18n="Sample file">Sample file<span class="mu small" data-i18n="download">download</span></a>
   <button role="menuitem" data-act="export" tabindex="-1" data-i18n="Export Excel">Export Excel</button>
   <button role="menuitem" data-act="netimport" tabindex="-1" data-i18n="Import a network…">Import a network…</button></div>`;
}
// Static texts (index.html and the File menu): element text, title and aria-label from their English key.
function applyStatic() {
  document.documentElement.lang = getLang();
  document.querySelectorAll('[data-i18n]').forEach((el) => {
    const node = [...el.childNodes].find((n) => n.nodeType === 3 && n.data.trim());   // the element's own text, not its children
    if (!node) return;
    if (!el.dataset.i18n) el.dataset.i18n = node.data.trim();
    node.data = t(el.dataset.i18n);
  });
  for (const [attr, key] of [['title', 'i18nTitle'], ['aria-label', 'i18nAriaLabel']]) {
    document.querySelectorAll(`[data-i18n-${attr}]`).forEach((el) => {
      if (!el.dataset[key]) el.dataset[key] = el.getAttribute(attr);
      el.setAttribute(attr, t(el.dataset[key]));
    });
  }
}
// "More" in the workspace nav: the secondary modes (Capacity map, Grid data, Research, Reference circuit, Learn) in a small menu.
let moreOpen = false;
const moreItems = () => [...$('more-menu').querySelectorAll('[role="menuitem"]')].filter((x) => getComputedStyle(x).display !== 'none');
function moreMenu(open, fromKeyboard = false) {
  moreOpen = open;
  $('more-menu').classList.toggle('kb', fromKeyboard);
  $('more-menu').hidden = !open; $('more-btn').setAttribute('aria-expanded', String(open));
  if (open && fromKeyboard) (moreItems().find((x) => x.getAttribute('aria-current') === 'page') || moreItems()[0]).focus();
}
document.addEventListener('click', (e) => {
  if (e.target.closest('#more-btn')) { moreMenu(!moreOpen, e.detail === 0); return; }
  if (moreOpen && (e.target.closest('#more-menu [role="menuitem"]') || !e.target.closest('#more'))) moreMenu(false);
});
document.addEventListener('keydown', (e) => {
  if (!moreOpen) return;
  const items = moreItems(), i = items.indexOf(document.activeElement), n = items.length;
  if (e.key === 'Escape') { e.preventDefault(); moreMenu(false); $('more-btn').focus(); }
  else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); items[i < 0 ? 0 : (i + (e.key === 'ArrowDown' ? 1 : n - 1)) % n].focus(); }
  else if (e.key === 'Tab') moreMenu(false);
});
const fileItems = () => [...$('file-menu').querySelectorAll('[role="menuitem"]')].filter((x) => !x.hidden);
function fileMenu(open, fromKeyboard = false) {
  fileOpen = open;
  const m = $('file-menu'), b = $('file-btn');
  m.classList.toggle('kb', fromKeyboard);
  m.hidden = !open; b.setAttribute('aria-expanded', String(open));
  if (open && fromKeyboard) fileItems()[0]?.focus();
}
document.addEventListener('click', (e) => {
  if (e.target.closest('#file-btn')) { fileMenu(!fileOpen, e.detail === 0); return; }
  if (!fileOpen) return;
  const item = e.target.closest('#file-menu [role="menuitem"]');
  if (item || !e.target.closest('#filemenu')) { fileMenu(false); if (item && e.detail === 0) $('file-btn').focus(); }
});
document.addEventListener('keydown', (e) => {
  if (!fileOpen) return;
  const items = fileItems(), i = items.indexOf(document.activeElement);
  if (e.key === 'Escape') { e.preventDefault(); fileMenu(false); $('file-btn').focus(); }
  else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
    e.preventDefault();
    const down = e.key === 'ArrowDown', n = items.length;
    items[i < 0 ? (down ? 0 : n - 1) : (i + (down ? 1 : n - 1)) % n]?.focus();
  }
  else if (e.key === ' ' && i >= 0 && items[i].tagName === 'A') { e.preventDefault(); items[i].click(); }
  else if (e.key === 'Tab') fileMenu(false);
});
async function importNetwork(file) {
  busy(true, t('Checking the data in {file}…', { file: file.name }));
  let res, ok = true;
  try {
    let r;
    for (let i = 0; i < 120; i++) {   // another calculation holds the engine: wait for it, as patientJson does
      r = await fetch(`/api/networks/import?preview=true&filename=${encodeURIComponent(file.name)}`, { method: 'POST', body: file });
      if (r.status !== 409) break;
      await new Promise((ok) => setTimeout(ok, 1000));
    }
    const j = await r.json().catch(() => null);
    if (r.ok) res = j;
    else { ok = false; res = { name: file.name, report: j?.error?.report || [{ check: t('Import'), found: j?.error?.message || t('The server answered {status}.', { status: r.status }), action: '', level: 'block' }] }; }
  } catch (e) { ok = false; res = { name: file.name, report: [{ check: t('Import'), found: t('The server could not be reached.'), action: '', level: 'block' }] }; }
  busy(false);
  showReport(ok, res);
}
const LEVEL = { info: ['ok', '●'], warn: ['check', '◆'], block: ['bad', '▲'] };
function showReport(ok, res) {
  const d = $('dlg');
  d.innerHTML = `<form method="dialog" class="dlg">
   <div class="eyebrow">${t('Network import · data check')}</div>
   <h2 id="dlg-title">${t(ok ? 'The network is ready' : 'The network was not imported')}</h2>
   <p class="mu">${ok ? t('{name}. Every change made to the data is listed below and stays visible under Grid data.', { name: esc(res.name) }) : t('The first problem marked ▲ stops the import. Fix it in the source data and try again.')}</p>
   ${srvNote()}
   <div class="scroll srv"><table class="tbl wrap"><thead><tr><th></th><th>${tc('Check', 'column')}</th><th>${t('Found')}</th><th>${t('Action')}</th></tr></thead><tbody>
   ${res.report.map((r) => { const [tn, g] = LEVEL[r.level] || LEVEL.info; return `<tr><td class="${tn}">${g}</td><td>${esc(r.check)}</td><td>${esc(r.found)}</td><td>${esc(r.action)}</td></tr>`; }).join('')}
   </tbody></table></div>
   <div class="actions-row">${ok ? `<button class="btn pri" value="open" data-open="${esc(res.id)}">${t('Accept and open the network')}</button>` : ''}<button class="btn" value="close">${t('Close')}</button></div></form>`;
  d.showModal();
}

/* ---------- interaction ---------- */
// A click on a home opens the house inspector; on Requests it also selects the home's request, on Plan and Report its row.
function onPick(busId) {
  if (!busId || S.mode === 'learn') return;
  if (S.mode === 'capacity') return set({ capSel: busId, house: busId }, { right: true, left: true, focus: busId });
  const id = S.batch?.order.find((x) => S.batch.variants[x].bus === busId);
  if (S.mode === 'requests' && id) return set({ sel: id, preview: null, scen: 'auto', house: busId }, { right: true, left: true, focus: busId });
  set({ house: busId }, { right: false });
  if (Plan.isMode(S.mode)) pickPlanRow(busId);
}
function onHover(busId, e) {
  const tip = $('tip');
  if (!busId || !e) { tip.hidden = true; return; }
  const b = IDX && IDX.byId.get(busId); if (!b) { tip.hidden = true; return; }
  if (S.house || busId === selectedHome()) { tip.hidden = true; return; }   // the label and the inspector already say it
  let line = t('Feeder {f} · {d} m', { f: b.feeder, d: Math.round(b.dist_m) });
  if (reqView() && S.batch && current()?.prop) line = `${puMap(current().prop.V[IDX.bus.get(busId)])} p.u. · ` + line;
  if (S.mode === 'capacity' && S.hosting[S.net]) line = `${dec(S.hosting[S.net][S.capKind][busId])} kW · ` + line;
  const id = identity(busId).split(' · ').slice(1).join(' · ');
  tip.innerHTML = `<b>${esc(busName(busId))}</b>${id ? `<span class="tip-id">${esc(id)}</span>` : ''}<span>${esc(line)}</span>`;
  const r = $('stage').getBoundingClientRect();
  tip.hidden = false;
  // inside the stage: flip to the other side of the pointer near the right and bottom edges
  const x = e.clientX - r.left, y = e.clientY - r.top, tw = tip.offsetWidth, th = tip.offsetHeight;
  const px = x + 14 + tw > r.width - 6 ? x - 14 - tw : x + 14, py = y + 14 + th > r.height - 6 ? y - 14 - th : y + 14;
  tip.style.transform = `translate(${Math.max(6, Math.min(px, r.width - tw - 6)).toFixed(0)}px, ${Math.max(6, Math.min(py, r.height - th - 6)).toFixed(0)}px)`;
}
function set(patch, { right = true, left = false, stage = true, focus = null } = {}) {
  Object.assign(S, patch);
  if (left) renderLeft();
  if (right) renderRight(true);
  if (stage) { renderStage(); paintScene(); }
  if (focus && S.scene) { S.scene.focus(focus); dockInspector(); }
  S.keyboard = false;
}
function renderAll(animate) { document.querySelector('.shell').classList.toggle('learn', S.mode === 'learn'); document.querySelector('.shell').classList.toggle('wide', Research.isMode(S.mode) || Reference.isMode(S.mode) || S.mode === 'projects'); document.querySelector('.shell').classList.toggle('plan', Plan.isMode(S.mode)); renderTop(); renderLeft(); renderRight(animate); renderStage(); paintScene(); }

/* ---------- learn lab ---------- */
function leftLearn() {
  return `<div class="ph"><h2>${t('Learn lab')}</h2>${getLang() === 'de' ? '' : '<span class="mu" lang="de">Lernlabor</span>'}</div>
  <p class="foot">Everything in this tool, explained in plain English with the German beside it. Nothing here is graded.</p>
  ${Learn.chapterList(S.learn.chapter)}`;
}
function longest() {
  const f = S.topo.feeders.reduce((a, x) => (x.far_end_m > a.far_end_m ? x : a));
  const homes = IDX.homes.filter((h) => h.feeder === f.id).sort((a, b) => a.dist_m - b.dist_m);
  return { f, near: homes[0], far: homes[homes.length - 1] };
}
const tryKey = () => `${S.net}|${S.learn.where}|${S.learn.kind}|${S.learn.p}`;
const tryRun = () => { const r = S.learn.runs[tryKey()]; return r && r !== 'loading' && !r.error ? r : null; };
async function loadTry() {
  if (!S.topo || S.learn.runs[tryKey()]) return;
  const key = tryKey(), gen = S.gen, L = S.learn, bus = longest()[L.where];
  L.runs[key] = 'loading'; renderRight();
  try {
    const res = await patientJson(`/api/batch?filename=try.csv&network=${S.net}`, gen, { method: 'POST', body: `id,kind,bus,p_kw\nTRY,${L.kind},${bus.id.split('_')[1]},${L.p}\n` });
    const v = res.variants.TRY, scen = L.kind === 'ev' ? 'last' : 'pv', i = IDX.bus.get(bus.id);
    const keys = Object.keys(v.cases).filter((k) => scenOf(k) === scen);
    const k = keys.reduce((a, x) => ((L.kind === 'ev' ? v.cases[x].V[i] < v.cases[a].V[i] : v.cases[x].V[i] > v.cases[a].V[i]) ? x : a), keys[0]);
    L.runs[key] = { bus: bus.id, v, k, prop: v.cases[k], base: res.base[k], limits: res.limits };
  } catch (e) { L.runs[key] = { error: e.message }; }
  if (S.mode === 'learn' && S.learn.chapter === 'try') { renderRight(true); renderStage(); paintScene(); }
}
function tryChapter() {
  const L = S.learn, both = L.both, R = S.learn.runs[tryKey()], lg = S.topo ? longest() : null;
  if (!lg) return `<div class="loading"><i></i><p>Loading the network…</p></div>`;
  const ob = (g, v, l) => `<button data-act="tryopt" data-v="${g}:${v}" aria-pressed="${String(L[g]) === String(v)}">${l}</button>`;
  const powers = L.kind === 'ev' ? [3.7, 11, 22] : [10, 30, 60];
  const de = (t) => (both ? `<p class="de" lang="de"><span class="de-tag" aria-hidden="true">DE</span>${t}</p>` : '');
  const controls = `<p class="lead">Add one device to the longest feeder and watch what it does to the voltage. Every click runs the real engine.</p>${de('Schließe ein Gerät am längsten Strang an und beobachte die Spannung. Jeder Klick startet die echte Berechnung.')}
  <div class="dayopts"><div><span class="sub-h">Where · Wo</span><div class="seg wide" role="group" aria-label="Where">${ob('where', 'near', `Near the substation (${Math.round(lg.near.dist_m)} m)`)}${ob('where', 'far', `Far end (${Math.round(lg.far.dist_m)} m)`)}</div></div>
  <div><span class="sub-h">What · Was</span><div class="seg wide" role="group" aria-label="Device">${ob('kind', 'ev', 'EV charger · Wallbox')}${ob('kind', 'pv', 'Solar · PV')}</div></div>
  <div><span class="sub-h">How much · Wie viel</span><div class="seg wide" role="group" aria-label="Power">${powers.map((p) => ob('p', p, p + ' kW')).join('')}</div></div></div>`;
  if (!R || R === 'loading') return controls + `<div class="loading"><i></i><p>Running ${caseKeys().length || 6} power-flow studies…</p></div>`;
  if (R.error) return controls + `<p class="bad">${esc(R.error)}</p>`;
  const i = IDX.bus.get(R.bus), vb = R.base.V[i], vp = R.prop.V[i], lim = L.kind === 'ev' ? R.limits.min_voltage_pu : R.limits.max_voltage_pu;
  const out = L.kind === 'ev' ? vp < lim : vp > lim, v = VERDICT[R.v.rob] || VERDICT.indeterminate;
  const path = IDX.path(R.bus).map((b) => { const j = IDX.bus.get(b.id); return { d: b.dist_m, vb: R.base.V[j], vp: R.prop.V[j] }; });
  const volts = Math.round(vp * 400), name = busName(R.bus), dir = L.kind === 'ev' ? ['pulls', 'down', 'senkt'] : ['pushes', 'up', 'hebt'];
  return `${controls}
  <div class="verdict ${v.tone}"><span class="g" aria-hidden="true">${v.glyph}</span>${esc(verdictText(R.v))}</div>
  <p>${esc(name)} is ${Math.round(IDX.byId.get(R.bus).dist_m)} m from the substation. In the ${L.kind === 'ev' ? 'high-load' : 'high-solar'} case the ${L.p} kW ${L.kind === 'ev' ? 'charger' : 'solar system'} ${dir[0]} its voltage ${dir[1]} from <span class="num">${pu(vb)}</span> to <span class="num ${out ? 'bad' : ''}">${pu(vp)} p.u.</span>, about ${volts} V. The limit is ${fix(lim, 2)} p.u.${out ? ' <b class="bad">▲ Outside.</b>' : ''}</p>
  ${de(`${esc(name.replace('Home', 'Haus').replace('House', 'Haus'))} liegt ${Math.round(IDX.byId.get(R.bus).dist_m)} m von der Station entfernt. Im Fall ${L.kind === 'ev' ? 'Starklast' : 'hohe Einspeisung'} ${dir[2]} die ${L.kind === 'ev' ? 'Wallbox' : 'PV-Anlage'} mit ${String(L.p).replace('.', ',')} kW die Spannung von ${pu(vb).replace('.', ',')} auf ${pu(vp).replace('.', ',')} p.u., etwa ${volts} V. Die Grenze liegt bei ${fix(lim, 2).replace('.', ',')} p.u.${out ? ' ▲ Außerhalb.' : ''}`)}
  <div class="sub-h">Voltage along the cable to ${esc(name)}</div>
  ${profileChart(path, R.limits, { label: `Voltage from the substation to ${name}` })}
  <div class="legend-row"><span><i class="ln base"></i>today · heute</span><span><i class="ln prop"></i>with the device · mit dem Gerät</span><span><i class="sq"></i>outside the limit · außerhalb</span></div>
  <div class="plain"><span class="eyebrow">Try this · Probier das</span><p>Switch between “Near” and “Far end” with the same device: the same kilowatts cost far more voltage at the end of the cable.</p>${de('Wechsle bei gleichem Gerät zwischen „Near“ und „Far end“: Dieselben Kilowatt kosten am Kabelende deutlich mehr Spannung.')}</div>`;
}
function rightLearn() {
  const L = S.learn, c = Learn.CHAPTERS.find((x) => x.id === L.chapter);
  const body = L.chapter === 'tour' ? Learn.tour(L.both) : L.chapter === 'words' ? Learn.words(L.both, L.term) : L.chapter === 'try' ? tryChapter() : L.chapter === 'quiz' ? Learn.quiz(L.both, L.answers) : Learn.pitch(L.both);
  return `<div class="head"><div class="eyebrow">${t('Learn lab')} · ${esc(c.n)}</div><h2>${esc(c.en)}</h2><div class="mu" lang="de">${esc(c.de)}</div></div>
  <div class="seg" role="group" aria-label="Language"><button data-act="lang" data-v="both" aria-pressed="${L.both}">English + Deutsch</button><button data-act="lang" data-v="en" aria-pressed="${!L.both}">English only</button></div>
  <div class="learn-body">${body}</div>`;
}
function paintLearn() {
  const T = S.topo, show = S.learn.show, lg = longest(), R = S.learn.chapter === 'try' ? tryRun() : null;
  if (R) {
    const cables = T.lines.map((l, i) => { const x = R.prop.L[i]; return { color: x > 100 ? HEX.bad : x > 80 ? HEX.check : mix(0x1f4f47, 0x3DE0BE, Math.min(1, x / 55)), speed: x < 0.5 ? 0 : 10 + x * 0.9, dir: R.prop.V[IDX.bus.get(l.from)] >= R.prop.V[IDX.bus.get(l.to)] ? 1 : -1 }; });
    const roof = new Map();
    IDX.homes.forEach((h) => { const v = R.prop.V[IDX.bus.get(h.id)]; if (v < R.limits.min_voltage_pu || v > R.limits.max_voltage_pu) roof.set(h.id, HEX.bad); });
    if (!roof.has(R.bus)) roof.set(R.bus, HEX.check);
    S.scene.paint({ cables, roof, labels: [{ bus: R.bus, tone: 'rq', html: `<em>${esc(busName(R.bus))}</em>${pu(R.prop.V[IDX.bus.get(R.bus)])}` }], beacon: R.bus, selected: R.bus });
    S.scene.focus(R.bus);
    return;
  }
  const onFeeder = show === 'feeder' || show === 'far' || show === 'home';
  const cables = T.lines.map((l) => ({ color: show === 'all' ? HEX.ok : onFeeder ? (l.feeder === lg.f.id ? HEX.ok : HEX.dimCable) : 0x2c6a60, speed: show === 'all' ? 14 : 0, dir: 1 }));
  const roof = new Map(), labels = [];
  if (show === 'pv') IDX.homes.filter((h) => h.pv_kw > 0).forEach((h, i) => { roof.set(h.id, HEX.ok); if (i < 3) labels.push({ bus: h.id, tone: '', html: `<em>Solar</em>${kw(h.pv_kw)}` }); });
  if (show === 'station') labels.push({ bus: T.station.lv_bus, tone: 'sel', html: `<em>Substation</em>${T.station.sn_kva} kVA` });
  if (show === 'feeder') labels.push({ bus: lg.far.id, tone: 'sel', html: `<em>Feeder ${lg.f.id}</em>${lg.f.homes} homes · ${Math.round(lg.f.far_end_m)} m` });
  if (show === 'far') { labels.push({ bus: lg.near.id, tone: '', html: `<em>Near</em>${Math.round(lg.near.dist_m)} m` }); labels.push({ bus: lg.far.id, tone: 'sel', html: `<em>Far end</em>${Math.round(lg.far.dist_m)} m` }); roof.set(lg.far.id, HEX.check); }
  if (show === 'home') { labels.push({ bus: lg.far.id, tone: 'sel', html: `<em>Connection point</em>${esc(busName(lg.far.id))}` }); roof.set(lg.far.id, HEX.check); }
  S.scene.paint({ cables, roof, labels, selected: show === 'station' ? T.station.lv_bus : show === 'home' || show === 'far' ? lg.far.id : null });
  if (show === 'station') S.scene.focus(T.station.lv_bus); else if (show === 'home' || show === 'far') S.scene.focus(lg.far.id); else if (show) S.scene.fit();
}
function goTo(where) {
  if (where === 'net') { $('net').focus(); toast(t('The network menu is at the top left: pick a network or “Import a network…”.')); return; }
  const tab = { why: 'why', fixes: 'fixes', day: 'day' }[where];
  S.mode = tab || where === 'requests' ? 'requests' : where; if (tab) S.tab = tab;
  if (tab === 'fixes' && S.batch) S.sel = S.batch.order.find((id) => S.batch.variants[id].rob !== 'within_limits_all_samples') || S.sel;
  S.enter = true; renderAll(true); if (S.mode === 'capacity') ensureHosting();
  if (S.mode === 'requests' && S.batch && S.sel) S.scene?.focus(S.batch.variants[S.sel].bus);
}

document.addEventListener('click', (e) => {
  const el = e.target.closest('[data-act]'); if (!el || el.disabled) return;
  const v = el.dataset.v;
  switch (el.dataset.act) {
    case 'mode': if (!S.topo && !Project.isMode(v)) loadNetwork(S.net); S.mode = v; S.enter = true; Project.enter(v); renderAll(true); if (v === 'capacity') ensureHosting(); if (Reference.isMode(v)) Reference.enter(); if (v === 'grid' || v === 'learn' || Plan.isMode(v)) S.scene?.fit(); if (v === 'learn' && S.learn.chapter === 'try') loadTry(); break;
    case 'select': set({ sel: v, preview: null, scen: 'auto' }, { left: true, focus: S.batch.variants[v].bus }); break;
    case 'filter': set({ filter: v, enter: true }, { left: true, right: false, stage: false }); break;
    case 'tab': set({ tab: v }, { stage: false }); break;
    case 'scen': set({ scen: v, load: null }); break;
    case 'load': set({ scen: S.scen === 'auto' ? scenOf(current().key) : S.scen, load: +v }); break;
    case 'preview': { const f = S.fixes[S.sel].fixes[+v]; set({ preview: S.preview === f ? null : f }); break; }
    case 'unpreview': set({ preview: null }); break;
    case 'retryhosting': ensureHosting(); renderLeft(); break;
    case 'retryfix': delete S.fixes[S.sel]; renderRight(); break;
    case 'capkind': set({ capKind: v, enter: true }, { left: true }); break;
    case 'cappick': set({ capSel: v }, { left: true, focus: v }); break;
    case 'cap-pick': set({ capSel: el.dataset.bus }, { left: true, focus: el.dataset.bus }); break;
    case 'quick': { const [k, p] = v.split(':'); quickCheck(k, +p); break; }
    case 'feeder': set({ feeder: S.feeder === +v ? null : +v }, { left: true, right: false }); break;
    case 'cam': if (S.scene) ({ in: () => S.scene.zoom(1), out: () => S.scene.zoom(-1), left: () => S.scene.rotate(-1), right: () => S.scene.rotate(1), fit: () => S.scene.fit() })[v](); break;
    case 'export': if (S.batch) exportXlsx(); else toast(t('There are no results to export yet.')); break;
    case 'upload': $('file').click(); break;
    case 'netimport': $('netfile').click(); break;
    case 'pdf': pdfReport(v); break;
    case 'cmode': { if (v === S.cmode || !S.source) break; S.cmode = v; S.scen = 'auto'; S.batch = null; renderAll(); runSource().catch((err) => toast(err.message, 'bad')).finally(() => { busy(false); if (!S.batch) renderAll(); }); break; }
    case 'dayopt': { const [g, x] = v.split(':'); S.dayOpt[g] = +x; renderRight(); break; }
    case 'retryday': delete S.day[dayKey()]; renderRight(); break;
    case 'validation': openValidation(false); break;
    case 'revalidate': openValidation(true); break;
    case 'chapter': S.learn.chapter = v; S.learn.show = null; S.enter = true; renderLeft(); renderRight(true); renderStage(); paintScene(); if (v === 'try') loadTry(); break;
    case 'lang': S.learn.both = v === 'both'; renderRight(); break;
    case 'term': { const open = S.learn.term === v ? null : v; S.learn.term = open; S.learn.show = open ? Learn.termById(open).show : null; renderRight(); paintScene(); break; }
    case 'answer': { const [q, a] = v.split(':').map(Number); S.learn.answers[q] = a; renderRight(); break; }
    case 'quizreset': S.learn.answers = {}; renderRight(); break;
    case 'tryopt': { const [g, x] = v.split(':'); S.learn[g] = g === 'p' ? +x : x; if (g === 'kind') S.learn.p = x === 'ev' ? 11 : 10; renderRight(); loadTry(); break; }
    case 'goto': goTo(v); break;
    case 'insp-close': set({ house: null }, { right: false }); break;
    case 'insp-open': if (Plan.isMode(S.mode)) pickPlanRow(S.batch.variants[v].bus); else { Object.assign(S, { mode: 'requests', sel: v, preview: null, scen: 'auto', enter: true }); renderAll(true); S.scene?.focus(S.batch.variants[v].bus); } break;
    default: if (!Project.onAct(el.dataset.act, v) && !Plan.onAct(el.dataset.act, v) && !Decisions.onAct(el.dataset.act, v) && !Research.onAct(el.dataset.act)) Checks.onAct(el.dataset.act, v, el);
  }
});
document.addEventListener('change', (e) => {
  if (e.target.id === 'net') { if (e.target.value === '__import') { e.target.value = S.net; $('netfile').click(); } else loadNetwork(e.target.value); }
  if (e.target.id === 'netfile' && e.target.files[0]) { importNetwork(e.target.files[0]); e.target.value = ''; }
  if (e.target.matches('[data-upload]') && e.target.files[0]) { upload(e.target.files[0]); e.target.value = ''; }
  if (e.target.id === 'file' && e.target.files[0]) { upload(e.target.files[0]); e.target.value = ''; }
  if (e.target.matches('[data-layer]')) { S.layers[e.target.dataset.layer] = e.target.checked; saveLayers(); paintScene(); }
});
document.addEventListener('keydown', (e) => {
  if (e.metaKey || e.ctrlKey || e.altKey || e.target.matches('input, select, textarea')) return;
  if (e.key === 'Enter' && e.target.matches('tr[data-act]')) return e.target.click();
  const list = S.mode === 'requests' && S.batch ? S.batch.order.filter(inFilter) : null;
  if (list && (e.key === 'ArrowDown' || e.key === 'ArrowUp') && e.target.closest('#left')) {
    e.preventDefault();
    const i = Math.max(0, Math.min(list.length - 1, list.indexOf(S.sel) + (e.key === 'ArrowDown' ? 1 : -1)));
    S.keyboard = true; set({ sel: list[i], preview: null, scen: 'auto' }, { left: true, focus: S.batch.variants[list[i]].bus });
    $('left').querySelector('[aria-selected="true"]')?.focus();
  }
});
addEventListener('resize', () => { moveIndicator($('modes')); const tabs = $('right').querySelector('.tabs'); if (tabs) moveIndicator(tabs); });

$('dlg').addEventListener('close', () => { const id = $('dlg').returnValue === 'open' && $('dlg').querySelector('[data-open]')?.dataset.open; if (id) {
  getJson('/api/networks/imported/' + encodeURIComponent(id) + '/accept', { method: 'POST' }).then((model) => {
    NETWORKS[id] = { label: model.name };
    loadNetwork(id);
  }).catch((error) => toast(error.message, 'bad'));
} });
getJson('/api/networks/imported/list').then((j) => { j.networks.forEach((n) => { NETWORKS[n.id] = { label: n.name }; }); renderTop(); }).catch(() => {});
fileMenuInit();
applyStatic();
window.addEventListener('gridform-lang', applyStatic);
Checks.init({ S, patientJson, devices, render: (animate) => renderRight(animate) });
const ctx = { S, idx: () => IDX, networks: NETWORKS, samples: SAMPLE_FILE, set, renderAll, renderLeft, upload, loadNetwork, toast, busy, patientJson, plan: Plan, decisions: Decisions };
Form.init(ctx); Plan.init(ctx); Decisions.init(ctx); Research.init(ctx); Reference.init(ctx); Project.init(ctx); Account.init(ctx);
Lang.init(); window.addEventListener('gridform-lang', () => renderAll());
// Initial navigation and network loading follow the account lookup.
