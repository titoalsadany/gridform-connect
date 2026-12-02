const $ = (id) => document.getElementById(id);
const form = $('case-form');
const OPTIONS = { full_power: 'Full power', managed: 'Managed charging', cable: 'Parallel cable', cable_managed: 'Cable + managed charging' };
const STAGES = { today: 'Today', future: 'Future demand' };
const verdicts = { within_limits_all_samples: 'Within sampled limits', mixed_across_samples: 'Depends on demand',
  violation_all_samples: 'Limits exceeded', indeterminate: 'Incomplete' };
const verdictIcon = { within_limits_all_samples: '✓', mixed_across_samples: '±', violation_all_samples: '✗', indeterminate: '?' };
const verdictClass = { within_limits_all_samples: 'ok', mixed_across_samples: 'warn', violation_all_samples: 'bad', indeterminate: 'warn' };
const NUMS = ['vehicles', 'future_vehicles', 'charger_kw', 'energy_kwh', 'managed_kw', 'combined_kw', 'demand_low', 'demand_high', 'cable_cost_eur'];
const MEASURABLE = { demand_low: 'Low demand multiplier', demand_high: 'High demand multiplier', energy_kwh: 'Energy per car',
  windows: 'Parking windows', cable_cost_eur: 'Cable cost' };
const DASH = '—';
const pending = new Set(['queued', 'running']);
const state = { id: null, poll: null, record: null, topology: null, topos: new Map(), sel: {}, view: 'today', picked: new Set(), runs: [] };
const num = (n, digits = 2) => n === null || n === undefined || Number.isNaN(Number(n)) ? DASH
  : new Intl.NumberFormat('en', { maximumFractionDigits: digits }).format(n);
const fixed = (n, d) => new Intl.NumberFormat('en', { minimumFractionDigits: d, maximumFractionDigits: d }).format(n);
const esc = (x) => String(x ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
const optName = (o) => OPTIONS[o] || (o ? String(o).replaceAll('_', ' ') : DASH);
const when = (iso) => iso ? new Date(iso).toLocaleString('en-GB', { dateStyle: 'medium', timeStyle: 'short' }) : DASH;
const mark = (ok, what) => '<span class="state ' + (ok === true ? 'ok' : ok === false ? 'bad' : 'warn') + '">' +
  (ok === true ? '✓' : ok === false ? '✗' : '?') + ' ' + what + '</span>';
const say = (text) => { $('status').textContent = text; };

async function api(path, options) {
  const res = await fetch(path, options);
  const data = await res.json();
  if (!res.ok) throw new Error(data.error?.details?.[0]?.message || data.error?.message || data.detail || 'The request failed.');
  return data;
}
const post = (data) => ({ method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) });
function topology(id) {
  if (!state.topos.has(id)) {
    const request = api('/api/networks/' + encodeURIComponent(id) + '/topology');
    request.catch(() => state.topos.delete(id));
    state.topos.set(id, request);
  }
  return state.topos.get(id);
}

// Binding limit: "Cable line_4 · 112.0 % / 100.0 % · −12.0 pp" (voltage in p.u.)
function bindingParts(b) {
  if (!b || b.value === undefined || b.limit === undefined) return null;
  const volt = b.unit === 'pu';
  const unit = volt ? ' p.u.' : ' %';
  const d = volt ? 3 : 1;
  const what = b.kind === 'line_loading' ? 'Cable ' + b.element : b.kind === 'transformer_loading' ? 'Transformer ' + b.element
    : 'Voltage ' + b.element + (b.kind === 'voltage_high' ? ' (max)' : ' (min)');
  const m = Number(b.margin);
  return { what, values: fixed(b.value, d) + unit + ' / ' + fixed(b.limit, d) + unit,
    margin: (m < 0 ? '−' : '+') + fixed(Math.abs(m), d) + (volt ? ' p.u.' : ' pp'), ok: m >= 0 };
}
const bindingText = (b) => { const p = bindingParts(b); return p ? p.what + ' · ' + p.values + ' · ' + p.margin : DASH; };
function bindingHtml(b) {
  const p = bindingParts(b);
  if (!p) return '<span class="muted">' + DASH + '</span>';
  return mark(p.ok, p.ok ? 'Within limit' : 'Limit exceeded') + ' <span class="bind-label">' + esc(bindingText(b)) + '</span>';
}

// ---------- Diagram (inline SVG) ----------
function svgDiagram(model, point, { binding = null, cable = false, prefix = 'dg', title = 'Feeder diagram', width = 640 } = {}) {
  const W = Math.round(Math.max(340, Math.min(720, width))), H = 270;
  const selected = model.buses.find((b) => b.id === point);
  const visible = model.buses.filter((b) => !selected || b.feeder === selected.feeder || b.kind === 'station' || b.kind === 'source');
  const xs = visible.map((b) => b.x), ys = visible.map((b) => b.y);
  const minX = Math.min(...xs), maxX = Math.max(...xs), minY = Math.min(...ys), maxY = Math.max(...ys);
  const scale = Math.min((W - 120) / (maxX - minX || 1), (H - 150) / (maxY - minY || 1));
  const ox = (W - (maxX - minX) * scale) / 2, oy = 92 + ((H - 150) - (maxY - minY) * scale) / 2;
  const xy = new Map(visible.map((b) => [b.id, [ox + (b.x - minX) * scale, oy + (maxY - b.y) * scale]]));
  const station = visible.find((b) => b.kind === 'station');
  const source = visible.find((b) => b.kind === 'source');
  const out = [];
  const desc = ['Feeder from the substation to ' + point + '. Charger at ' + point + '.'];
  if (source && station) {
    const [a, b] = xy.get(source.id), [c, d] = xy.get(station.id);
    out.push('<line class="mv" x1="' + a + '" y1="' + b + '" x2="' + c + '" y2="' + d + '"/>');
  }
  const lines = model.lines.filter((l) => xy.has(l.from) && xy.has(l.to));
  for (const l of lines) {
    const [a, b] = xy.get(l.from), [c, d] = xy.get(l.to);
    out.push('<line class="ln" data-line="' + esc(l.id) + '" x1="' + a + '" y1="' + b + '" x2="' + c + '" y2="' + d + '"/>');
  }
  const [px, py] = xy.get(point) || [W / 2, H / 2];
  const [sx, sy] = station ? xy.get(station.id) : [px, py];
  if (cable && station) {
    const cx = (sx + px) / 2, cy = Math.min(sy, py) - 92;
    out.push('<path class="new-cable" data-new-cable="" d="M' + sx + ' ' + sy + ' Q' + cx + ' ' + cy + ' ' + px + ' ' + py + '"/>' +
      '<text class="lbl cable-lbl" x="' + cx + '" y="' + (cy / 2 + Math.min(sy, py) / 2 - 8) + '" text-anchor="middle">New parallel cable</text>');
    desc.push('A new parallel cable runs from the substation to ' + point + '.');
  }
  // Binding element highlight and its label
  let anchor = null;
  const p = bindingParts(binding);
  if (p) {
    const cls = p.ok ? 'ok' : 'bad';
    const line = lines.find((l) => l.id === binding.element);
    if (xy.has(binding.element)) {
      anchor = xy.get(binding.element);
      out.push('<circle class="bind-ring ' + cls + '" data-binding="' + esc(binding.element) + '" cx="' + anchor[0] + '" cy="' + anchor[1] + '" r="13"/>');
    } else if (line) {
      const [a, b] = xy.get(line.from), [c, d] = xy.get(line.to);
      anchor = [(a + c) / 2, (b + d) / 2];
      out.push('<line class="bind-line ' + cls + '" data-binding="' + esc(binding.element) + '" x1="' + a + '" y1="' + b + '" x2="' + c + '" y2="' + d + '"/>');
    } else if (binding.kind === 'transformer_loading' && station) {
      anchor = [sx, sy];
      out.push('<circle class="bind-ring ' + cls + '" data-binding="' + esc(binding.element) + '" cx="' + sx + '" cy="' + sy + '" r="17"/>');
    }
    desc.push('Binding limit: ' + bindingText(binding) + (anchor ? '.' : ' (outside this view).'));
  }
  if (station) {
    out.push('<g class="trafo" aria-hidden="true"><circle cx="' + (sx - 6) + '" cy="' + sy + '" r="9"/><circle cx="' + (sx + 6) + '" cy="' + sy + '" r="9"/></g>' +
      '<text class="lbl" x="' + sx + '" y="' + (sy + 30) + '" text-anchor="middle">Substation</text>');
  }
  for (const bus of visible) {
    if (bus.kind === 'station' || bus.kind === 'source' || bus.id === point) continue;
    const [x, y] = xy.get(bus.id);
    out.push('<circle class="home" cx="' + x + '" cy="' + y + '" r="4"/>');
  }
  out.push('<circle class="point" cx="' + px + '" cy="' + py + '" r="7"/>' +
    '<g class="charger" data-charger="" transform="translate(' + px + ' ' + (py - 42) + ')"><title>Charger at ' + esc(point) + '</title>' +
    '<line x1="0" y1="14" x2="0" y2="35"/><rect x="-12" y="-16" width="24" height="30" rx="5"/>' +
    '<path d="M2 -11 L-6 1 L-1 1 L-3 10 L6 -3 L1 -3 Z"/></g>' +
    '<text class="lbl strong" x="' + (px > W - 100 ? px + 14 : px < 100 ? px - 14 : px) + '" y="' + (py - 66) + '" text-anchor="' +
    (px > W - 100 ? 'end' : px < 100 ? 'start' : 'middle') + '">Charging site · ' + esc(point) + '</text>');
  if (p) {
    const l1 = (p.ok ? '✓ ' : '✗ ') + p.what + (anchor ? '' : ' (outside this view)');
    const l2 = p.values + ' · ' + p.margin;
    const w = Math.max(l1.length, l2.length) * 6.7 + 20;
    const [ax, ay] = anchor || [W / 2, H - 50];
    const x = Math.min(Math.max(ax - w / 2, 6), W - w - 6), y = Math.min(ay + 20, H - 46);
    out.push('<g class="bind-tag ' + (p.ok ? 'ok' : 'bad') + '" transform="translate(' + x + ' ' + y + ')"><rect width="' + w + '" height="40" rx="6"/>' +
      '<text x="10" y="16">' + esc(l1) + '</text><text x="10" y="32">' + esc(l2) + '</text></g>');
  }
  return '<svg viewBox="0 0 ' + W + ' ' + H + '" role="img" aria-labelledby="' + prefix + '-t ' + prefix + '-d">' +
    '<title id="' + prefix + '-t">' + esc(title) + '</title><desc id="' + prefix + '-d">' + esc(desc.join(' ')) + '</desc>' + out.join('') + '</svg>';
}
function drawMap() {
  if (!state.topology) return;
  const point = $('bus').value;
  $('map').innerHTML = svgDiagram(state.topology, point, { prefix: 'pv', title: 'Selected feeder and connection point', width: $('map').clientWidth });
  $('map-label').textContent = 'Feeder view · Selected: ' + point.replaceAll('_', ' ');
}
async function drawResult() {
  const record = state.record;
  const stage = record?.result?.stages?.find((s) => s.stage === state.view);
  const option = stage?.options.find((o) => o.option === state.sel[stage.stage]);
  if (!option || !$('result-diagram')) return;
  const model = await topology(record.result.input.network_id);
  if (state.record !== record || !$('result-diagram')) return;
  $('result-diagram').innerHTML = svgDiagram(model, record.result.input.bus_id, {
    binding: option.binding, cable: option.option.startsWith('cable'), prefix: 'rs', width: $('result-diagram').clientWidth,
    title: STAGES[stage.stage] + ' · ' + optName(option.option) + ' on the feeder' });
  $('diagram-caption').textContent = 'Showing ' + (STAGES[stage.stage] || stage.stage) + ' · ' + optName(option.option) +
    '. Select an option row to change the view.';
}

// ---------- Inputs ----------
const toTime = (h) => { const m = Math.round(Number(h) * 60) % 1440; return String(Math.floor(m / 60)).padStart(2, '0') + ':' + String(m % 60).padStart(2, '0'); };
const fromTime = (s) => { const [h, m] = s.split(':').map(Number); return h + m / 60; };
function setWindows(list) {
  $('windows').replaceChildren(...list.map((w, i) => {
    const li = document.createElement('li');
    li.className = 'window';
    li.innerHTML = '<label>Arrive<input class="w-arrive" type="time" step="900" required value="' + toTime(w.arrive) + '"></label>' +
      '<label>Leave<input class="w-depart" type="time" step="900" required value="' + toTime(w.depart) + '"></label>' +
      '<label class="w-name">Name<input class="w-label" maxlength="40" required value="' + esc(w.label) + '"></label>' +
      '<button type="button" class="w-remove" aria-label="Remove window ' + (i + 1) + '">Remove</button>';
    return li;
  }));
  syncWindows();
}
function syncWindows() {
  const rows = [...$('windows').children];
  rows.forEach((li, i) => { const b = li.querySelector('.w-remove'); b.disabled = rows.length < 2; b.setAttribute('aria-label', 'Remove window ' + (i + 1)); });
  $('add-window').disabled = rows.length >= 4;
}
function syncProv() {
  for (const box of form.querySelectorAll('input[name="measured"]')) {
    const tag = form.querySelector('[data-prov="' + box.value + '"]');
    tag.textContent = box.checked ? 'measured' : 'assumed';
    tag.classList.toggle('measured', box.checked);
  }
}
function collect() {
  const f = form.elements;
  const data = { network_id: f.network_id.value, bus_id: f.bus_id.value };
  const label = f.label.value.trim();
  if (label) data.label = label;
  for (const key of NUMS) data[key] = Number(f[key].value);
  data.windows = [...$('windows').children].map((li) => ({ arrive: fromTime(li.querySelector('.w-arrive').value),
    depart: fromTime(li.querySelector('.w-depart').value), label: li.querySelector('.w-label').value.trim() }));
  data.measured_fields = [...form.querySelectorAll('input[name="measured"]:checked')].map((box) => box.value);
  return data;
}
function restore(input) {
  const f = form.elements;
  for (const key of NUMS) if (input[key] !== undefined && input[key] !== null) f[key].value = input[key];
  f.label.value = input.label || '';
  setWindows(input.windows?.length ? input.windows : [{ arrive: 18, depart: (18 + (input.hours ?? 8)) % 24, label: 'Evening' }]);
  const measured = new Set(input.measured_fields || []);
  for (const box of form.querySelectorAll('input[name="measured"]')) box.checked = measured.has(box.value);
  syncProv();
}
function busOptions(buses, selected) {
  $('bus').replaceChildren(...buses.map((b) => new Option(b.replaceAll('_', ' '), b, false, b === selected)));
}
async function selectNetwork(preferred) {
  const chosen = $('network').value;
  const model = await topology(chosen);
  if ($('network').value !== chosen) return;
  busOptions(model.buses.filter((b) => b.kind === 'home').map((b) => b.id), preferred);
  state.topology = model;
  drawMap();
}

// ---------- Runs panel and comparison ----------
const runName = (run) => run.label || run.input?.label || 'Untitled run';
function decisionText(latest) {
  const parts = ['today', 'future'].filter((s) => latest?.[s]).map((s) => STAGES[s] + ': ' + optName(latest[s].option));
  return parts.length ? 'Decided · ' + parts.join(' · ') : 'No decision yet';
}
async function recent() {
  const runs = await api('/api/planning-cases');
  state.runs = runs;
  const done = new Set(runs.filter((r) => r.state === 'completed').map((r) => r.id));
  state.picked = new Set([...state.picked].filter((id) => done.has(id)));
  $('runs').innerHTML = runs.length ? runs.map((run) => '<li class="run' + (run.id === state.id ? ' current' : '') + '">' +
    '<label class="pick"><input type="checkbox" value="' + esc(run.id) + '"' + (done.has(run.id) ? '' : ' disabled') +
    (state.picked.has(run.id) ? ' checked' : '') + '><span class="sr">Compare ' + esc(runName(run)) + '</span></label>' +
    '<button type="button" class="run-open" data-open="' + esc(run.id) + '"' + (run.id === state.id ? ' aria-current="true"' : '') + '>' +
    '<span class="run-label">' + esc(runName(run)) + '</span><span class="run-meta">' + esc(when(run.started)) + ' · ' + esc(run.state) +
    '</span><span class="run-decision">' + esc(decisionText(run.decision)) + '</span></button></li>').join('')
    : '<li class="hint">No saved runs yet.</li>';
  syncCompare();
}
function syncCompare() {
  const n = state.picked.size;
  $('compare-btn').disabled = n < 2 || n > 3;
  $('runs-hint').textContent = n > 3 ? 'Choose at most three runs.' : n ? n + ' selected. Tick two or three finished runs to compare them.'
    : 'Tick two or three finished runs to compare them.';
}
const windowsText = (input) => input.windows?.length
  ? input.windows.map((w) => toTime(w.arrive) + '–' + toTime(w.depart) + ' ' + w.label).join('; ')
  : input.hours !== undefined && input.hours !== null ? num(input.hours) + ' h from 18:00' : DASH;
const INPUT_ROWS = [['network_id', 'Model'], ['bus_id', 'Connection point'], ['vehicles', 'Vehicles today'], ['future_vehicles', 'Future vehicles'],
  ['charger_kw', 'Max per charger (kW)'], ['energy_kwh', 'Energy per car (kWh)'], ['windows', 'Parking windows'], ['managed_kw', 'Site power cap (kW)'],
  ['combined_kw', 'Cap with new cable (kW)'], ['demand_low', 'Low demand multiplier'], ['demand_high', 'High demand multiplier'],
  ['cable_cost_eur', 'Cable cost (€)'], ['measured_fields', 'Measured inputs']];
function inputValue(input, key) {
  if (key === 'windows') return windowsText(input);
  if (key === 'measured_fields') return input.measured_fields ? input.measured_fields.map((k) => MEASURABLE[k] || k).join(', ') || 'None' : DASH;
  const v = input[key];
  return v === undefined || v === null ? DASH : typeof v === 'number' ? num(v, 3) : String(v);
}
function renderCompare(cases) {
  const rows = [];
  const row = (head, values) => {
    const differ = new Set(values).size > 1;
    rows.push('<tr' + (differ ? ' class="diff"' : '') + '><th scope="row">' + esc(head) + (differ ? ' <span class="diff-mark">≠ differs</span>' : '') +
      '</th>' + values.map((v) => '<td>' + esc(v) + '</td>').join('') + '</tr>');
  };
  const section = (title) => rows.push('<tr class="group"><th scope="rowgroup" colspan="' + (cases.length + 1) + '">' + esc(title) + '</th></tr>');
  section('Inputs');
  row('Run label', cases.map((c) => c.label || DASH));
  for (const [key, head] of INPUT_ROWS) row(head, cases.map((c) => inputValue(c.input || {}, key)));
  for (const stage of ['today', 'future']) {
    const per = cases.map((c) => c.stages?.find((s) => s.stage === stage));
    section(STAGES[stage]);
    row('Recommendation', per.map((s) => !s?.recommendation ? DASH : s.recommendation.option ? optName(s.recommendation.option) : 'No option passes'));
    row('Binding limit', per.map((s) => bindingText(s?.binding)));
    for (const key of Object.keys(OPTIONS)) {
      row(optName(key), per.map((s) => {
        const o = s?.options?.find((x) => x.option === key);
        if (!o) return DASH;
        return (verdictIcon[o.status] || '?') + ' ' + (verdicts[o.status] || DASH) + ' · energy ' + (o.service_met === true ? '✓' : o.service_met === false ? '✗' : DASH);
      }));
    }
    row('Investment (recommended, assumed)', per.map((s) => {
      const chosen = s?.recommendation?.option && s.options?.find((o) => o.option === s.recommendation.option);
      return !chosen ? DASH : chosen.investment_eur ? '€' + num(chosen.investment_eur, 0) : 'None';
    }));
    row('Decision', cases.map((c) => c.decision?.[stage] ? optName(c.decision[stage].option) : DASH));
  }
  const view = $('compare-view');
  view.innerHTML = '<div class="compare-head"><h3 id="compare-title" tabindex="-1">Compare runs</h3><button type="button" id="compare-close">Close comparison</button></div>' +
    '<p class="hint">Rows marked “≠ differs” are not the same in every run.</p><div class="table-scroll" tabindex="0" aria-label="Run comparison">' +
    '<table class="compare"><thead><tr><th scope="col">Field</th>' + cases.map((c) => '<th scope="col">' + esc(c.label || 'Untitled run') +
    '<small>' + esc(when(c.started)) + '</small></th>').join('') + '</tr></thead><tbody>' + rows.join('') + '</tbody></table></div>' +
    '<p class="hint">Costs are planning assumptions, not quotes.</p>';
  view.hidden = false;
  $('compare-close').onclick = () => { view.hidden = true; view.replaceChildren(); $('compare-btn').focus(); };
  $('compare-title').focus();
}

// ---------- Results ----------
function verdictCard(stage, record) {
  const rec = stage.recommendation;
  const chosen = record.decisions?.latest?.[stage.stage];
  const recOption = rec?.option && stage.options.find((o) => o.option === rec.option);
  const head = !rec ? '<p class="rec-name">' + DASH + '</p><p class="reason muted">This saved run has no recommendation.</p>'
    : rec.option ? '<p class="rec-name">' + mark(true, '') + esc(optName(rec.option)) + '</p><p class="reason">' + esc(rec.reason) + '</p>'
      : '<p class="rec-name none">' + mark(false, '') + 'No option passes</p><p class="reason">' + esc(rec.reason) + '</p>';
  return '<article class="verdict" data-stage="' + esc(stage.stage) + '"><p class="eyebrow">' + esc(STAGES[stage.stage] || stage.stage) +
    ' · ' + num(stage.vehicles, 0) + ' vehicles · Recommendation</p>' + head +
    '<dl><div><dt>Binding limit' + (stage.binding?.option ? ' · ' + esc(optName(stage.binding.option)) : '') + '</dt><dd class="binding">' +
    bindingHtml(stage.binding) + '</dd></div>' +
    (recOption ? '<div><dt>Headroom with ' + esc(optName(recOption.option)) + '</dt><dd>' + bindingHtml(recOption.binding) + '</dd></div>' : '') +
    '<div><dt>Your decision</dt><dd class="decision">' + (chosen ? mark(true, esc(optName(chosen.option))) : 'Not decided yet') + '</dd></div></dl></article>';
}
function scenarioHtml(stage) {
  const option = state.sel[stage.stage];
  const g = stage.scenario_grid;
  const m = g?.options?.[option];
  const title = '<h4>Which assumptions pass · ' + esc(optName(option)) + '</h4>';
  if (!m) return title + '<p class="muted">' + DASH + ' Not in this saved run.</p>';
  return title + '<div class="table-scroll" tabindex="0" aria-label="Scenario grid"><table class="scen-table"><thead><tr><th scope="col">Demand</th>' +
    g.windows.map((w) => '<th scope="col">' + esc(w) + '</th>').join('') + '</tr></thead><tbody>' +
    m.map((cells, i) => '<tr><th scope="row">× ' + num(g.demand[i], 3) + '</th>' + cells.map((c) => '<td class="cell">' +
      mark(c.grid_ok, 'Grid') + mark(c.energy_met, 'Energy') + '</td>').join('') + '</tr>').join('') + '</tbody></table></div>';
}
function optionRows(stage, record) {
  const chosen = record.decisions?.latest?.[stage.stage]?.option;
  const rec = stage.recommendation?.option;
  return stage.options.map((o) => {
    const selected = state.sel[stage.stage] === o.option;
    const progress = o.requested_kwh_per_car ? Math.min(100, Math.round(100 * o.delivered_kwh_per_car / o.requested_kwh_per_car)) : 0;
    const b = bindingParts(o.binding);
    return '<tr data-option="' + esc(o.option) + '" data-stage="' + esc(stage.stage) + '" class="' + (selected ? 'sel' : '') + '">' +
      '<th scope="row"><button type="button" class="opt-btn" data-select="' + esc(o.option) + '" data-stage="' + esc(stage.stage) + '" aria-pressed="' +
      selected + '">' + esc(optName(o.option)) + '</button><small>' + num(o.power_kw) + ' kW peak</small>' +
      (o.option === rec ? '<span class="tag rec">★ Recommended</span>' : '') + '</th>' +
      '<td><span class="pill ' + (verdictClass[o.grid?.status] || '') + '">' + (verdictIcon[o.grid?.status] || '?') + ' ' +
      esc(verdicts[o.grid?.status] || DASH) + '</span></td>' +
      '<td>' + (b ? mark(b.ok, esc(b.what)) + '<small>' + esc(b.values + ' · ' + b.margin) + '</small>' : DASH) + '</td>' +
      '<td class="n">' + num(o.delivered_kwh_per_car) + ' / ' + num(o.requested_kwh_per_car) +
      '<div class="bar" aria-hidden="true"><span style="width:' + progress + '%"></span></div>' +
      '<small>' + (o.service_met ? '✓ Target met' : '✗ Energy shortfall') + '</small></td>' +
      '<td class="n">' + (o.investment_eur === null || o.investment_eur === undefined ? DASH : '€' + num(o.investment_eur)) + '</td>' +
      '<td>' + (chosen === o.option ? '<span class="state ok chosen">✓ Chosen</span>'
        : '<button type="button" class="choose" data-choose="' + esc(o.option) + '" data-stage="' + esc(stage.stage) + '">Choose this option</button>') + '</td></tr>';
  }).join('');
}
function historyHtml(record, stage) {
  const list = (record.decisions?.history || []).filter((d) => d.stage === stage);
  if (!list.length) return '<p class="muted history-empty">No decision recorded yet.</p>';
  return '<ol class="history" reversed>' + list.slice().reverse().map((d) => '<li><strong>' + esc(optName(d.option)) + '</strong> · ' +
    esc(when(d.created)) + ' · ' + esc(d.actor || DASH) + (d.note ? '<br>' + esc(d.note) : '') + '</li>').join('') + '</ol>';
}
function evidence(grid, name) {
  const rows = (grid?.cases || []).map((c) => {
    const k = c.constraint;
    const unit = k?.kind?.startsWith('voltage') ? ' p.u.' : ' %';
    return '<tr><td>' + esc(String(c.scenario ?? DASH).replaceAll('_', ' ')) + '</td><td>× ' + num(c.demand, 3) + '</td><td>' +
      (c.within_limits === true ? '✓ Within' : c.within_limits === false ? '✗ Exceeded' : '? Incomplete') + '</td><td>' +
      (k ? esc(k.element) + ' · ' + num(k.value, 4) + unit + ' / ' + num(k.limit, 4) + unit : DASH) + '</td></tr>';
  }).join('');
  return '<details><summary>' + esc(name) + '</summary><p>' + esc(grid?.next_information || DASH) + '</p><div class="table-scroll">' +
    '<table><thead><tr><th>Scenario</th><th>Demand</th><th>Result</th><th>Controlling element · actual / limit</th></tr></thead>' +
    '<tbody>' + rows + '</tbody></table></div><p>Study hash <code>' + esc(grid?.hash || DASH) + '</code></p></details>';
}
function stageSection(stage, record) {
  const id = 'st-' + stage.stage;
  return '<section class="stage" data-stage="' + esc(stage.stage) + '" aria-labelledby="' + id + '"><h3 id="' + id + '">' +
    esc(STAGES[stage.stage] || stage.stage) + ' · ' + num(stage.vehicles, 0) + ' vehicles · options</h3>' +
    '<div class="table-scroll" tabindex="0" aria-label="' + esc(STAGES[stage.stage]) + ' options"><table class="options"><thead><tr><th>Option</th><th>Grid</th>' +
    '<th>Binding limit</th><th class="n">kWh per car</th><th class="n">Cable cost (assumed)</th><th>Decision</th></tr></thead><tbody>' +
    optionRows(stage, record) + '</tbody></table></div>' +
    '<p class="hint">Costs are planning assumptions, not quotes.</p>' +
    '<div class="scen" data-stage="' + esc(stage.stage) + '">' + scenarioHtml(stage) + '</div>' +
    '<div class="decide"><label>Decision note (optional)<input class="note" data-stage="' + esc(stage.stage) + '" maxlength="2000" ' +
    'placeholder="Why this option?"></label><h4>Decision history</h4><div class="hist" data-stage="' + esc(stage.stage) + '">' +
    historyHtml(record, stage.stage) + '</div></div>' +
    stage.options.map((o) => evidence(o.grid, optName(o.option) + ' · calculated evidence')).join('') + '</section>';
}
function render(record) {
  const result = record.result;
  const stages = result.stages || [];
  for (const s of stages) {
    if (!s.options.some((o) => o.option === state.sel[s.stage])) state.sel[s.stage] = s.recommendation?.option || s.binding?.option || s.options[0]?.option;
  }
  if (!stages.some((s) => s.stage === state.view)) state.view = stages[0]?.stage;
  const sensitive = stages.flatMap((stage) => stage.options).some((o) => o.grid?.status === 'mixed_across_samples');
  const measured = Object.entries(result.input_provenance || {}).filter(([, v]) => v === 'measured').map(([k]) => MEASURABLE[k] || k);
  const input = result.input || {};
  $('results').innerHTML = '<div class="verdicts">' + stages.map((s) => verdictCard(s, record)).join('') + '</div>' +
    '<figure class="map result-map"><div id="result-diagram" class="diagram"></div><figcaption id="diagram-caption"></figcaption></figure>' +
    '<p class="notice"><strong>Before chargers:</strong> ' + esc(verdicts[result.baseline?.status] || DASH) + ' · ' + esc(bindingText(result.baseline?.binding)) + '</p>' +
    '<p class="muted meta">' + (input.label ? '<strong>' + esc(input.label) + '</strong> · ' : '') + 'Model <code>' + esc(input.network_id) +
    '</code> · Connection point <code>' + esc(input.bus_id) + '</code> · Windows: ' + esc(windowsText(input)) + ' · Measured inputs: ' +
    esc(result.input_provenance ? measured.join(', ') || 'none (all assumed)' : DASH) + '</p>' +
    (sensitive ? '<p class="notice warn"><strong>Verify coincident demand.</strong> At least one option changes verdict across the sampled assumptions.</p>' : '') +
    stages.map((s) => stageSection(s, record)).join('') + evidence(result.baseline, 'Existing grid · calculated evidence') +
    '<details><summary>Assumptions and scope</summary><ul>' + (result.assumptions || []).map((a) => '<li>' + esc(a) + '</li>').join('') + '</ul></details>' +
    '<section class="review"><h3>Review record</h3><ul>' + (record.reviews || []).map((r) => '<li><strong>' +
      (r.decision === 'checked' ? 'Checked' : 'Needs changes') + ' · ' + esc(r.actor) + '</strong> · ' +
      esc(when(r.created)) + '<br>' + esc(r.note) + '</li>').join('') +
    '</ul><form id="review-form"><label>Review result<select name="decision"><option value="checked">Checked</option>' +
    '<option value="needs_changes">Needs changes</option></select></label><label>Review note<textarea required minlength="3" maxlength="2000" name="note" rows="2"></textarea></label>' +
    '<button type="submit">Save review note</button></form></section>' +
    '<div class="actions"><button type="button" data-act="pdf" data-lang="de" lang="de">Netzanschlussstudie (PDF, DE)</button>' +
    '<button type="button" data-act="pdf" data-lang="en">Connection study (PDF, EN)</button>' +
    '<button type="button" data-act="download">Download evidence JSON</button><button type="button" data-act="print">Print page</button></div>';
  $('review-form').onsubmit = async (event) => {
    event.preventDefault();
    const button = event.currentTarget.querySelector('button');
    button.disabled = true;
    try {
      const saved = await api('/api/planning-cases/' + record.id + '/review', post(Object.fromEntries(new FormData(event.currentTarget))));
      if (state.id === record.id) { state.record = saved; render(saved); }
      say('Review note saved for this study.');
    } catch (error) { say(error.message); button.disabled = false; }
  };
  drawResult().catch(showError);
}
function select(stageKey, option) {
  const stage = state.record?.result?.stages?.find((s) => s.stage === stageKey);
  if (!stage) return;
  state.sel[stageKey] = option;
  state.view = stageKey;
  for (const tr of $('results').querySelectorAll('tr[data-stage="' + stageKey + '"]')) {
    const on = tr.dataset.option === option;
    tr.classList.toggle('sel', on);
    tr.querySelector('.opt-btn').setAttribute('aria-pressed', String(on));
  }
  $('results').querySelector('.scen[data-stage="' + stageKey + '"]').innerHTML = scenarioHtml(stage);
  drawResult().catch(showError);
}
async function choose(stageKey, option, button) {
  const record = state.record;
  const note = $('results').querySelector('.note[data-stage="' + stageKey + '"]')?.value.trim();
  button.disabled = true;
  try {
    const saved = await api('/api/planning-cases/' + record.id + '/decision', post({ stage: stageKey, option, ...(note ? { note } : {}) }));
    if (state.id !== record.id) return;
    state.record = saved;
    render(saved);
    say('Decision saved: ' + STAGES[stageKey] + ' → ' + optName(option) + '.');
    $('results').querySelector('.opt-btn[data-stage="' + stageKey + '"][data-select="' + option + '"]')?.focus();
    recent().catch(() => {});
  } catch (error) { say(error.message); button.disabled = false; }
}
async function pdf(lang) {
  const id = state.record.id;
  const res = await fetch('/api/planning-cases/' + encodeURIComponent(id) + '/report.pdf?lang=' + lang);
  if (res.status === 404) {
    say(lang === 'de' ? 'The German study PDF is not available yet.' : 'The English study PDF is not available yet.');
    return;
  }
  if (!res.ok) throw new Error('The study PDF could not be created.');
  download(await res.blob(), 'gridform-study-' + id + '-' + lang + '.pdf');
}
function download(blob, name) {
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
$('results').onclick = (event) => {
  const t = event.target;
  const act = t.closest('[data-act]');
  if (act?.dataset.act === 'pdf') { pdf(act.dataset.lang).catch(showError); return; }
  if (act?.dataset.act === 'download') {
    download(new Blob([JSON.stringify(state.record, null, 2)], { type: 'application/json' }), 'gridform-study-' + state.record.id + '.json');
    return;
  }
  if (act?.dataset.act === 'print') {
    const closed = [...$('results').querySelectorAll('details:not([open])')];
    closed.forEach((detail) => { detail.open = true; });
    window.print();
    closed.forEach((detail) => { detail.open = false; });
    return;
  }
  const pick = t.closest('[data-choose]');
  if (pick) { choose(pick.dataset.stage, pick.dataset.choose, pick); return; }
  const row = t.closest('tr[data-option]');
  if (row && !t.closest('input, a, summary') && (t.closest('[data-select]') || !t.closest('button'))) select(row.dataset.stage, row.dataset.option);
};

// ---------- Loading runs ----------
async function load(id, restoreInputs = false) {
  clearTimeout(state.poll);
  if (state.id !== id) { state.sel = {}; state.view = 'today'; }
  state.id = id;
  const record = await api('/api/planning-cases/' + id);
  if (state.id !== id) return;
  state.record = record;
  history.replaceState(null, '', '#run=' + id);
  if (restoreInputs) {
    const validNetwork = Array.from($('network').options).some((option) => option.value === record.input.network_id);
    restore(record.input);
    if (validNetwork) { $('network').value = record.input.network_id; await selectNetwork(record.input.bus_id); }
    if (state.id !== id) return;
  }
  const waiting = pending.has(record.state);
  $('run').disabled = waiting;
  $('cancel').hidden = !waiting;
  say({ queued: 'Your study is queued.', running: 'Calculating the grid options and charging service…',
    completed: 'Comparison finished. The recommendation for each stage is at the top.', cancelled: 'Study cancelled.',
    failed: record.error || 'Calculation failed.' }[record.state]);
  if (waiting) state.poll = setTimeout(() => load(id).catch(showError), 800);
  else if (record.result) render(record);
  else $('results').replaceChildren();
  if (!waiting) recent().catch(() => {});
}
function showError(error) {
  say(error.message);
  $('cancel').hidden = true;
  $('run').disabled = false;
}
$('bus').onchange = drawMap;
let resizing = null;
let lastWidth = window.innerWidth;
window.addEventListener('resize', () => {
  if (window.innerWidth === lastWidth) return;
  lastWidth = window.innerWidth;
  clearTimeout(resizing);
  resizing = setTimeout(() => { drawMap(); drawResult().catch(() => {}); }, 150);
});
$('network').onchange = () => selectNetwork().catch(showError);
$('runs').onclick = (event) => {
  const open = event.target.closest('[data-open]');
  if (!open) return;
  $('results').replaceChildren();
  load(open.dataset.open, true).catch(showError);
};
$('runs').onchange = (event) => {
  const box = event.target.closest('input[type="checkbox"]');
  if (!box) return;
  if (box.checked) state.picked.add(box.value); else state.picked.delete(box.value);
  syncCompare();
};
$('compare-btn').onclick = async () => {
  try {
    const data = await api('/api/planning-cases/compare?ids=' + [...state.picked].map(encodeURIComponent).join(','));
    renderCompare(data.cases);
  } catch (error) { say(error.message); }
};
$('add-window').onclick = () => {
  const rows = [...$('windows').children];
  if (rows.length >= 4) return;
  setWindows([...collect().windows, { arrive: 7, depart: 17, label: 'Window ' + (rows.length + 1) }]);
  $('windows').lastElementChild.querySelector('input').focus();
};
$('windows').onclick = (event) => {
  const remove = event.target.closest('.w-remove');
  if (!remove || $('windows').children.length < 2) return;
  const li = remove.closest('li');
  const next = li.nextElementSibling || li.previousElementSibling;
  li.remove();
  syncWindows();
  next.querySelector('.w-remove').disabled ? $('add-window').focus() : next.querySelector('.w-remove').focus();
  form.oninput();
};
$('cancel').onclick = async () => {
  const id = state.id;
  try { await api('/api/planning-cases/' + id + '/cancel', { method: 'POST' }); if (state.id === id) await load(id); }
  catch (error) { showError(error); }
};
form.onchange = syncProv;
form.oninput = () => {
  if (state.record?.state === 'completed') say('Inputs changed. The displayed result is from the saved run.');
};
form.onsubmit = async (event) => {
  event.preventDefault();
  $('run').disabled = true;
  try {
    const job = await api('/api/planning-cases', post(collect()));
    $('results').replaceChildren();
    await load(job.id);
  } catch (error) { showError(error); }
};
(async () => {
  try {
    $('run').disabled = true;
    setWindows([{ arrive: 18, depart: 2, label: 'Evening' }]);
    // Establish the local workspace cookie before sending parallel requests.
    const { networks } = await api('/api/networks');
    const uploaded = await api('/api/networks/imported/list');
    const supported = networks.filter((n) => ['five_house_v1', 'simbench_rural3_v1', 'simbench_urban6_v1'].includes(n.id));
    $('network').replaceChildren(...[...supported, ...uploaded.networks].map((n) => new Option(n.name, n.id)));
    $('network').value = 'five_house_v1';
    await selectNetwork('house_5');
    const saved = /^#run=([\w-]+)$/.exec(location.hash)?.[1];
    if (saved) {
      try { await load(saved, true); } catch { history.replaceState(null, '', location.pathname); state.id = null; await recent(); }
    } else await recent();
    $('run').disabled = pending.has(state.record?.state);
  } catch (error) { showError(error); }
})();
