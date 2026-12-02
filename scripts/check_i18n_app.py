"""German for the main workspace (gf-app.js, gf-viz.js, gf-scene.js, index.html): dictionary and browser check.

Static: every key given to t()/tc()/N_() and every data-i18n* text in those files must be in gf-de-app.js,
with the same {placeholders} and a non-empty value.
Project walk-through (gf-project.js, its keys are checked statically by check_i18n.py --scope all): in German, New
project, grid health, a preview, Use this fix, Load the demo requests, Check all together, a request with its fixes
and decision form, Finalize and the summary show no English UI text: no English text of a translated gf-project.js
key (any run of two or more words) and none of PROJECT_ENGLISH. Server data is allowed, listed in SERVER_ENGLISH.

    python scripts/check_i18n_app.py            # static and the German project walk-through
    python scripts/check_i18n_app.py --static   # dictionary only
    python scripts/check_i18n_app.py --project  # the same as no option (kept for older callers)
The German check of the legacy desk (request list, capacity map, grid data on the desk) is archived with the desk:
archive/legacy-desk/scripts/check_i18n_app.py. The request panel's German is checked inside the project walk-through.
Exits non-zero on failure and prints "ok" on success. Screenshots: /tmp/i18n-app-*.png
"""
import json
import re
import subprocess
import sys
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "src" / "gridform" / "web"
JS_FILES = ["gf-app.js", "gf-viz.js", "gf-scene.js"]
CALL = re.compile(r"(?<![\w.$])(tc|t|N_)\(")
PH = re.compile(r"\{(\w+)\}")
failures = []


def fail(msg):
    failures.append(msg)
    print("FAIL:", msg)


def read_string(src, i):
    """String literal starting at src[i] (quote char) -> (text or None if it interpolates, index after it)."""
    q, j, out, interp = src[i], i + 1, [], False
    while j < len(src):
        c = src[j]
        if c == "\\":
            out.append(src[j + 1]); j += 2; continue
        if c == q:
            return (None if interp else "".join(out)), j + 1
        if q == "`" and src.startswith("${", j):
            interp, depth, j = True, 1, j + 2
            while depth:
                if src[j] in "'\"`":
                    _, j = read_string(src, j); continue
                depth += {"{": 1, "}": -1}.get(src[j], 0); j += 1
            continue
        out.append(c); j += 1
    raise ValueError(f"unterminated string at {i}")


def call_keys(src):
    """Keys of every t(...)/tc(...)/N_(...) call: string literals in the first argument outside nested brackets,
    except operands of a comparison (t(x === 'a' ? 'Key' : 'Other'))."""
    keys = []
    for m in CALL.finditer(src):
        name, i, depth, lits, args = m.group(1), m.end(), 0, [], 0
        while i < len(src):
            c = src[i]
            if c in "'\"`":
                start = i
                text, i = read_string(src, i)
                before = src[:start].rstrip()
                if depth == 0 and text is not None and not re.search(r"[=!]=?=?$|[<>]$", before):
                    lits.append((args, text))
                continue
            if c in "([{":
                depth += 1
            elif c in ")]}":
                if depth == 0:
                    break
                depth -= 1
            elif c == "," and depth == 0:
                args += 1
            i += 1
        if name == "tc":
            parts = [x for a, x in lits if a < 2]
            if len(parts) == 2:
                keys.append("|".join(parts))
        else:
            keys += [x for a, x in lits if a == 0]
    return keys


class Static(HTMLParser):
    def __init__(self):
        super().__init__(); self.keys, self.pending = [], []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if "data-i18n" in a:
            if a["data-i18n"]:
                self.keys.append(a["data-i18n"])
            else:
                self.pending.append(tag)   # key = the element's first text
        for attr in ("title", "aria-label"):
            if f"data-i18n-{attr}" in a:
                self.keys.append(a[f"data-i18n-{attr}"] or a.get(attr, ""))

    def handle_data(self, data):
        if self.pending and data.strip():
            self.keys.append(data.strip()); self.pending.pop()


def dictionary(name="gf-de-app.js"):
    out = subprocess.run(["node", "--input-type=module", "-e",
                          f"import d from {json.dumps((WEB / name).as_uri())}; console.log(JSON.stringify(d))"],
                         capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def static_check():
    keys = {}
    for f in JS_FILES:
        src = (WEB / f).read_text()
        for k in call_keys(src) + re.findall(r'data-i18n(?:-[\w-]+)?="([^"]+)"', src):
            keys.setdefault(k, f)
    p = Static(); p.feed((WEB / "index.html").read_text())
    for k in p.keys:
        keys.setdefault(k, "index.html")
    DE = dictionary()
    for k, f in sorted(keys.items()):
        if k not in DE:
            fail(f"missing German for {k!r} ({f})")
        elif not str(DE[k]).strip():
            fail(f"empty German for {k!r}")
        elif sorted(PH.findall(k)) != sorted(PH.findall(DE[k])):
            fail(f"placeholders differ: {k!r} -> {DE[k]!r}")
    print(f"static: {len(keys)} keys used, {len(DE)} entries in gf-de-app.js")
    return keys


# ---------- browser ----------
# English UI words of the request panel and the workspace that must not show in German mode
ENGLISH = ["Requests", "Capacity map", "Grid data", "Upload requests", "Connection requests", "Each alone", "Arrival order",
           "Auto-resolve", "Does not fit", "Fits", "EV charger", "Feeder ", "Lowest voltage", "Busiest cable", "Transformer",
           "outside limit", "near limit", "within limit", "Why", "Fixes", "Evidence", "Margin before the request",
           "Voltage along the cable", "In plain words", "worst case", "household load", "High load", "High solar", "Worst case",
           "overloaded", "cable, brighter", "roof: voltage", "Showing", "Solver", "Not covered", "Operating cases", "Limits",
           "Process", "Hosting capacity", "EV charging", "Peak load today", "Check a request here", "Substation", "Feeders",
           "Cable length", "Validation", "Open the validation table", "Calculate again now", "Close", "Rural village",
           "Training street", "Connection points", "Standard requests", "Back to the request", "Previewing fix", "today",
           "with the request", "Margin left", "Short of the limit", "Worst margin", "options fit", "Quarter-hours"]
# English UI words of the project screens that the key runs below miss (single words, short labels)
PROJECT_ENGLISH = ["Projects", "New project", "Open a copy", "Load assumption", "Stress test", "Default", "Saved · version",
                   "read only", "Preview, not saved", "Use this fix", "Finalize project", "Finalized", "Add requests",
                   "Check all together", "Back to the step", "Leave project", "Grid health", "Original grid", "Grid repairs",
                   "Requests", "Decisions", "Report", "Step "]
# Server data, allowed in English in German mode (hidden from the text before the search):
#   .srv     - step titles as saved in the project ("14 requests added", "Move the transformer tap one step ...",
#              "NA-2613: accept as is") and the repair options' titles from /api/grid-health, in the plan, the step
#              heading, the options list, the preview banner and the summary table; the study hash
#   #pj-ver  - the version picker, whose options carry each version's saved note ("Finalized", "Grid repair: ...")
# Home names are translated (Haus 24); the project name is the user's own text ("Dorfstudie" here).
SERVER_ENGLISH = ["#pj-ver"]
WORDS = re.compile(r"[A-Za-z][A-Za-z’'-]*(?:[ ,][A-Za-z][A-Za-z’'-]*)+")   # two or more English-looking words


def project_runs():
    """English word runs of the translated gf-project.js keys, as they could appear in the page."""
    src = (WEB / "gf-project.js").read_text()
    de = {**dictionary(), **dictionary("gf-de-modules.js")}
    runs = set()
    for k in call_keys(src):
        if k not in de or de[k] == k:
            continue
        for part in re.split(r"\{\w+\}|<[^>]+>", k):
            for m in WORDS.finditer(part):
                run = m.group(0).strip(" ,")
                if len(run) >= 8 and " " in run:
                    runs.add(run.casefold())
    return runs


def project_check():
    """German walk-through of a grid project."""
    sys.path.insert(0, str(ROOT / "scripts"))
    from browser import workspace
    LONG = 300000
    runs, seen = project_runs(), []
    hide = ", ".join([".srv"] + SERVER_ENGLISH)
    grab_js = """(hide) => {
      const off = [...document.querySelectorAll(hide)].filter((e) => e.style.display !== 'none');
      off.forEach((e) => { e.dataset.was = e.style.display; e.style.display = 'none'; });
      const text = [...document.querySelectorAll('header.top, #left, #right, #stage-top, #legend, #dlg[open], #inspector')].map((e) => e.innerText).join('\\n')
        + '\\n' + (document.querySelector('#pj-dl-menu')?.textContent || '');
      off.forEach((e) => { e.style.display = e.dataset.was; });
      return text; }"""

    def grab(page, label, shot=True):
        page.wait_for_timeout(300)
        seen.append((label, page.evaluate(grab_js, hide)))
        if shot:
            page.screenshot(path=f"/tmp/i18n-app-project-{label}.png")

    def idle(page):
        page.wait_for_function("!document.body.classList.contains('busy')", timeout=LONG)

    def version(page, n):
        page.wait_for_selector(f'#pjbar .pj-save.ok:has-text("Version {n}")', timeout=LONG)

    with workspace(port=8198) as (page, errors):
        idle(page)
        page.evaluate("""fetch('/api/auth/register', {method: 'POST', headers: {'content-type': 'application/json'},
                         body: JSON.stringify({username: 'i18n-project', password: 'correct-horse-battery'})})""")
        page.evaluate("async () => { const m = await import('/gf-i18n.js'); m.setLang('de'); }")
        page.reload()
        page.wait_for_selector("#account .acct-btn", timeout=LONG)
        idle(page)
        page.click("#pj-nav")
        page.wait_for_selector('#right [data-act="pj-demo"]', timeout=LONG)
        grab(page, "projects")
        page.click('[data-act="pj-new"]')
        page.wait_for_selector("#pj-name")
        grab(page, "new")
        page.fill("#pj-name", "Dorfstudie")
        page.check('input[name="net"][value="simbench_rural3_v1"]', force=True)
        page.check('input[name="assumption"][value="stress"]', force=True)
        page.click('form[data-form="pj-new"] button[type="submit"]')
        version(page, 0)
        page.wait_for_selector('#right [data-act="pj-preview"][data-v="tap_step:-1"]', timeout=LONG)
        idle(page)
        grab(page, "health")
        page.click('#right [data-act="pj-preview"][data-v="tap_step:-1"]')
        page.wait_for_selector("#right .pj-preview")
        grab(page, "preview")
        page.click('#right [data-act="pj-use"]')
        version(page, 1)
        page.wait_for_selector("#right .pj-fits", timeout=LONG)
        idle(page)
        grab(page, "fixed")
        page.click('#left [data-act="pj-requests"]')
        page.wait_for_selector('#right [data-act="pj-add-demo"]')
        grab(page, "add")
        page.click('#right [data-act="pj-add-demo"]')
        version(page, 2)
        page.wait_for_selector('#right [data-act="pj-req"][data-v="NA-2611"]:not([disabled])', timeout=LONG)
        idle(page)
        grab(page, "requests")
        page.click('#right [data-act="pj-check-all"]')
        page.wait_for_selector("#right .pj-new", timeout=LONG)
        idle(page)
        grab(page, "check-all")
        page.click('#right [data-act="pj-req"][data-v="NA-2613"]')
        page.wait_for_selector("#right [data-pj-ctx]")
        page.wait_for_selector("#right .tabs")
        idle(page)
        grab(page, "request")
        page.click('#right [data-act="tab"][data-v="fixes"]')
        page.wait_for_selector("#right .tabbody ol.fixes", timeout=LONG)
        idle(page)
        grab(page, "request-fixes")
        page.click('#right [data-act="dc-open"]')
        page.wait_for_selector('#right .dc-form input[name="dc-pick"]', timeout=LONG)
        idle(page)
        grab(page, "decision")
        page.click('#right [data-act="pj-req-back"]')
        page.wait_for_selector('#right [data-act="pj-req"][data-v="NA-2611"]')
        # Phase 2: Finalize needs a final check without new problems (409 not_solved). Solve these problems first: the
        # 14 open demo requests are more than a solve takes, so the server refuses and the panel offers Change requests.
        page.click('#right [data-act="pj-solve"]')
        page.wait_for_selector('#right [data-act="pj-focus-reqs"]', timeout=LONG)
        grab(page, "solve")
        # then every request rejected (saved elsewhere, as another tab would): the check holds and Finalize is the action
        page.evaluate("""async () => { const id = localStorage.getItem('gridform.project'), d = await (await fetch('/api/grid-projects/' + id)).json();
          const decisions = Object.fromEntries(d.state.requests.map((r) => [r.id, { key: 'reject', kw: null }]));
          const state = { ...d.state, decisions, steps: [...d.state.steps, { n: d.state.steps.length, kind: 'decision', title: 'All requests rejected', note: '' }] };
          await fetch('/api/grid-projects/' + id + '/versions', { method: 'POST', headers: { 'content-type': 'application/json' },
            body: JSON.stringify({ base: d.project.version, note: 'All requests rejected', state }) }); }""")
        page.reload()
        page.wait_for_selector('#right [data-pj-verdict].ok', timeout=LONG)
        idle(page)
        grab(page, "holds")
        page.click('#right [data-act="pj-finalize"]')
        page.wait_for_selector("#pjbar .pj-finalized", timeout=LONG)
        page.wait_for_selector("#right .pj-summary", timeout=LONG)
        page.wait_for_selector("#right [data-pj-total]", timeout=LONG)
        idle(page)
        grab(page, "summary")
        page.click('#pjbar [data-act="pj-dl-menu"]')
        page.wait_for_selector("#pj-dl-menu:not([hidden])")
        grab(page, "download")
        if errors:
            fail(f"page errors in the German project: {errors}")
    found = {}   # (needle, line) -> the first screen it was seen on
    for label, text in seen:
        for line in text.split("\n"):
            low = line.casefold()
            for needle in sorted(runs) + [w.casefold().strip() for w in PROJECT_ENGLISH + ENGLISH]:   # and the request panel's
                if re.search(r"(?<![\w])" + re.escape(needle) + r"(?![\w])", low):
                    found.setdefault((needle, line.strip()[:140]), label)
    for (needle, line), label in found.items():
        fail(f"English UI text in the German project ({label}): {needle!r} in {line!r}")
    print(f"project: {len(seen)} German screens, {len(runs)} English word runs of gf-project.js keys")


if __name__ == "__main__":
    static_check()
    if "--static" not in sys.argv:
        project_check()
    if failures:
        print(f"{len(failures)} failure(s)")
        sys.exit(1)
    print("ok")
