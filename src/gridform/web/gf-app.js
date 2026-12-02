import { drawNetworkMap } from './gf-network-map.js';
// GRIDFORM Connect workspace: state, rendering and interaction.
import { esc, dec, fix, pu, puDigits, puAt, pct, signed, kw, busName, TONE, profileChart, marginBar, dayChart, outside } from './gf-viz.js';
import { createScene } from './gf-scene.js';
import * as Checks from './gf-checks.js';
import * as Account from './gf-account.js';
import * as Decisions from './gf-decisions.js';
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
const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;
const $ = (id) => document.getElementById(id);

// One workflow: the Projects page and the project workspace (gf-project.js). S.batch and S.sel are the request panel's,
// lent by the open project. Inside a project the workspace shows one of four views (Project.workView): the Map with the
// project's steps, and Capacity, Grid data and Evidence, drawn here.
const S = {
  net: 'simbench_rural3_v1', mode: 'projects', topo: null, batch: null, scene: null,
  sel: null, scen: 'auto', load: null, tab: 'why', fixes: {}, preview: null,
  capKind: 'ev', capSel: null, feeder: null, prevNums: {}, keyboard: false,
  gen: 0, enter: true,
  day: {}, dayOpt: { battery: 0, scale: 1 }, validation: null,
  capacityData: new Map(), studyData: new Map(),
  gridData: new Map(),   // `${project}|${version}|${step}` -> 'loading' | /api/grid-projects/{id}/grid | {error}
};
const vw = () => Project.workView();   // 'map' outside a project
const SAMPLE_FILE = { five_house_v1: 'sample_requests.csv', simbench_rural3_v1: 'sample_requests_village.csv', simbench_urban6_v1: 'sample_requests_urban.csv',
  simbench_rural3_2024_v1: 'sample_requests_village.csv', simbench_rural3_2034_v1: 'sample_requests_village.csv',
  simbench_urban6_2024_v1: 'sample_requests_urban.csv', simbench_urban6_2034_v1: 'sample_requests_urban.csv' };
const BATTERY = { 0: [0, 0], 5: [5, 3], 10: [10, 5], 15: [15, 11] };   // kWh: [kWh, kW]
let IDX = null; // per-network lookups
// The request panel: inside a grid project for one of its requests (gf-project.js lends S.batch).
const reqView = () => Project.requestOpen();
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
const elementName = (bd) => bd.kind === 'line' ? t('Cable {n}', { n: S.topo.lines[bd.i].id.replace('line_', '') }) : bd.kind === 'trafo' ? t('Substation transformer') : busName(S.topo.buses[bd.i].id);

/* ---------- top bar ---------- */
function renderTop() {
  const nav = S.mode === 'project' ? 'projects' : S.mode;   // the workspace of a project belongs to Projects
  document.querySelectorAll('#modes [data-act="mode"]').forEach((b) => b.setAttribute('aria-current', b.dataset.v === nav ? 'page' : 'false'));
  document.body.classList.toggle('in-project', Project.isMode(S.mode));
  moveIndicator($('modes'));
  Account.render();
  Project.renderBar();
}
function moveIndicator(group) {
  const on = group.querySelector('.more-btn.on') || group.querySelector('[aria-current="page"],[aria-selected="true"]'); const ind = group.querySelector('.ind');
  if (!on || !ind) return;
  ind.style.transform = `translateX(${on.offsetLeft}px) scaleX(${on.offsetWidth})`;
}

/* ---------- left panel: the project's steps (Projects page: the account and the list) ---------- */
function renderLeft() {
  const el = $('left');
  el.innerHTML = Project.left();
  el.classList.toggle('enter', S.enter && !S.keyboard && !reduced); S.enter = false;
}
const viewLoading = (text) => `<div class="loading"><i></i><p>${text}</p></div>`;

/* ---------- the Capacity view: hosting capacity per home of the project's original grid ---------- */
function capacityKey(ref = Project.stepRef()) {
  return ref ? JSON.stringify([ref.id, ref.version, ref.step, S.capSel, S.capKind]) : null;
}
function capacityView() {
  const ref = Project.stepRef(), key = capacityKey(ref), result = S.capacityData.get(key);
  const homes = S.topo?.buses.filter(b => b.kind === 'home') || [];
  const head = `<div class="head"><div class="eyebrow">${Project.viewLabel('capacity')}</div><h2>${t('Hosting capacity')}</h2></div>
    <p class="pj-note small">${t('Selected saved version and step, including repairs and connection decisions.')}</p>
    <p class="mu small">${esc(ref?.title || '')} · ${t('Version {n}', { n: ref?.version })}</p>
    <div class="seg" role="group" aria-label="${esc(t('Device type'))}"><button data-act="capkind" data-v="ev" aria-pressed="${S.capKind === 'ev'}">${t('EV charging')}</button><button data-act="capkind" data-v="pv" aria-pressed="${S.capKind === 'pv'}">${t('Solar')}</button></div>
    <label class="fld">${t('Home')}<select id="capacity-home"><option value="">${t('Pick a home on the map or in the list.')}</option>${homes.map(b => `<option value="${esc(b.id)}" ${S.capSel === b.id ? 'selected' : ''}>${esc(busName(b.id))}</option>`).join('')}</select></label>`;
  if (!S.capSel) return head + projectStudies();
  const action = `<button class="btn pri" data-act="project-capacity" ${result === 'loading' ? 'disabled' : ''}>${t('Calculate additional capacity')}</button>`;
  const method = `<p class="mu small">${t('Tests additional power in whole kW up to 60 kW across all operating cases. Undecided requests use their requested power. Capacities at different homes cannot be added together.')}</p>`;
  if (!result) return head + action + method + projectStudies();
  if (result === 'loading') return head + viewLoading(t('Checking additional capacity for this saved step…')) + method + projectStudies();
  if (result.error) return head + `<p class="bad" role="alert">${esc(result.error)}</p>` + action + projectStudies();
  const verdict = result.status === 'unresolved' ? t('The calculation did not finish, so the grid could not be checked.')
    : result.status === 'baseline_violations' ? t('The selected plan already exceeds a limit. Repair it before adding capacity.')
    : `${result.capped ? '≥ ' : ''}${dec(result.capacity_kw)} kW`;
  return head + `<div class="card"><p class="lead" data-project-capacity>${esc(verdict)}</p>${studyExtremes(result.candidate || result.baseline)}${savedStudyLink(result)}</div>` + action + method +
    `<p class="mu small">${t('Every result belongs to the saved version shown above.')}</p>` +
    (Project.canAddAt(S.capSel) ? `<button class="btn" data-act="pj-home-request" data-v="${esc(S.capSel)}">${t('Add connection here')}</button>` : '') + projectStudies();
}
async function calculateCapacity() {
  const ref = Project.stepRef(), bus = S.capSel, kind = S.capKind, key = capacityKey(ref);
  if (!ref || !bus || S.capacityData.get(key) === 'loading') return;
  S.capacityData.set(key, 'loading'); redrawView();
  try {
    const url = `/api/grid-projects/${encodeURIComponent(ref.id)}/capacity?version=${ref.version}&step=${ref.step}&bus_id=${encodeURIComponent(bus)}&kind=${kind}&cap_kw=60`;
    S.capacityData.set(key, await patientJson(url, S.gen));
  } catch (e) { S.capacityData.set(key, { error: e.message }); }
  if (key === capacityKey()) { redrawView(); renderStage(); paintScene(); }
}
const researchHistory = new Map();
function savedStudyLink(data) {
  return data?.saved_run ? `<a class="btn" href="/api/research-runs/${encodeURIComponent(data.saved_run.id)}?download=true">${t('Download saved study')}</a>` : '';
}
function researchHistoryView(ref) {
  const runs = researchHistory.get(ref.id);
  return `<section class="card"><h3>${t('Saved research')}</h3><button class="btn" data-act="research-history">${t('Load saved studies')}</button>${runs?.error ? `<p role="alert">${esc(runs.error)}</p>` : ''}${Array.isArray(runs) ? `<ul>${runs.map(r => `<li>${esc(r.created_at)} · ${esc(r.study_type)} · ${t('Version {n}', { n: r.version })} · ${r.step} <a href="/api/research-runs/${encodeURIComponent(r.id)}?download=true">JSON</a><button class="lnk" data-act="research-open" data-v="${esc(r.id)}">${t('Open')}</button></li>`).join('')}</ul>` : ''}</section>`;
}
async function loadResearchHistory() {
  const ref = Project.stepRef(); if (!ref) return;
  try { const data = await getJson(`/api/grid-projects/${encodeURIComponent(ref.id)}/research-runs?limit=100`); researchHistory.set(ref.id, data.runs); }
  catch (e) { researchHistory.set(ref.id, { error: e.message }); }
  if (Project.stepRef()?.id === ref.id) redrawView();
}
async function openResearch(id) {
  const ref = Project.stepRef(); if (!ref) return;
  try {
    const record = await getJson(`/api/research-runs/${encodeURIComponent(id)}`);
    if (Project.stepRef()?.id !== ref.id) return;
    const r = record.input;
    if (r.project_id !== ref.id || r.version !== ref.version || r.step !== ref.step) {
      toast(t('Select the saved version and step of this study before opening it.'), 'check'); return;
    }
    const data = { ...record.result, saved_run: { id: record.id } };
    if (r.study_type === 'capacity') {
      S.capSel = r.parameters.bus_id; S.capKind = r.parameters.kind;
      S.capacityData.set(capacityKey(), data);
    } else S.studyData.set(gridKeyOf(ref), data);
    redrawView(); renderStage(); paintScene();
  } catch (e) { toast(e.message, 'bad'); }
}
function studyExtremes(data) {
  const entries = [['vmin', 'Minimum voltage', 'p.u.'], ['vmax', 'Maximum voltage', 'p.u.'], ['max_line_loading', 'Cable loading', '%'], ['transformer_loading', 'Transformer loading', '%']];
  return `<ul class="small">${entries.filter(([key]) => data[key]).map(([key,label,unit]) => `<li>${t(label)} · ${esc(data[key].element)} · ${dec(data[key].value)} ${unit}</li>`).join('')}</ul>`;
}
function studyResult(data) {
  if ('capacity_kw' in data) return `<p>${t('Capacity')}: ${data.capacity_kw ?? '—'} kW</p>${studyExtremes(data.candidate || data.baseline)}${savedStudyLink(data)}`;
  if (data.trials) return `<p>${esc(data.kind.toUpperCase())} · ${esc(data.homes.join(', '))} · ${t('Version {n}', { n: data.version })} · ${t('Step {n}', { n: data.step })}</p><div class="scroll"><table class="tbl"><thead><tr><th>${t('Power per home (kW)')}</th><th>${t('Total additional power (kW)')}</th><th>${t('Result')}</th></tr></thead><tbody>${data.trials.map(r => `<tr><td>${dec(r.power_per_home_kw)}</td><td>${dec(r.total_additional_kw)}</td><td>${esc(r.unresolved ? t('Unresolved') : r.holds ? t('Fits') : t('Does not fit'))}</td></tr>`).join('')}</tbody></table></div><p class="mu small">${t('Largest feasible value among the tested powers only.')}</p>${data.trials.map(r => `<details><summary>${r.power_per_home_kw} kW</summary>${studyExtremes(r)}</details>`).join('')}${savedStudyLink(data)}`;
  if (data.status === 'not_connected') return `<p>${t('This decision connects no power.')}</p>`;
  const context = data.context || {}, scenarios = data.simulation?.scenarios || [];
  return `<p>${esc(context.request_id || '')} · ${esc(context.basis || '')} · ${t('Version {n}', { n: context.version })}</p><p>${t('Requested power')}: ${dec(context.requested_kw)} kW · ${t('Decided power')}: ${dec(context.simulated_kw)} kW</p><div class="scroll"><table class="tbl"><thead><tr><th>${t('Scenario')}</th><th>${t('Hours outside limits')}</th><th>${t('Delivered energy (kWh)')}</th><th>${t('Missing energy (kWh)')}</th></tr></thead><tbody>${scenarios.map(r => `<tr><td>${esc(r.title)}</td><td>${dec(r.summary.hours_outside)}</td><td>${dec(r.summary.energy_kwh)}</td><td>${dec(r.summary.energy_missing_kwh)}</td></tr>`).join('')}</tbody></table></div><ul class="small mu">${(context.approximations || []).map(x => `<li>${esc(x)}</li>`).join('')}</ul>${savedStudyLink(data)}`;
}
function projectStudies() {
  const ref = Project.stepRef(), key = ref && gridKeyOf(ref), data = S.studyData.get(key), requests = Project.mapRequests();
  const output = !data ? '' : data === 'loading' ? viewLoading(t('Running the study…')) : data.error
    ? `<p class="bad" role="alert">${esc(data.error)}</p>` : `<section class="card"><h3>${t('Study results')}</h3>${studyResult(data)}</section>`;
  return `<section class="card"><h3>${t('Simultaneous connection study')}</h3>
    <p class="mu small">${t('Choose homes and powers to test together. Each power is added at every selected home.')}</p>
    <form data-form="project-research"><label class="fld">${t('Home IDs, separated by commas')}<input name="homes" required value="${esc(S.capSel || '')}" placeholder="home_24, home_25"></label>
    <label class="fld">${t('Powers per home (kW), separated by commas')}<input name="powers" required value="0,5,11,22"></label>
    <button class="btn" type="submit" ${data === 'loading' ? 'disabled' : ''}>${t('Test selected connections')}</button></form></section>
    ${requests.length ? `<section class="card"><h3>${t('Day profile study')}</h3><form data-form="project-profile">
    <label class="fld">${t('Request')}<select name="request">${requests.map(r => `<option value="${esc(r.id)}">${esc(r.id)} · ${esc(busName(r.bus))}</option>`).join('')}</select></label>
    <label class="fld">${t('Power basis')}<select name="basis"><option value="granted">${t('Decided power')}</option><option value="requested">${t('Requested power')}</option></select></label>
    <label class="fld">${t('Day')}<select name="day"><option value="auto">${t('Automatic')}</option><option value="summer">${t('Summer')}</option><option value="winter">${t('Winter')}</option></select></label>
    <button class="btn" type="submit" ${data === 'loading' ? 'disabled' : ''}>${t('Simulate day')}</button></form></section>` : ''}${output}${ref ? researchHistoryView(ref) : ''}`;
}
async function submitProjectStudy(form) {
  const ref = Project.stepRef(); if (!ref) return;
  const fields = new FormData(form), key = gridKeyOf(ref), kind = S.capKind;
  const research = form.dataset.form === 'project-research';
  const body = research ? { version: ref.version, step: ref.step, kind,
    homes: fields.get('homes').split(',').map(x => x.trim()).filter(Boolean),
    powers_kw: fields.get('powers').split(',').map(x => Number(x.trim())) } : null;
  S.studyData.set(key, 'loading'); redrawView();
  try {
    const base = `/api/grid-projects/${encodeURIComponent(ref.id)}`;
    const url = research ? `${base}/research` : `${base}/profiles?version=${ref.version}&step=${ref.step}&request_id=${encodeURIComponent(fields.get('request'))}&basis=${fields.get('basis')}&day=${fields.get('day')}`;
    const result = await patientJson(url, S.gen, research ? { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) } : undefined);
    S.studyData.set(key, result);
  } catch (e) { S.studyData.set(key, { error: e.message }); }
  if (Project.stepRef() && key === gridKeyOf(Project.stepRef())) redrawView();
}
/* ---------- the Grid data view: the project's grid at the selected step, with that step's repairs ---------- */
const gridKeyOf = (ref) => `${ref.id}|${ref.version}|${ref.step}`;
function gridShown() {
  const ref = vw() === 'grid' && Project.stepRef(), G = ref && S.gridData.get(gridKeyOf(ref));
  return G && G !== 'loading' && !G.error ? G : null;
}
async function loadGrid(ref) {
  const key = gridKeyOf(ref);
  S.gridData.set(key, 'loading');
  try { S.gridData.set(key, await getJson(`/api/grid-projects/${encodeURIComponent(ref.id)}/grid?version=${ref.version}&step=${ref.step}`)); }
  catch (e) { S.gridData.set(key, { error: e.message }); }
  if (vw() === 'grid') { renderRight(); renderStage(); paintScene(); }
}
const REASON = { grid: N_('grid problem'), requests: N_('for the requests') };
function gridView() {
  const ref = Project.stepRef(); if (!ref) return viewLoading(t('Opening the project…'));
  const key = gridKeyOf(ref), G = S.gridData.get(key), tp = S.topo;
  const head = `<div class="head"><div class="eyebrow">${t('Grid data')} · ${t('Step {n}', { n: ref.step })} · ${esc(ref.kind)}</div><h2>${ref.title}</h2></div>`;
  if (!G) { loadGrid(ref); return head + viewLoading(t('Loading the grid of this step…')); }
  if (G === 'loading') return head + viewLoading(t('Loading the grid of this step…'));
  if (G.error) return `${head}<p class="bad">${esc(G.error)}</p><button class="btn" data-act="grid-retry" data-v="${esc(key)}">${t('Try again')}</button>`;
  const T = G.transformer, cat = T.catalogue, tot = G.totals;
  const kva = T.replaced ? `${dec(T.original_sn_kva)} → <b>${dec(T.sn_kva)} kVA</b>` : `${dec(T.sn_kva)} kVA`;
  const unit = cat ? `<p class="small" data-grid-cat>${t('New, catalogue unit {id}: vk {vk} %, P0 {p0} kW.', { id: esc(cat.id), vk: dec(T.vk_percent), p0: dec(T.pfe_kw) })}</p>
    <details class="skipped"><summary>${t('Source')}</summary><p class="srv mu small">${esc(cat.source)}</p></details>` : '';
  const doubled = G.lines.filter((l) => l.parallel > 1);
  const repairs = G.repairs.length ? `<ul class="pj-reps">${G.repairs.map((r) => `<li><span>${esc(Project.measureText(r.measure))}${r.for_request ? ` <span class="mu">${esc(t('for {id}', { id: r.for_request }))}</span>` : ''} · <span class="mu">${t(REASON[r.reason] || r.reason)}</span></span><span class="num">${r.cost_eur == null ? '—' : `${dec(Math.round(r.cost_eur))} €`}</span></li>`).join('')}</ul>
    <p class="foot">${t('Total cost of the repairs: {c}', { c: G.repairs_cost_eur == null ? '—' : `${dec(Math.round(G.repairs_cost_eur))} €` })}</p>`
    : `<p class="mu">${t('No repairs at this step: the grid as it was imported.')}</p>`;
  const files = `<a class="btn" href="/api/grid-projects/${encodeURIComponent(ref.id)}/grid?version=${ref.version}&step=${ref.step}" download="gridform-grid-v${ref.version}-step${ref.step}.json">${t('This step’s grid (JSON)')}</a>
    <a class="btn" href="/api/networks/${S.net}/topology" download="gridform-${S.net}-topology.json">${t('Network data (JSON)')}</a>
    ${S.net.startsWith('upload_') ? `<a class="btn" href="/api/networks/imported/${S.net}/exchange">${t('Normalized model')}</a><a class="btn" href="/api/networks/imported/${S.net}/exchange?format=receipt">${t('Conversion receipt')}</a>` : ''}`;
  return `${head}
  <div class="card"><div class="eyebrow">${t('Substation')}</div>
   <div class="kv"><span>${t('Transformer')}</span><span class="num" data-grid-trafo>${kva}</span>
   <span>${t('Short-circuit voltage')}</span><span class="num">${fix(T.vk_percent, 1)} %</span><span>${t('Resistive part (vkr)')}</span><span class="num">${fix(T.vkr_percent, 3)} %</span>
   <span>${t('No-load losses (P0)')}</span><span class="num">${dec(T.pfe_kw)} kW</span>
   ${T.tap ? `<span>${t('Tap changer')}</span><span class="num">${t('{n} steps × {p} %', { n: T.tap.max - T.tap.min + 1, p: fix(T.tap.step_percent, 1) })} · ${t('position {pos}', { pos: T.tap.pos })}</span>` : ''}</div>${unit}</div>
  <div class="card"><div class="eyebrow">${t('Totals')}</div>
   <div class="kv"><span>${t('Homes')}</span><span class="num">${tot.homes}</span><span>${t('Cable length')}</span><span class="num">${fix(tot.cable_m / 1000, 2)} km</span>
   <span>${t('Second cables')}</span><span class="num">${tot.parallel_m ? `${dec(Math.round(tot.parallel_m))} m` : t('none')}</span>
   <span>${t('Peak load (model)')}</span><span class="num">${kw(tot.load_kw)}</span><span>${t('Existing solar')}</span><span class="num">${t('{kw} in {n} systems', { kw: kw(tot.pv_kw), n: tot.pv_systems })}</span></div></div>
  <div class="ph sub"><h3>${t('Feeders')}</h3><span class="mu">${t('select one to highlight it')}</span></div>
  <div class="scroll"><table class="tbl"><thead><tr><th>${t('Feeder')}</th><th>${t('Homes')}</th><th>${t('Length')}</th><th>${t('Far end')}</th><th>${t('Second cable')}</th><th>${t('Load')}</th><th>${t('Solar')}</th></tr></thead><tbody>
  ${G.feeders.map((f) => `<tr data-act="feeder" data-v="${f.id}" class="${S.feeder === f.id ? 'on' : ''}" tabindex="0"><td>F${f.id}</td><td class="num">${f.homes}</td><td class="num">${Math.round(f.length_m)} m</td><td class="num">${Math.round(f.far_end_m)} m</td><td class="num">${f.parallel_m ? `${Math.round(f.parallel_m)} m` : '–'}</td><td class="num">${kw(f.load_kw)}</td><td class="num">${kw(f.pv_kw)}</td></tr>`).join('')}
  </tbody></table></div>
  ${doubled.length ? `<div class="sub-h">${t('Cables laid twice')}</div><ul class="plainlist small">${doubled.map((l) => `<li>${t('Cable {n}', { n: esc(l.id.replace('line_', '')) })} · ${dec(Math.round(l.length_m))} m · ${t('{k} systems in parallel', { k: l.parallel })}</li>`).join('')}</ul>` : ''}
  <div class="sub-h">${t('Repairs')}</div>${repairs}
  <details class="skipped"><summary>${t('Data source')}</summary>${srvNote()}
   <div class="tblock"><span>${t('Network')}</span><span class="srv">${esc(tp.name)}</span><span>${t('Source')}</span><span>${tp.source_url ? `<a href="${esc(tp.source_url)}" target="_blank" rel="noopener">${esc(tp.source)}</a>` : esc(tp.source)}</span><span>${t('Licence')}</span><span>${esc(tp.license)}</span><span>${t('Model hash')}</span><span class="num">${esc(tp.model_hash.slice(0, 16))}</span></div>
   <div class="sub-h">${t('What was changed on import')}</div>
   <div class="scroll srv"><table class="tbl wrap"><thead><tr><th>${tc('Check', 'column')}</th><th>${t('Found')}</th><th>${t('Action')}</th></tr></thead><tbody>
   ${tp.data_report.map((r) => `<tr><td>${esc(r.check)}</td><td>${esc(r.found)}</td><td>${esc(r.action)}</td></tr>`).join('')}</tbody></table></div></details>
  <div class="sub-h">${t('Download')}</div><div class="actions">${files}</div>`;
}

/* ---------- the Evidence view: reference circuit, PowerFactory comparison, validation, how results are checked ---------- */
const CHECKED = [
  N_('PowerFactory reference. The two-bus test grid (400 V, 100 m cable, 11 kW + 2 kvar) was exported as DGS and run in DIgSILENT PowerFactory: home voltage 0.99848 p.u., cable loading 8.07 %. pandapower gives 0.9984814 p.u. and 8.08 %. This is an automated test (tests/test_reference_powerfactory.py).'),
  N_('A plan is offered only if it holds. Each plan is checked on exactly the grid it creates when applied, under the project’s load assumption, with all requests together.'),
  N_('Failed calculations are never a pass. A non-converged load flow is Unresolved, blocks Finalize and is not cached.'),
  N_('Results belong to a version. A plan from before a change is refused (“the project changed after this solve”).'),
  N_('Transformer swaps install a catalogue unit (impedance, losses, tap range) from src/gridform/data/equipment.json, with the source of every value.'),
];
function evidenceView() {
  const row = (label, pf, pp) => `<tr><th scope="row">${label}</th><td class="num">${pf}</td><td class="num">${pp}</td></tr>`;
  return `<div class="head"><div class="eyebrow">${Project.viewLabel('evidence')}</div><h2>${t('How far the results can be trusted')}</h2></div>
  <section class="ev-sec"><h3 class="sub-h">${t('Research and learning')}</h3><p><a href="/project-overview.html" target="_blank" rel="noopener">${t('Project overview (English)')}</a> · <a href="/research-evidence.html" target="_blank" rel="noopener">${t('Research and evidence (English)')}</a></p>
  <p>${t('GRIDFORM explores how distribution grids can accept more charging and solar. Mohamed Khaled is developing this project to learn power-system modelling, compare engineering alternatives and communicate the evidence. Python and pandapower perform the calculations; AI assists development and review.')}</p>
  <p>${t('Start with an existing grid check, repair the baseline, add connections, compare plans, then save and export the selected version. Every finding depends on the network, operating case and stated assumptions.')}</p>
  <h3 class="sub-h">${t('What the studies teach us')}</h3>
  <ul class="plainlist"><li>${t('Evening demand and sunny low-demand conditions stress a grid differently. Transformer loading, cable loading and voltage must be checked together; fixing one constraint may leave another.')}</li>
  <li>${t('Capacity at one home cannot be added to capacity at another home. Use the simultaneous group study to test their combined effect.')}</li>
  <li>${t('An EV charger rated at 22 kW need not draw 22 kW all day. Compare stress snapshots with representative-day energy delivery, and keep the scheduling assumptions visible.')}</li></ul>
<div class="scroll"><table class="tbl"><thead><tr><th>SimBench</th><th>V min · p.u.</th><th>V max · p.u.</th><th>Transformer · %</th></tr></thead><tbody><tr><th>simbench_rural3_v1</th><td>0.8986</td><td>1.0718</td><td>97.3</td></tr><tr><th>simbench_urban6_v1</th><td>0.9144</td><td>1.0550</td><td>81.4</td></tr><tr><th>simbench_rural3_2024_v1</th><td>0.8927</td><td>1.1006</td><td>145.1</td></tr><tr><th>simbench_rural3_2034_v1</th><td>0.8839</td><td>1.1015</td><td>168.5</td></tr><tr><th>simbench_urban6_2024_v1</th><td>0.9141</td><td>1.0665</td><td>82.0</td></tr><tr><th>simbench_urban6_2034_v1</th><td>0.9184</td><td>1.0943</td><td>116.3</td></tr></tbody></table></div><p class="mu small">stress · baseline · evidence/simbench-baseline-research.json · scripts/reproduce_research.py</p>  <h3 class="sub-h">${t('Evidence from external checks')}</h3>
  <div class="scroll"><table class="tbl"><thead><tr><th>${t('Case')}</th><th>PowerFactory · p.u.</th><th>pandapower · p.u.</th></tr></thead><tbody>
  ${row(t('Transformer and load'), '0.9829303', '0.98293007')}
  ${row(t('Solar export'), '1.004221', '1.00416855')}
  ${row(t('Fixed tap'), '1.009016', '1.00901548')}</tbody></table></div>
  <p class="mu small">${t('User-executed balanced AC reference tests. Each voltage difference is below 0.0001 p.u. Complete SimBench network comparison, annual operation, protection and regulatory conformity still require further evidence.')}</p>
  <p>${t('For your own research, select a saved version and step in Capacity. Run a group or day study, then download its saved JSON. Record the question, inputs, result and limitations. Download PowerFactory cases from the project Download menu for an independent calculation.')}</p>
  </section>
  <section class="ev-sec ev-ref" aria-label="${esc(t('Reference circuit'))}"><div class="ev-ref-form">${Reference.left()}</div><div class="ev-ref-out">${Reference.right()}</div></section>
  <section class="ev-sec" aria-labelledby="ev-pf"><h3 class="sub-h" id="ev-pf">${t('PowerFactory comparison')}</h3>
   <p class="mu small">${t('Two-bus test grid: 400 V, 100 m cable, 11 kW + 2 kvar, exported as DGS and calculated in DIgSILENT PowerFactory and in pandapower.')}</p>
   <div class="scroll"><table class="tbl ev-pf" data-ev-pf><thead><tr><th></th><th>PowerFactory</th><th>pandapower</th></tr></thead><tbody>
    ${row(t('Home voltage'), `${fix(0.99848, 5)} p.u.`, `${fix(0.9984814, 7)} p.u.`)}${row(t('Cable loading'), `${fix(8.07, 2)} %`, `${fix(8.08, 2)} %`)}</tbody></table></div>
   <p class="mu small">${t('Checked on every test run by {test}.', { test: '<code>tests/test_reference_powerfactory.py</code>' })}</p></section>
  <section class="ev-sec" aria-labelledby="ev-val"><h3 class="sub-h" id="ev-val">${t('Validation across networks')}</h3>${validationHtml()}</section>
  <section class="ev-sec" aria-labelledby="ev-how"><h3 class="sub-h" id="ev-how">${t('How the results are checked')}</h3>
   <ul class="plainlist">${CHECKED.map((x) => `<li>${esc(t(x))}</li>`).join('')}</ul></section>`;
}
// A view's panel drawn again without motion, keeping keyboard focus on the same field or control.
function redrawView() {
  const a = document.activeElement, sel = a?.id ? `#${CSS.escape(a.id)}` : a?.dataset?.act ? `[data-act="${a.dataset.act}"]${a.dataset.v != null ? `[data-v="${CSS.escape(a.dataset.v)}"]` : ''}` : null;
  renderRight(false);
  if (sel && !a.isConnected) $('right').querySelector(sel)?.focus();
}

/* ---------- right panel ---------- */
function renderRight(animate) {
  const el = $('right');
  if (S.mode === 'projects') { if (!Project.keepRight()) el.innerHTML = Project.right(); return; }
  if (!S.topo) { el.innerHTML = `<div class="loading"><i></i><p>${t('Loading the network…')}</p></div>`; return; }
  const v = vw();
  el.innerHTML = v === 'capacity' ? capacityView() : v === 'grid' ? gridView() : v === 'evidence' ? evidenceView()
    : Project.requestOpen() ? Project.requestTop() + rightRequests() : Project.right();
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
  if (!S.batch) return `<div class="loading"><i></i><p>${t('Checking connection requests…')}</p></div>`;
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
  const F = S.fixes[S.sel];
  if (run.rob === 'within_limits_all_samples') return t('No fix needed.');
  const best = F && F.fixes && F.fixes.find((f) => f.holds);
  if (best) return esc(fixText(best)[0]);
  if (F && F.fixes) return `${t('No single option fits. Solve all open requests together on the requests step.')} <button class="lnk" data-act="pj-req-solve">${t('Back to the step to solve')}</button>`;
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
  <div class="sub-h">${t('Not covered')}</div><ul class="plainlist"><li>${t('Harmonics and flicker.')}</li><li>${t('Cable and transformer loading under unbalanced load.')}</li><li>${t('Protection selectivity and real fuse data from the grid operator.')}</li><li>${t('Thermal behaviour over time: cables and the transformer are checked against fixed ratings only.')}</li><li>${t('This request is checked alone on the project’s grid. The step’s joint check takes all requests together.')}</li><li>${t('This is an educational model, not a grid operator’s assessment.')}</li></ul>`;
}
/* ---------- stage: case controls, legend, scene paint ---------- */
function renderStage() {
  renderLayers(); renderInspector();
  if (!S.topo) { $('stage-top').innerHTML = ''; $('legend').innerHTML = ''; return; }
  const top = $('stage-top'), leg = $('legend');
  if (vw() === 'capacity') {
    top.innerHTML = '';
    leg.innerHTML = t('Select a home to calculate additional capacity.');
  } else if (vw() === 'grid') {
    top.innerHTML = '';
    leg.innerHTML = `<span><i class="ln" style="background:${TONE.ok}"></i>${t('selected feeder')}</span><span><i class="sq" style="background:${TONE.ok};border-color:${TONE.ok}"></i>${t('home with existing solar')}</span><span class="mu">${t('buildings drawn larger than real')}</span>`;
  } else if (reqView() && S.batch && current()?.key) {
    const { key } = current(), loads = [...new Set(caseKeys().map(loadOf))];
    const sb = (v, l) => `<button data-act="scen" data-v="${v}" aria-pressed="${S.scen === v}">${l}</button>`;
    const lb = (v) => `<button data-act="load" data-v="${v}" aria-pressed="${loadOf(key) === v && S.scen !== 'auto'}" ${S.scen === 'auto' ? `data-auto="${loadOf(key) === v}"` : ''}>${Math.round(v * 100)} %</button>`;
    top.innerHTML = `<div class="seg" role="group" aria-label="${esc(t('Operating case'))}">${sb('auto', t('Worst case'))}${sb('last', t('High load'))}${sb('pv', t('High solar'))}</div>
      <div class="seg" role="group" aria-label="${esc(t('Household load'))}">${loads.map(lb).join('')}</div>`;
    leg.innerHTML = gridLegend() + `<span><i class="ln" style="background:${TONE.check};width:3px;height:12px"></i>${t('request')}</span>`;
  } else {
    top.innerHTML = Project.stageTop();
    leg.innerHTML = S.scene ? gridLegend() : t('Connection points · select a home');
  }
}
const gridLegend = () => `<span><i class="ln" style="background:${TONE.ok}"></i>${t('cable, brighter = more current')}</span><span><i class="ln" style="background:${TONE.check}"></i>${t('above 80 %')}</span><span><i class="ln" style="background:${TONE.bad}"></i>${t('overloaded')}</span><span><i class="sq" style="border-color:${TONE.bad}"></i>${t('roof: voltage outside limit')}</span>`;
const mix = (a, b, t) => { const c = (x, s) => (x >> s) & 255; const m = (s) => Math.round(c(a, s) + (c(b, s) - c(a, s)) * t) << s; return m(16) | m(8) | m(0); };
const HEX = { ok: 0x3DE0BE, check: 0xF5B454, bad: 0xFF7A6B, dimRoof: 0x3a474c, dimCable: 0x1c2a2d };
function paintScene() {
  if (!S.scene || !S.topo) return;
  const T = S.topo, L = S.batch && limits();
  if (vw() === 'capacity') {
    const result = S.capacityData.get(capacityKey()), roof = new Map(), labels = [];
    if (result && result !== 'loading' && result.capacity_kw != null && S.capSel) {
      roof.set(S.capSel, HEX.ok);
      labels.push({ bus: S.capSel, tone: 'sel', html: `<em>${esc(busName(S.capSel))}</em>${result.capped ? '≥ ' : ''}${dec(result.capacity_kw)} kW` });
    }
    paint({ cables: T.lines.map(() => ({ color: HEX.dimCable, speed: 0, dir: 1 })), roof, labels, selected: S.capSel });
  } else if (vw() === 'grid') {
    // the step's grid: feeders, homes with solar, and its repairs (second cables, a larger transformer)
    const G = gridShown(), objs = G ? measureObjects(G.repairs.map((r) => r.measure)) : {};
    const roof = new Map(IDX.homes.filter((h) => hasPv(h.id)).map((h) => [h.id, HEX.ok]));
    const cables = T.lines.map((l) => ({ color: S.feeder == null ? 0x2c6a60 : l.feeder === S.feeder ? HEX.ok : HEX.dimCable, speed: 0, dir: 1 }));
    const labels = T.feeders.filter((f) => f.homes > 0).map((f) => {
      const far = IDX.homes.filter((h) => h.feeder === f.id).sort((a, b) => b.dist_m - a.dist_m)[0];
      return far && (S.feeder == null || S.feeder === f.id) ? { bus: far.id, tone: S.feeder === f.id ? 'sel' : '', html: `<em>F${f.id}</em>${esc(t('{n} homes', { n: f.homes }))}` } : null;
    }).filter(Boolean);
    paint({ cables, roof, labels, selected: S.house, ...objs });
  } else if (reqView() && S.batch && current()?.key) {
    const { req, prop, key, bind } = current();
    const { cables, roof, labels } = gridLook(prop, L, scenOf(key) === 'pv', req.bus);
    // the verdict next to the problem: value / limit · margin at the limiting cable or bus
    const bl = bindLabel(bind), lb = labels.filter((o) => o.bus !== bl.bus);
    lb.push(bl);
    // in a project the request is calculated on the project's repairs, so the map draws them
    paint({ cables, roof, labels: lb, beacon: req.bus, selected: req.bus, ...measureObjects(req.measures || []) });
  } else {
    paintProject();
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
const requestsAt = (bus) => (S.mode === 'project' ? Project.mapRequests().filter((r) => r.bus === bus) : []);
const reqShort = (r) => t(r.kind === 'ev' ? '{p} kW EV request' : '{p} kW solar request', { p: dec(+r.p) });
// "Home 24 · 22 kW EV request · solar 9.9 kW"
const identity = (bus) => [busName(bus), ...requestsAt(bus).map(reqShort), ...existingAt(bus).map(devText)].join(' · ');

// Each request of the shown project step with its status on the 3D view.
const requestStates = () => (Project.isMode(S.mode) && vw() === 'map' ? Project.mapRequests() : []);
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
  el.hidden = !S.topo || !S.scene; if (el.hidden) return;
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
  el.hidden = !b; if (el.hidden) { el.innerHTML = ''; return; }
  const ex = existingAt(b.id), reqs = requestsAt(b.id);
  const devRow = (d) => `<li><span class="lay-ic">${ICON[d.kind]()}</span><span>${esc(devText(d))}</span><span class="mu">${t('existing')}</span></li>`;
  const reqRow = (r) => {
    const icon = r.kind === 'ev' ? ICON.ev(TONE[r.tone] || TONE.check) : ICON.pv(TONE[r.tone] || TONE.check);
    return `<li><span class="lay-ic">${icon}</span><span>${esc(reqShort(r))} · <span class="num">${esc(r.id)}</span></span><span class="mu">${esc(r.word)}</span></li>`;
  };
  const lim = [];
  const cur = reqView() && S.batch && current();
  if (cur?.prop) lim.push(t('Voltage in the shown case: {v} p.u. (limits {a} to {b})', { v: puAt(cur.prop.V[IDX.bus.get(b.id)], limits().min_voltage_pu, limits().max_voltage_pu), a: fix(limits().min_voltage_pu, 2), b: fix(limits().max_voltage_pu, 2) }));
  el.innerHTML = `<div class="insp-h"><b data-insp-name>${esc(busName(b.id))}</b><button class="x" data-act="insp-close" aria-label="${esc(t('Close'))}" title="${esc(t('Close'))}">×</button></div>
    <p class="mu small">${esc(where(b.id))}</p>
    ${Project.canAddAt(b.id) ? `<button class="btn pri" data-act="pj-home-request" data-v="${esc(b.id)}">${t('Add connection here')}</button>` : ''}
    <h4>${t('Devices')}</h4>
    ${reqs.length > 1 ? `<p class="mu small">${t('{n} requests at this home', { n: reqs.length })}</p>` : ''}
    ${ex.length || reqs.length ? `<ul class="insp-l">${reqs.map(reqRow).join('')}${ex.map(devRow).join('')}</ul>` : `<p class="mu small">${t('No solar, charger, heat pump or battery recorded at this home.')}</p>`}
    <h4>${t('Limit at this home')}</h4>
    ${lim.length ? `<ul class="insp-n">${lim.map((x) => `<li>${esc(x)}</li>`).join('')}</ul>` : `<p class="mu small">${t('Not calculated for this home yet.')}</p>`}
    ${vw() !== 'capacity' && Project.isMode(S.mode) ? `<p class="small"><button class="lnk" data-act="pj-view" data-v="capacity">${t('Open the Capacity view')}</button> <span class="mu">${t('to see the largest charger or solar system every home can take.')}</span></p>` : ''}`;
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
// Loads a network's topology and its 3D view (a project opens its own network).
async function loadNetwork(net) {
  const gen = ++S.gen;
  S.net = net; S.topo = null; IDX = null; S.batch = null; S.sel = null; S.preview = null; S.fixes = {};
  S.capSel = null; S.feeder = null; S.house = null; S.prevNums = {}; S.enter = true;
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
  } catch (e) { if (gen === S.gen) toast(e.message, 'bad'); } finally { if (gen === S.gen) { busy(false); if (!S.batch) renderAll(); } }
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
async function loadValidation(recompute) {
  if (S.validation === 'loading') return;
  S.validation = 'loading'; S.validationAgain = recompute;
  if (vw() === 'evidence') redrawView();
  try { S.validation = await patientJson('/api/validation' + (recompute ? '?recompute=true' : ''), S.gen); }
  catch (e) { S.validation = { error: e.message }; }
  if (vw() === 'evidence') redrawView();
}
// The validation table across the bundled networks, as the Evidence view shows it.
function validationHtml() {
  const V = S.validation;
  if (!V || V === 'loading') return viewLoading(S.validationAgain ? t('Every check and every standard request is run again on all three networks. This takes about 40 seconds.') : t('Loading…'));
  if (V.error) return `<p class="bad">${esc(V.error)}</p><button class="btn" data-act="revalidate" data-v="0">${t('Try again')}</button>`;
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
  return `<div class="ev-val" data-ev-val><p class="lead">${N.every((n) => n.passed === n.total) ? t('All {n} checks pass on {m} networks', { n: N.reduce((a, n) => a + n.total, 0), m: N.length }) : t('Some checks do not pass')} <span class="mu small srv">· ${esc(V.calculated)}</span></p>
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
   <div class="actions-row"><button class="btn" type="button" data-act="revalidate" data-v="1">${t('Calculate again now')}</button></div></div>`;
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
  const id = S.sel, r = S.batch.variants[id], gen = S.gen;
  const body = JSON.stringify({ network_id: S.net, request: { kind: r.kind, bus_id: r.bus, p_kw: r.p, q_kvar: r.q ?? 0 }, existing: devices(r), measures: r.measures || [],
    phases: 3, lang, reference: String(id).slice(0, 40), applicant: '' });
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

// Static texts (index.html): element text, title and aria-label from their English key.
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
// Network import: offered in the New project form; an accepted network is chosen there (gf-project.js).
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
   <p class="mu">${ok ? t('{name}. Every change made to the data is listed below.', { name: esc(res.name) }) : t('The first problem marked ▲ stops the import. Fix it in the source data and try again.')}</p>
   ${srvNote()}
   <div class="scroll srv"><table class="tbl wrap"><thead><tr><th></th><th>${tc('Check', 'column')}</th><th>${t('Found')}</th><th>${t('Action')}</th></tr></thead><tbody>
   ${res.report.map((r) => { const [tn, g] = LEVEL[r.level] || LEVEL.info; return `<tr><td class="${tn}">${g}</td><td>${esc(r.check)}</td><td>${esc(r.found)}</td><td>${esc(r.action)}</td></tr>`; }).join('')}
   </tbody></table></div>
   <div class="actions-row">${ok ? `<button class="btn pri" value="open" data-open="${esc(res.id)}">${t('Accept the network')}</button>` : ''}<button class="btn" value="close">${t('Close')}</button></div></form>`;
  d.showModal();
}

/* ---------- interaction ---------- */
// A click on a home opens the house inspector; on the capacity view it also selects the home.
function onPick(busId) {
  if (!busId) return;
  if (vw() === 'capacity') { set({ capSel: busId, house: busId }, { right: false, focus: busId }); redrawView(); return; }
  set({ house: busId }, { right: false });
}
function onHover(busId, e) {
  const tip = $('tip');
  if (!busId || !e) { tip.hidden = true; return; }
  const b = IDX && IDX.byId.get(busId); if (!b) { tip.hidden = true; return; }
  if (S.house || busId === selectedHome()) { tip.hidden = true; return; }   // the label and the inspector already say it
  let line = t('Feeder {f} · {d} m', { f: b.feeder, d: Math.round(b.dist_m) });
  if (reqView() && S.batch && current()?.prop) line = `${puMap(current().prop.V[IDX.bus.get(busId)])} p.u. · ` + line;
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
function renderAll(animate) { document.querySelector('.shell').classList.toggle('wide', S.mode === 'projects' || vw() === 'evidence'); renderTop(); renderLeft(); renderRight(animate); renderStage(); paintScene(); }
// A project view was chosen (Project.setWorkView): load what it needs and draw the workspace again.
function viewChanged(v) {
  S.enter = true; S.feeder = null;
  if (v === 'capacity' && S.house) S.capSel = S.house;
  if (v === 'evidence') { Reference.enter(); if (!S.validation || S.validation.error) loadValidation(false); }
  renderAll(true);
  dockInspector();
}

document.addEventListener('submit', e => { if (['project-research', 'project-profile'].includes(e.target.dataset.form)) { e.preventDefault(); submitProjectStudy(e.target); } });

document.addEventListener('change', e => { if (e.target.id === 'capacity-home') { S.capSel = e.target.value || null; redrawView(); renderStage(); paintScene(); } });

document.addEventListener('click', (e) => {
  const el = e.target.closest('[data-act]'); if (!el || el.disabled) return;
  const v = el.dataset.v;
  switch (el.dataset.act) {
    case 'mode': S.mode = v; S.enter = true; Project.enter(v); renderAll(true); break;
    case 'tab': set({ tab: v }, { stage: false }); break;
    case 'scen': set({ scen: v, load: null }); break;
    case 'load': set({ scen: S.scen === 'auto' ? scenOf(current().key) : S.scen, load: +v }); break;
    case 'preview': { const f = S.fixes[S.sel].fixes[+v]; set({ preview: S.preview === f ? null : f }); break; }
    case 'unpreview': set({ preview: null }); break;
    case 'research-history': loadResearchHistory(); break;
    case 'research-open': openResearch(v); break;
    case 'project-capacity': calculateCapacity(); break;
    case 'retryfix': delete S.fixes[S.sel]; renderRight(); break;
    case 'capkind': set({ capKind: v }, { right: false }); redrawView(); break;
    case 'cappick': set({ capSel: v }, { right: false, focus: v }); redrawView(); break;
    case 'cap-pick': set({ capSel: el.dataset.bus }, { right: false, focus: el.dataset.bus }); redrawView(); break;
    case 'feeder': set({ feeder: S.feeder === +v ? null : +v }, { right: false }); redrawView(); break;
    case 'grid-retry': S.gridData.delete(v); redrawView(); break;
    case 'cam': if (S.scene) ({ in: () => S.scene.zoom(1), out: () => S.scene.zoom(-1), left: () => S.scene.rotate(-1), right: () => S.scene.rotate(1), fit: () => S.scene.fit() })[v](); break;
    case 'pdf': pdfReport(v); break;
    case 'dayopt': { const [g, x] = v.split(':'); S.dayOpt[g] = +x; renderRight(); break; }
    case 'retryday': delete S.day[dayKey()]; renderRight(); break;
    case 'revalidate': loadValidation(v === '1'); break;
    case 'insp-close': set({ house: null }, { right: false }); break;
    default: if (!Project.onAct(el.dataset.act, v) && !Decisions.onAct(el.dataset.act, v)) Checks.onAct(el.dataset.act, v, el);
  }
});
document.addEventListener('change', (e) => {
  if (e.target.id === 'netfile' && e.target.files[0]) { importNetwork(e.target.files[0]); e.target.value = ''; }
  if (e.target.matches('[data-layer]')) { S.layers[e.target.dataset.layer] = e.target.checked; saveLayers(); paintScene(); }
});
document.addEventListener('keydown', (e) => {
  if (e.metaKey || e.ctrlKey || e.altKey || e.target.matches('input, select, textarea')) return;
  if (e.key === 'Enter' && e.target.matches('tr[data-act]')) return e.target.click();
});
addEventListener('resize', () => { moveIndicator($('modes')); const tabs = $('right').querySelector('.tabs'); if (tabs) moveIndicator(tabs); });

$('dlg').addEventListener('close', () => { const id = $('dlg').returnValue === 'open' && $('dlg').querySelector('[data-open]')?.dataset.open; if (id) {
  getJson('/api/networks/imported/' + encodeURIComponent(id) + '/accept', { method: 'POST' }).then((model) => {
    NETWORKS[id] = { label: model.name };
    Project.networkImported(id);
  }).catch((error) => toast(error.message, 'bad'));
} });
getJson('/api/networks/imported/list').then((j) => { j.networks.forEach((n) => { NETWORKS[n.id] = { label: n.name }; }); renderTop(); }).catch(() => {});
applyStatic();
window.addEventListener('gridform-lang', applyStatic);
Checks.init({ S, patientJson, devices, render: (animate) => renderRight(animate) });
const ctx = { S, idx: () => IDX, networks: NETWORKS, samples: SAMPLE_FILE, set, renderAll, renderLeft, loadNetwork, toast, busy, patientJson, decisions: Decisions, viewChanged,
  importNetwork: () => $('netfile').click() };
Decisions.init(ctx); Reference.init(ctx); Project.init(ctx); Account.init(ctx);
Lang.init(); window.addEventListener('gridform-lang', () => renderAll());
// Initial navigation and network loading follow the account lookup.
