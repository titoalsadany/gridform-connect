// The request list as editable data, and the "New request" form (like a German Netzanschlussantrag).
// S.rows: the list in file order, [{ id, kind, bus_id, p_kw }]. S.meta: { [id]: { phases, applicant, date } }
// for fields the engine does not use. Every change goes back through the normal upload path as a CSV file.
import { esc, busName } from './gf-viz.js';
import { t, getLang } from './gf-i18n.js';

let C = null;            // context from gf-app.js: S, idx(), set, renderAll, renderLeft, upload, toast
let confirmId = null;    // row whose "Remove" waits for confirmation
let adoptedFile = null;  // the source file of the last result adopt() received
const MAX_ROWS = 50;     // batch.MAX_ROWS on the server
const ID_RE = /^[A-Za-z0-9_-]{1,24}$/;
const $ = (id) => document.getElementById(id);

export function init(ctx) {
  C = ctx;
  document.addEventListener('click', onClick);
  document.addEventListener('submit', onSubmit);
  document.addEventListener('input', onInput);
  // A new language: the list re-renders through the app; an open form simply closes.
  window.addEventListener('gridform-lang', () => { if ($('dlg')?.open && $('dlg').querySelector('form[data-form="newreq"]')) $('dlg').close(''); });
}

/* ---------- list data ---------- */
// Called by adopt() with every new batch result. A list this module wrote keeps its rows (and their extra
// fields); any other source (sample, uploaded file) defines the list anew from the result, in file order.
export function adoptRows(batch) {
  const S = C.S;
  adoptedFile = S.source?.file || null;
  if (adoptedFile?.gfRows) return;
  S.rows = Object.entries(batch.variants).filter(([, v]) => !v.alone).map(([id, v]) => ({ id, kind: v.kind, bus_id: v.bus, p_kw: v.p }));
  S.meta = {};
}

const cell = (value) => {
  let s = String(value ?? '');
  if (/^[=+\-@]/.test(s)) s = "'" + s;                 // a spreadsheet would read these as a formula
  return /[",\r\n;]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
};
// Exactly the format batch.parse_requests reads: header id,kind,bus,p_kw; bus as the house number.
export function rowsToCsv(rows) {
  return ['id,kind,bus,p_kw', ...rows.map((r) => [r.id, r.kind, String(r.bus_id).split('_').pop(), r.p_kw].map(cell).join(','))].join('\n') + '\n';
}

// Check S.rows again through the same path as an uploaded file. Resolves true when the result is in.
export async function rerun() {
  const S = C.S;
  if (!S.rows.length) {
    S.batch = null; S.source = null; S.sel = null; S.errors = []; S.mode = 'requests'; S.enter = true;
    C.renderAll(true);
    return true;
  }
  const file = new File([rowsToCsv(S.rows)], 'requests.csv', { type: 'text/csv' }), prev = S.source;
  file.gfRows = true; adoptedFile = null;
  await C.upload(file);           // shows its own error toast
  if (adoptedFile === file) return true;
  S.source = prev;
  return false;
}

/* ---------- list hooks ---------- */
// wide: the full-width "add to this list" row above the request list.
export function newButton(wide = false) {
  return `<button class="btn${wide ? ' newreq' : ''}" data-act="form-new" ${C.S.topo ? '' : 'disabled'}>${wide ? '<span aria-hidden="true">+</span>' : ''}${t('New request')}</button>`;
}
export function metaLine(id) {
  const m = C.S.meta[id]; if (!m) return '';
  const parts = [m.applicant, m.phases === 1 ? t('single-phase') : t('three-phase'), m.date ? t('from {date}', { date: date(m.date) }) : ''].filter(Boolean);
  return `<span class="req-x">${esc(parts.join(' · '))}</span>`;
}
export function rowActions(id) {
  if (!C.S.rows.some((r) => r.id === id)) return '';
  if (confirmId && confirmId !== C.S.sel) confirmId = null;
  if (confirmId !== id) return `<div class="row-acts"><button class="btn ghost" data-act="form-remove" data-v="${esc(id)}">${t('Remove')}</button></div>`;
  return `<div class="row-acts confirm" role="group" aria-label="${esc(t('Confirm removal'))}"><span>${esc(t('Remove {id} from the list?', { id }))}</span>
    <button class="btn" data-act="form-remove-yes" data-v="${esc(id)}">${t('Remove')}</button><button class="btn ghost" data-act="form-remove-no">${t('Keep')}</button></div>`;
}

const date = (iso) => (getLang() === 'de' && /^\d{4}-\d{2}-\d{2}$/.test(iso) ? new Date(`${iso}T12:00:00`).toLocaleDateString('de-DE', { day: '2-digit', month: '2-digit', year: 'numeric' }) : iso);
// The German term beside an English label; in German it would only repeat the label.
const deTerm = (de) => (de && getLang() !== 'de' ? ` <span class="mu de-l" lang="de">${de}</span>` : '');

/* ---------- form ---------- */
function nextId() {
  const S = C.S, taken = new Set([...S.rows.map((r) => r.id), ...Object.keys(S.batch?.variants || {})]);
  const last = [...S.rows].reverse().map((r) => /^(.*?)(\d+)$/.exec(r.id)).find(Boolean);
  const [pre, width] = last ? [last[1], last[2].length] : ['R', 1];
  let n = Math.max(0, ...S.rows.map((r) => r.id).filter((id) => id.startsWith(pre) && /^\d+$/.test(id.slice(pre.length))).map((id) => +id.slice(pre.length)));
  let id;
  do { id = pre + String(++n).padStart(width, '0'); } while (taken.has(id));
  return id;
}
function selectedHome() {
  const S = C.S;
  if (S.mode === 'capacity' && S.capSel) return S.capSel;
  return S.batch?.variants[S.sel]?.bus || null;
}
const field = (id, label, de, control, help = '') => `<div class="fld" data-f="${id}">
  <label for="f-${id}">${label}${deTerm(de)}</label>${control}
  ${help ? `<span class="fhelp mu" id="f-${id}-h">${help}</span>` : ''}<span class="ferr bad" id="f-${id}-e"></span></div>`;
const radios = (name, legend, de, items, on) => `<fieldset class="fld" data-f="${name}"><legend>${legend}${deTerm(de)}</legend>
  <div class="seg wide radio">${items.map(([v, l]) => `<label><input type="radio" class="sr" name="${name}" value="${v}" ${v === on ? 'checked' : ''}>${l}</label>`).join('')}</div>
  ${name === 'phases' ? `<p class="fhint check" id="f-phase-hint" hidden><span class="g" aria-hidden="true">◆</span>${t('Above 4.6 kVA a single-phase connection is not allowed (VDE-AR-N 4105).')}</p>` : ''}</fieldset>`;

function openForm(fromKeyboard) {
  const S = C.S, idx = C.idx(); if (!S.topo || !idx) return;
  const d = $('dlg'), pre = selectedHome();
  const homes = [...idx.homes].sort((a, b) => a.feeder - b.feeder || a.dist_m - b.dist_m);
  const opts = homes.map((h) => `<option value="${esc(h.id)}" ${h.id === pre ? 'selected' : ''}>${esc(t('{home} · feeder {f} · {m} m', { home: busName(h.id), f: h.feeder, m: Math.round(h.dist_m) }))}</option>`).join('');
  const full = S.rows.length >= MAX_ROWS;
  d.innerHTML = `<form class="dlg form" data-form="newreq" novalidate>
   <div class="eyebrow">${getLang() === 'de' ? '<span lang="de">Netzanschlussantrag</span>' : `${t('Connection request')} · <span lang="de">Netzanschlussantrag</span>`}</div>
   <h2 id="dlg-title">${t('New request')}</h2>
   <p class="mu">${esc(t('It is added to the end of the list and the whole list is checked again on {net}.', { net: S.topo.name }))}</p>
   ${full ? `<p class="ferr bad" id="f-full"><span class="g" aria-hidden="true">▲</span>${t('A list can hold at most {n} requests. Remove one first.', { n: MAX_ROWS })}</p>` : ''}
   <div class="fgrid">
    ${field('ref', t('Reference'), '', `<input id="f-ref" name="ref" value="${esc(nextId())}" maxlength="24" autocomplete="off" spellcheck="false" aria-describedby="f-ref-h f-ref-e">`, t('Letters, digits, - or _. Up to 24 characters.'))}
    ${field('applicant', t('Applicant'), 'Antragsteller', `<input id="f-applicant" name="applicant" maxlength="80" autocomplete="off" aria-describedby="f-applicant-h f-applicant-e">`, t('Optional. Up to 80 characters.'))}
    ${radios('kind', t('Device'), 'Anlage', [['ev', t('EV charger')], ['pv', t('Solar system')]], 'ev')}
    ${field('p', t('Power in kW'), 'Leistung', `<span class="unit"><input id="f-p" name="p" inputmode="decimal" autocomplete="off" aria-describedby="f-p-h f-p-e"><span class="mu" aria-hidden="true">kW</span></span>`, t('More than 0, at most 250 kW.'))}
    ${field('bus', t('Connection point'), 'Anschlusspunkt', `<select id="f-bus" name="bus" aria-describedby="f-bus-e">${opts}</select>`)}
    ${radios('phases', t('Phases'), 'Phasen', [['3', t('Three-phase')], ['1', t('Single-phase')]], '3')}
    ${field('date', t('Planned start'), 'Zeitpunkt', `<input id="f-date" name="date" type="date" aria-describedby="f-date-h f-date-e">`, t('Optional.'))}
   </div>
   <div class="actions-row"><button class="btn pri" type="submit" ${full ? 'disabled' : ''}>${t('Add and check')}</button><button class="btn" type="button" data-act="form-cancel">${t('Cancel')}</button></div></form>`;
  d.classList.toggle('kb', fromKeyboard || false);
  d.addEventListener('close', returnFocus, { once: true });
  d.showModal();
  $('f-p')?.focus();
}
function returnFocus() {
  $('dlg').classList.remove('kb');
  requestAnimationFrame(() => document.querySelector('[data-act="form-new"]')?.focus());
}
function phaseHint(form) {
  const hint = form.querySelector('#f-phase-hint'); if (!hint) return;
  const p = parseFloat(String(form.elements.p.value).replace(',', '.'));
  hint.hidden = !(form.elements.phases.value === '1' && p > 4.6);
}
function validate(form) {
  const S = C.S, f = form.elements, errs = {};
  const ref = f.ref.value.trim(), applicant = f.applicant.value.trim(), raw = f.p.value.trim(), p = parseFloat(raw.replace(',', '.'));
  if (!ID_RE.test(ref)) errs.ref = ref ? t('Use letters, digits, - or _ only, up to 24 characters.') : t('Enter a reference.');
  else if (S.rows.some((r) => r.id === ref) || S.batch?.variants[ref]) errs.ref = t('This reference is already in the list.');
  if (applicant.length > 80) errs.applicant = t('Use at most 80 characters.');
  if (!raw) errs.p = t('Enter the power in kW.');
  else if (!/^\d+([.,]\d+)?$/.test(raw) || !(p > 0)) errs.p = t('Enter a number above 0, for example 11.');
  else if (p > 250) errs.p = t('The power can be at most 250 kW.');
  if (!f.bus.value) errs.bus = t('Choose a connection point.');
  if (f.date.validity.badInput) errs.date = t('Enter a full date or leave it empty.');
  for (const name of ['ref', 'applicant', 'p', 'bus', 'date']) {
    const box = form.querySelector(`#f-${name}-e`), input = form.querySelector(`#f-${name}`);
    box.innerHTML = errs[name] ? `<span class="g" aria-hidden="true">▲</span>${esc(errs[name])}` : '';
    input.setAttribute('aria-invalid', errs[name] ? 'true' : 'false');
  }
  const first = Object.keys(errs)[0];
  if (first) { form.querySelector(`#f-${first}`).focus(); return null; }
  return { id: ref, kind: f.kind.value, bus_id: f.bus.value, p_kw: p, meta: { phases: +f.phases.value, applicant, date: f.date.value } };
}
async function onSubmit(e) {
  const form = e.target; if (form.dataset.form !== 'newreq') return;
  e.preventDefault();
  const S = C.S, v = validate(form); if (!v || S.rows.length >= MAX_ROWS) return;
  const { meta, ...row } = v, before = { rows: S.rows, meta: S.meta };
  S.rows = [...S.rows, row]; S.meta = { ...S.meta, [row.id]: meta };
  $('dlg').close('');
  if (await rerun()) {
    if (!S.batch.variants[row.id]) return C.toast(t('Request {id} was added, but the check skipped it. See the skipped rows.', { id: row.id }), 'check');
    C.set({ sel: row.id, preview: null, scen: 'auto', tab: 'why', filter: 'all' }, { left: true, focus: row.bus_id });
    C.toast(t('Request {id} added and checked.', { id: row.id }));
  } else { Object.assign(S, before); C.renderAll(); }
}
async function remove(id) {
  const S = C.S, before = { rows: S.rows, meta: S.meta };
  confirmId = null;
  S.rows = S.rows.filter((r) => r.id !== id); S.meta = { ...S.meta }; delete S.meta[id];
  if (await rerun()) {
    C.toast(t('Request {id} removed.', { id }));
    document.querySelector('#left [aria-selected="true"]')?.focus();
  } else { Object.assign(S, before); C.renderAll(); }
}
function onClick(e) {
  const el = e.target.closest('[data-act^="form-"]'); if (!el || el.disabled) return;
  const id = el.dataset.v;
  switch (el.dataset.act) {
    case 'form-new': openForm(e.detail === 0); break;
    case 'form-cancel': $('dlg').close(''); break;
    case 'form-remove': confirmId = id; C.renderLeft(); document.querySelector('[data-act="form-remove-no"]')?.focus(); break;
    case 'form-remove-no': confirmId = null; C.renderLeft(); document.querySelector('[data-act="form-remove"]')?.focus(); break;
    case 'form-remove-yes': remove(id); break;
  }
}
function onInput(e) {
  const form = e.target.closest?.('form[data-form="newreq"]'); if (!form) return;
  phaseHint(form);
}
