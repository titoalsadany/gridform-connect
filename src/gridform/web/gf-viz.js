// Formatting and SVG charts. Pure functions: data in, markup out.
import { t, getLang } from './gf-i18n.js';

export const esc = (x) => String(x).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const minus = (s) => s.replace('-', '−');
// Decimal comma in German; everything below formats through these two.
export const dec = (s) => (getLang() === 'de' ? String(s).replace('.', ',') : String(s));
export const fix = (v, n) => dec(minus(Number(v).toFixed(n)));
export const pu = (v) => fix(v, 3);
// Within 0.01 p.u. of a limit, 3 decimals can round across it (0.8998 reads 0.900): show 4 there.
export const puDigits = (v, lo, hi) => (Math.abs(v - lo) <= 0.01 + 1e-9 || Math.abs(v - hi) <= 0.01 + 1e-9 ? 4 : 3);
export const puAt = (v, lo, hi) => fix(v, puDigits(v, lo, hi));
export const pct = (v) => fix(v, 1) + ' %';
export const signed = (v, n = 2) => (v > 0 ? '+' : '') + fix(v, n);
export const kw = (v) => `${dec(+Number(v).toFixed(1))} kW`;

export function busName(id) {
  const m = /^(home|house)_(\d+)$/.exec(id);
  if (m) return m[1] === 'home' ? t('Home {n}', { n: m[2] }) : t('House {n}', { n: m[2] });
  if (id === 'station_lv' || id === 'lv_bus') return t('Substation busbar');
  if (id === 'station_mv' || id === 'source') return t('20 kV supply');
  const n = /^node_(\d+)$/.exec(id);
  return n ? t('Cable joint {n}', { n: n[1] }) : id;
}

export const TONE = { ok: '#3DE0BE', check: '#F5B454', bad: '#FF7A6B', muted: '#8FA29F', text: '#E4ECEA', line: '#212C30' };

// Voltage along the path from the substation to one point.
// points: [{d, vb, vp}] distance in metres, baseline and proposed voltage in p.u.
// Outside a limit, for one element of a compact case (kind 'V' bus, 'L' line, 'T' transformer; i its index): from
// the server's flags on the unrounded values where the case has them (out), else from the rounded values it shows.
export function outside(c, kind, i, L) {
  if (c.out) return c.out[kind].includes(i);
  const v = kind === 'T' ? c.T : c[kind][i];
  return kind === 'V' ? v < L.min_voltage_pu || v > L.max_voltage_pu : v > (kind === 'L' ? L.max_line_loading_percent : L.max_transformer_loading_percent);
}
export function profileChart(points, limits, opts = {}) {
  const W = 360, H = 168, L = 40, R = 14, T = 12, B = 30;
  const vals = points.flatMap((p) => [p.vb, p.vp]);
  let lo = Math.min(...vals) - 0.004, hi = Math.max(...vals) + 0.004;
  const show = [];
  for (const [v, name] of [[limits.min_voltage_pu, 'lo'], [limits.max_voltage_pu, 'hi']]) {
    if (v > lo - 0.025 && v < hi + 0.025) { show.push(v); lo = Math.min(lo, v - 0.003); hi = Math.max(hi, v + 0.003); }
  }
  const dmax = Math.max(1, ...points.map((p) => p.d));
  const x = (d) => L + (d / dmax) * (W - L - R);
  const y = (v) => T + ((hi - v) / (hi - lo)) * (H - T - B);
  const line = (k) => points.map((p) => `${x(p.d).toFixed(1)},${y(p[k]).toFixed(1)}`).join(' ');
  const out = (v) => v < limits.min_voltage_pu || v > limits.max_voltage_pu;
  const ticks = [];
  const step = dmax > 600 ? 200 : dmax > 250 ? 100 : 50;
  for (let d = 0; d <= dmax + 1; d += step) ticks.push(d);
  const yt = [lo + 0.002, (lo + hi) / 2, hi - 0.002];
  return `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(opts.label || t('Voltage along the cable path'))}">
  ${yt.map((v) => `<path d="M${L},${y(v)}H${W - R}" class="grid"/><text x="${L - 6}" y="${y(v) + 3}" text-anchor="end" class="ax">${fix(v, 3)}</text>`).join('')}
  ${show.map((v) => `<path d="M${L},${y(v)}H${W - R}" class="limit"/><text x="${W - R}" y="${y(v) - 4}" text-anchor="end" class="limit-t">${t('limit {v}', { v: fix(v, 2) })}</text>`).join('')}
  <polyline points="${line('vb')}" class="series-base"/>
  <polyline points="${line('vp')}" class="series-prop"/>
  ${points.map((p) => out(p.vp)
    ? `<rect x="${x(p.d) - 3.5}" y="${y(p.vp) - 3.5}" width="7" height="7" class="pt-bad"/>`
    : `<circle cx="${x(p.d)}" cy="${y(p.vp)}" r="2.6" class="pt"/>`).join('')}
  ${ticks.map((d) => `<text x="${x(d)}" y="${H - 12}" text-anchor="middle" class="ax">${d}</text>`).join('')}
  <text x="${W - R}" y="${H - 1}" text-anchor="end" class="ax">${t('metres from substation')}</text>
  </svg>`;
}

// Margin to a limit before and after the request. All values in the same unit.
export function marginBar(before, after, unit) {
  const W = 360, H = 46, pad = 6;
  const lo = Math.min(0, after, before), hi = Math.max(0, after, before);
  const span = hi - lo || 1;
  const x = (v) => pad + ((v - lo) / span) * (W - 2 * pad);
  const seg = (a, b, cls) => `<rect x="${Math.min(x(a), x(b))}" y="10" width="${Math.max(1, Math.abs(x(b) - x(a)))}" height="14" class="${cls}"/>`;
  let bars = '';
  if (after >= 0) bars = seg(0, after, 'm-left') + seg(after, before, 'm-used');
  else bars = seg(Math.max(0, Math.min(before, 0)), before, 'm-used') + seg(after, 0, 'm-short') + (before > 0 ? seg(0, before, 'm-used') : '');
  return `<svg class="chart" viewBox="0 0 ${W} ${H}" aria-hidden="true">
  <rect x="${pad}" y="10" width="${W - 2 * pad}" height="14" class="m-track"/>${bars}
  <path d="M${x(0)},4V30" class="limit"/><text x="${x(0)}" y="42" text-anchor="middle" class="limit-t">${t('limit')}</text>
  </svg>`;
}

// Every home's capacity, sorted, as a dense bar strip with two threshold lines.
export function capacityStrip(items, cap, thresholds, classOf, selected) {
  const W = 360, H = 112, T = 8, B = 20;
  const n = items.length, bw = (W - 2) / n;
  const y = (v) => T + (1 - Math.min(v, cap) / cap) * (H - T - B);
  return `<svg class="chart strip" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(t('Capacity of every connection point, lowest first'))}">
  ${items.map((it, i) => `<rect data-act="cap-pick" data-bus="${esc(it.bus)}" x="${(1 + i * bw).toFixed(2)}" y="${y(it.v).toFixed(1)}" width="${Math.max(0.6, bw - 0.6).toFixed(2)}" height="${(H - B - y(it.v)).toFixed(1)}" fill="${classOf(it.v).color}" class="${it.bus === selected ? 'sel' : ''}"/>`).join('')}
  ${thresholds.map((t) => `<path d="M0,${y(t)}H${W}" class="limit soft"/><text x="${W - 2}" y="${y(t) - 3}" text-anchor="end" class="ax">${t} kW</text>`).join('')}
  <text x="1" y="${H - 5}" class="ax">${t('lowest')}</text><text x="${W - 1}" y="${H - 5}" text-anchor="end" class="ax">${t('highest · {n} homes', { n })}</text>
  </svg>`;
}

// One day in quarter-hours. series: [{key, label, values: number[96], bad?: boolean[96]}]; band: {lo, hi} limits in the same unit.
export function dayChart(series, band, opts = {}) {
  const W = 480, H = 200, L = 42, R = 12, T = 12, B = 30, n = series[0].values.length;
  const all = series.flatMap((s) => s.values);
  let lo = Math.min(...all), hi = Math.max(...all);
  const pad = Math.max((hi - lo) * 0.12, opts.minPad ?? 0.003);
  lo -= pad; hi += pad;
  const show = [];
  for (const v of [band?.lo, band?.hi]) if (v != null && v > lo - (hi - lo) * 0.6 && v < hi + (hi - lo) * 0.6) { show.push(v); lo = Math.min(lo, v - pad * 0.5); hi = Math.max(hi, v + pad * 0.5); }
  const x = (i) => L + (i / (n - 1)) * (W - L - R), y = (v) => T + ((hi - v) / (hi - lo)) * (H - T - B);
  const d = opts.digits ?? 3;
  const yt = [lo + (hi - lo) * 0.08, (lo + hi) / 2, hi - (hi - lo) * 0.08];
  const marks = series.filter((s) => s.bad).flatMap((s) => s.values.map((v, i) => (s.bad[i] ? `<rect x="${(x(i) - 2.5).toFixed(1)}" y="${(y(v) - 2.5).toFixed(1)}" width="5" height="5" class="pt-bad"/>` : '')));
  return `<svg class="chart day" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(opts.label || t('Values over one day'))}">
  ${opts.window ? `<rect x="${x(opts.window[0])}" y="${T}" width="${Math.max(2, x(opts.window[1]) - x(opts.window[0]))}" height="${H - T - B}" class="win"/>` : ''}
  ${yt.map((v) => `<path d="M${L},${y(v)}H${W - R}" class="grid"/><text x="${L - 6}" y="${y(v) + 3}" text-anchor="end" class="ax">${fix(v, d)}</text>`).join('')}
  ${show.map((v) => `<path d="M${L},${y(v)}H${W - R}" class="limit"/><text x="${W - R}" y="${y(v) - 4}" text-anchor="end" class="limit-t">${t('limit {v}', { v: fix(v, opts.limitDigits ?? 2) })}</text>`).join('')}
  ${series.map((s) => `<polyline points="${s.values.map((v, i) => `${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(' ')}" class="d-${esc(s.key)}"/>`).join('')}
  ${marks.join('')}
  ${[0, 6, 12, 18, 24].map((h) => `<text x="${x(Math.min(h * 4, n - 1))}" y="${H - 12}" text-anchor="${h === 0 ? 'start' : h === 24 ? 'end' : 'middle'}" class="ax">${String(h).padStart(2, '0')}:00</text>`).join('')}
  <text x="${W - R}" y="${H - 1}" text-anchor="end" class="ax">${esc(opts.unit || '')}</text>
  </svg>`;
}

// Lines over a numeric x axis with direct labels at the line ends (never colour alone: give series different classes/dashes).
// series: [{cls, pts: [[x, y]], label?}]; opts: {label, xTicks: [[x, text]], xUnit, yMin, yMax, digits, log, limits: [{v, text, below?}], h}
export function xyChart(series, opts = {}) {
  const W = 360, H = opts.h ?? 172, L = 40, R = 14, T = 14, B = 30;
  const xs = series.flatMap((s) => s.pts.map((p) => p[0]));
  const ys = series.flatMap((s) => s.pts.map((p) => p[1])).concat((opts.limits || []).map((l) => l.v));
  const x0 = Math.min(...xs), x1 = Math.max(...xs);
  let lo = opts.yMin ?? Math.min(...ys), hi = opts.yMax ?? Math.max(...ys);
  const pad = (hi - lo) * 0.1 || 0.01;
  if (opts.log) { lo = opts.yMin ?? lo / 1.6; hi = opts.yMax ?? hi * 1.15; }
  else { if (opts.yMin == null) lo -= pad; if (opts.yMax == null) hi += pad; }
  const f = opts.log ? Math.log10 : (v) => v;
  const x = (v) => L + ((v - x0) / (x1 - x0 || 1)) * (W - L - R), y = (v) => T + ((f(hi) - f(v)) / (f(hi) - f(lo))) * (H - T - B);
  const d = opts.digits ?? 2;
  const yt = opts.log ? [0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50, 100].filter((v) => v >= lo && v <= hi) : [lo, (lo + hi) / 2, hi];
  // a label sits above its line wherever the line runs under the text (about 5.8 px per character at 9.5 px mono)
  const top = (s) => Math.min(y(s.pts[s.pts.length - 1][1]), ...s.pts.filter((p) => x(p[0]) >= W - R - s.label.length * 5.8).map((p) => y(p[1])));
  const ends = series.filter((s) => s.label && s.pts.length).map((s) => ({ s, ty: top(s) - 5 })).sort((a, b) => a.ty - b.ty);
  ends.forEach((e, i) => { e.ty = Math.max(e.ty, T + 8, i ? ends[i - 1].ty + 12 : -Infinity); });
  return `<svg class="chart xy" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(opts.label || t('Chart'))}">
  ${yt.map((v) => `<path d="M${L},${y(v).toFixed(1)}H${W - R}" class="grid"/><text x="${L - 6}" y="${(y(v) + 3).toFixed(1)}" text-anchor="end" class="ax">${opts.log ? dec(+v.toFixed(2)) : fix(v, d)}</text>`).join('')}
  ${(opts.limits || []).map((l) => `<path d="M${L},${y(l.v).toFixed(1)}H${W - R}" class="limit"/><text x="${L + 4}" y="${(y(l.v) + (l.below ? 11 : -4)).toFixed(1)}" class="limit-t">${esc(l.text)}</text>`).join('')}
  ${series.map((s) => `<polyline points="${s.pts.map((p) => `${x(p[0]).toFixed(1)},${y(p[1]).toFixed(1)}`).join(' ')}" class="${esc(s.cls)}"/>`).join('')}
  ${ends.map((e) => `<text x="${W - R}" y="${e.ty.toFixed(1)}" text-anchor="end" class="xy-lab">${esc(e.s.label)}</text>`).join('')}
  ${(opts.xTicks || []).map(([v, txt]) => `<text x="${x(v).toFixed(1)}" y="${H - 14}" text-anchor="${v === x0 ? 'start' : v === x1 ? 'end' : 'middle'}" class="ax">${esc(txt)}</text>`).join('')}
  <text x="${W - R}" y="${H - 2}" text-anchor="end" class="ax">${esc(opts.xUnit || '')}</text>
  </svg>`;
}

// Twelve months, two bars each: a = solid, b = outlined (shape differs, not only colour).
// opts: {label, months: [12 names], empty: text when every value is zero}
export function monthBars(a, b, opts = {}) {
  const W = 360, H = 148, L = 34, R = 6, T = 12, B = 22;
  const raw = Math.max(1, ...a, ...b), step = 10 ** Math.floor(Math.log10(raw)), max = Math.ceil(raw / step) * step;
  const gw = (W - L - R) / 12, bw = Math.min(10, gw / 2 - 2), y = (v) => T + (1 - v / max) * (H - T - B), base = H - B;
  const bar = (v, bx, cls) => `<rect x="${bx.toFixed(1)}" y="${Math.min(y(v), base - (v > 0 ? 1.5 : 0)).toFixed(1)}" width="${bw.toFixed(1)}" height="${Math.max(v > 0 ? 1.5 : 0, base - y(v)).toFixed(1)}" class="${cls}"/>`;
  const zero = a.every((v) => !v) && b.every((v) => !v);
  return `<svg class="chart months" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(opts.label || t('Values per month'))}">
  ${[0, max / 2, max].map((v) => `<path d="M${L},${y(v).toFixed(1)}H${W - R}" class="grid"/><text x="${L - 6}" y="${(y(v) + 3).toFixed(1)}" text-anchor="end" class="ax">${dec(+v.toFixed(1))}</text>`).join('')}
  ${a.map((v, i) => bar(v, L + i * gw + gw / 2 - bw - 1, 'bar-a') + bar(b[i], L + i * gw + gw / 2 + 1, 'bar-b')).join('')}
  ${(opts.months || []).map((m, i) => `<text x="${(L + i * gw + gw / 2).toFixed(1)}" y="${H - 6}" text-anchor="middle" class="ax">${esc(m)}</text>`).join('')}
  ${zero && opts.empty ? `<text x="${(L + W - R) / 2}" y="${(T + base) / 2}" text-anchor="middle" class="xy-lab">${esc(opts.empty)}</text>` : ''}
  </svg>`;
}

// One day of a battery plan in two panels that share the time axis: power in kW on top, stored energy in kWh below.
// power: [{cls, values: number[96], label}], store: {cls, values: number[96], label}. Lines differ by dash style
// (set by cls) and carry a direct label at their end, in a gutter on the right; a leader joins label and line when they part.
// opts: {label, unit, storeUnit}
export function batteryChart(power, store, opts = {}) {
  const W = 480, L = 42, R = 66, T = 14, H1 = 140, GAP = 26, H2 = 64, B = 30, H = T + H1 + GAP + H2 + B, n = power[0].values.length;
  const x = (i) => L + (i / (n - 1)) * (W - L - R);
  const top = Math.max(1, ...power.flatMap((s) => s.values)) * 1.1, smax = Math.max(0.5, ...store.values) * 1.15;
  const y1 = (v) => T + (1 - v / top) * H1, y2 = (v) => T + H1 + GAP + (1 - v / smax) * H2;
  const line = (vals, y) => vals.map((v, i) => `${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(' ');
  const ticks = (max, y, d) => [0, max / 2 / 1.1, max / 1.1].map((v) => `<path d="M${L},${y(v).toFixed(1)}H${W - R}" class="grid"/><text x="${L - 6}" y="${(y(v) + 3).toFixed(1)}" text-anchor="end" class="ax">${fix(v, d)}</text>`).join('');
  // labels: at the line's last value, pushed apart by 11 px and kept inside the panel
  const labels = (series, y, lo, hi) => {
    const ends = series.map((s) => ({ s, ly: y(s.values[n - 1]), ty: y(s.values[n - 1]) + 3 })).sort((a, b) => a.ty - b.ty);
    ends.forEach((e, i) => { e.ty = Math.max(e.ty, lo + 8, i ? ends[i - 1].ty + 11 : -Infinity); });
    for (let i = ends.length - 1; i >= 0; i--) ends[i].ty = Math.min(ends[i].ty, i < ends.length - 1 ? ends[i + 1].ty - 11 : hi);
    return ends.map((e) => `${Math.abs(e.ty - 3 - e.ly) > 2 ? `<path d="M${W - R + 1},${e.ly.toFixed(1)}L${W - R + 6},${(e.ty - 3).toFixed(1)}" class="lead-l"/>` : ''}<text x="${W - R + 8}" y="${e.ty.toFixed(1)}" class="xy-lab">${esc(e.s.label)}</text>`).join('');
  };
  return `<svg class="chart day batt" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(opts.label || t('Battery plan over one day'))}">
  <text x="${L}" y="${T - 4}" class="ax">${esc(opts.unit || 'kW')}</text>
  ${ticks(top, y1, 0)}
  ${power.map((s) => `<polyline points="${line(s.values, y1)}" class="${esc(s.cls)}"/>`).join('')}
  ${labels(power, y1, T, T + H1)}
  <text x="${L}" y="${T + H1 + GAP - 4}" class="ax">${esc(opts.storeUnit || 'kWh')}</text>
  ${ticks(smax, y2, 1)}
  <polyline points="${line(store.values, y2)}" class="${esc(store.cls)}"/>
  ${labels([store], y2, T + H1 + GAP, T + H1 + GAP + H2)}
  ${[0, 6, 12, 18, 24].map((h) => `<text x="${x(Math.min(h * 4, n - 1))}" y="${H - 12}" text-anchor="${h === 0 ? 'start' : h === 24 ? 'end' : 'middle'}" class="ax">${String(h).padStart(2, '0')}:00</text>`).join('')}
  </svg>`;
}
