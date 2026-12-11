const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const source = fs.readFileSync(path.join(__dirname, '../src/gridform/web/gf-project.js'), 'utf8');
const translate = (text, values = {}) => text.replace(/\{(\w+)\}/g, (_, key) => values[key]);
const context = {P: {solves: new Map(), doc: {project: {id: 'p'}}, saving: false},
  inputKey: () => 'key', RUNNING: new Set(), t: translate, N_: x => x,
  freshOf: check => check.problems, problemsPanel: () => '', oldHtml: () => '', MAX_OPEN_REQUESTS: 12};
function state(count, decisions = {}) {
  return {requests: Array.from({length: count}, (_, i) => ({id: `R${i}`})), decisions};
}
for (const newline of ['\n', '\r\n']) {
  const input = source.replace(/\r\n/g, '\n').replace(/\n/g, newline);
  const normalized = input.replace(/\r\n/g, '\n');
  const start = normalized.indexOf('function guide(ps, repairs, ck) {');
  assert(start >= 0, 'Request guide function not found');
  const end = normalized.indexOf('\n}\n', start);
  assert(end > start, 'Request guide function end not found');
  const definition = normalized.slice(start, end + 2);
  const guide = new Function(...Object.keys(context), `${definition}; return guide;`)(...Object.values(context));
  const check = {problems: [{caused_by: []}]};
  const large = state(13);
  const before = JSON.stringify(large);
  let view = guide(large, [], check);
  assert(view.body.includes('13 open · 13 saved'));
  assert(view.acts.includes('pj-details'));
  assert(!view.acts.includes('data-act="pj-solve"'));
  assert.equal(JSON.stringify(large), before);
  view = guide(state(12), [], check);
  assert(view.acts.includes('data-act="pj-solve"'));
  view = guide(state(13, {R0: {}, R1: {}}), [], {problems: [{caused_by: ['R0', 'R1']}]});
  assert(!view.acts.includes('data-act="pj-solve"'));
}
console.log('Request guidance: LF/CRLF, 12/13 boundaries, reopened requests and state preservation passed.');
