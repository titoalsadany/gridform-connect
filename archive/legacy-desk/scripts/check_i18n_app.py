"""German for the main workspace (gf-app.js, gf-viz.js, gf-scene.js, index.html): dictionary and browser check.

Static: every key given to t()/tc()/N_() and every data-i18n* text in those files must be in gf-de-app.js,
with the same {placeholders} and a non-empty value.
Browser: in German the header and both panels show German and none of the English UI words; numbers use a
decimal comma; back in English the English text returns; no page errors; nothing wider than 390 px on a phone.
Project walk-through (gf-project.js, its keys are checked statically by check_i18n.py --scope all): in German, New
project, grid health, a preview, Use this fix, Load the demo requests, Check all together, a request with its fixes
and decision form, Finalize and the summary show no English UI text: no English text of a translated gf-project.js
key (any run of two or more words) and none of PROJECT_ENGLISH. Server data is allowed, listed in SERVER_ENGLISH.

    python scripts/check_i18n_app.py            # static and browser
    python scripts/check_i18n_app.py --static   # dictionary only
    python scripts/check_i18n_app.py --project  # the German project walk-through only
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
GERMAN = ["Anfragen", "Kapazitätskarte", "Netzdaten", "Lernen", "Hochladen", "Datei", "Netzanschlussanfragen",
          "Einzeln", "Eingangsreihenfolge", "Automatisch lösen", "Alle", "Nicht zulässig", "Prüfung erforderlich", "Zulässig",
          "Ladeeinrichtung", "Abgang", "Niedrigste Spannung", "Kabel, max. Auslastung", "Transformator", "außerhalb des Grenzwerts",
          "Warum", "Maßnahmen", "Tag", "Nachweis", "Reserve vor der Anfrage", "Spannung entlang des Kabels", "Einfach erklärt",
          "ungünstigster Fall", "Haushaltslast", "Starklast", "Hohe Einspeisung", "Ungünstigster Fall", "überlastet",
          "Kabel, heller = mehr Strom", "Studie", "Rechenkern", "Nicht abgedeckt", "Betriebsfälle", "Grenzwerte",
          "Erläuterungen des Rechenkerns werden auf Englisch angezeigt.", "Aufnahmefähigkeit", "PV-Anlage",
          "Spitzenlast heute", "Anfrage hier prüfen", "Ortsnetzstation", "Abgänge", "Kabellänge", "Validierung", "Validierungstabelle öffnen",
          "Validierung über alle Netze", "Prüfungen", "Erneut berechnen", "Schließen", "Dorf", "Ladeeinrichtung"]
ENGLISH = ["Requests", "Capacity map", "Grid data", "Upload requests", "Connection requests", "Each alone", "Arrival order",
           "Auto-resolve", "Does not fit", "Fits", "EV charger", "Feeder ", "Lowest voltage", "Busiest cable", "Transformer",
           "outside limit", "near limit", "within limit", "Why", "Fixes", "Evidence", "Margin before the request",
           "Voltage along the cable", "In plain words", "worst case", "household load", "High load", "High solar", "Worst case",
           "overloaded", "cable, brighter", "roof: voltage", "Showing", "Solver", "Not covered", "Operating cases", "Limits",
           "Process", "Hosting capacity", "EV charging", "Peak load today", "Check a request here", "Substation", "Feeders",
           "Cable length", "Validation", "Open the validation table", "Calculate again now", "Close", "Rural village",
           "Training street", "Connection points", "Standard requests", "Back to the request", "Previewing fix", "today",
           "with the request", "Margin left", "Short of the limit", "Worst margin", "options fit", "Quarter-hours"]
ROOTS = "header.top, #left, #right, #stage-top, #legend, #dlg[open]"
VISIBLE_TEXT = """(sel) => {
  const hidden = [...document.querySelectorAll('.srv')].filter((e) => e.style.display !== 'none');
  hidden.forEach((e) => { e.dataset.was = e.style.display; e.style.display = 'none'; });
  const text = [...document.querySelectorAll(sel)].map((e) => e.innerText).join('\\n');
  hidden.forEach((e) => { e.style.display = e.dataset.was; });
  return text;
}"""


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
        + '\\n' + ['#more-menu', '#file-menu', '#pj-dl-menu'].map((s) => document.querySelector(s)?.textContent || '').join('\\n');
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
        page.click('#more-btn')
        grab(page, "more", shot=False)
        page.keyboard.press("Escape")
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


def browser_check():
    sys.path.insert(0, str(ROOT / "scripts"))
    from browser import workspace
    seen = []

    def grab(page, label):
        txt = page.evaluate(VISIBLE_TEXT, ROOTS).casefold()   # innerText follows CSS text-transform
        txt += " " + (page.text_content("#more-menu") or "").casefold()   # items under More are hidden until opened
        txt += " " + (page.text_content("#file-menu") or "").casefold()   # and so is Upload requests under File
        seen.append((label, txt))
        return txt

    def tour(page, shots):
        page.click('[data-act="select"][data-v="NA-2611"]')
        page.wait_for_selector('#right .tabs')
        page.wait_for_timeout(500)
        tiles = page.inner_text('#right .tiles')
        if shots:
            page.screenshot(path="/tmp/i18n-app-1440-why.png")
        grab(page, "why")
        page.click('[data-act="tab"][data-v="fixes"]')
        page.wait_for_selector('#right ol.fixes', timeout=120000)
        page.click('#right ol.fixes [data-act="preview"]')
        page.wait_for_selector('#right .banner')
        grab(page, "fixes")
        if shots:
            page.screenshot(path="/tmp/i18n-app-1440-fixes.png")
        page.click('[data-act="unpreview"]')
        page.click('[data-act="tab"][data-v="evidence"]')
        page.wait_for_selector('#right .tblock')
        grab(page, "evidence")
        if shots:
            page.screenshot(path="/tmp/i18n-app-1440-evidence.png")
        page.click('[data-act="cmode"][data-v="queue"]')
        page.wait_for_selector('[data-act="cmode"][data-v="queue"][aria-pressed="true"]', timeout=180000)
        page.wait_for_selector('#left .req', timeout=120000)
        page.wait_for_function("!document.body.classList.contains('busy')", timeout=120000)
        page.click('[data-act="select"][data-v="NA-2611"]')
        page.wait_for_selector('#right .queue-note')
        grab(page, "queue")
        page.click('#more-btn'); page.click('[data-act="mode"][data-v="capacity"]')
        page.wait_for_selector('#left [data-act="cappick"]', timeout=180000)
        page.click('#left [data-act="cappick"]')
        page.wait_for_selector('#right .tiles.two')
        grab(page, "capacity")
        if shots:
            page.screenshot(path="/tmp/i18n-app-1440-capacity.png")
        page.click('#more-btn'); page.click('[data-act="mode"][data-v="grid"]')
        page.wait_for_selector('#left .tbl')
        grab(page, "grid")
        if shots:
            page.screenshot(path="/tmp/i18n-app-1440-grid.png")
        page.click('[data-act="validation"]')
        page.wait_for_selector('#dlg table.val', timeout=180000)
        grab(page, "validation")
        if shots:
            page.screenshot(path="/tmp/i18n-app-1440-validation.png")
        page.keyboard.press("Escape")
        return tiles

    set_lang = "async (l) => { const m = await import('/gf-i18n.js'); m.setLang(l); }"
    with workspace(port=8196) as (page, errors):
        page.evaluate(set_lang, "de")
        page.wait_for_timeout(200)
        head = page.text_content("header.top")   # menu items under More are hidden until opened
        if "Kapazitätskarte" not in head or "Capacity map" in head:
            fail(f"header did not switch to German on the language event: {head!r}")
        page.reload()
        page.wait_for_selector("#left .req", timeout=120000)
        page.wait_for_function("!document.body.classList.contains('busy')", timeout=120000)
        tiles = tour(page, True)
        if not re.search(r"\d,\d", tiles):
            fail(f"no decimal comma in the German tiles: {tiles!r}")
        if re.search(r"\d\.\d", tiles):
            fail(f"decimal point in the German tiles: {tiles!r}")
        allde = "\n".join(t for _, t in seen)
        for w in GERMAN:
            if w.casefold() not in allde:
                fail(f"German text missing: {w!r}")
        for w in ENGLISH:
            for label, txt in seen:
                if w.casefold() in txt:
                    line = next(x for x in txt.split("\n") if w.casefold() in x)
                    fail(f"English UI text {w!r} in German mode ({label}): {line[:120]!r}")
                    break
        # back to English
        seen.clear()
        page.evaluate(set_lang, "en")
        page.reload()
        page.wait_for_selector("#left .req", timeout=120000)
        page.wait_for_function("!document.body.classList.contains('busy')", timeout=120000)
        page.click('[data-act="select"][data-v="NA-2611"]')
        page.wait_for_selector('#right .tabs')
        en = grab(page, "english")
        for w in ["Requests", "Capacity map", "Grid data", "Lowest voltage", "Busiest cable", "Why", "Fixes", "Evidence", "Does not fit",
                  "Each alone", "Arrival order", "Upload requests", "worst case", "household load"]:
            if w.casefold() not in en:
                fail(f"English text not back after switching: {w!r}")
        if not re.search(r"\d\.\d", page.inner_text('#right .tiles')):
            fail("no decimal point in the English tiles")
        if errors:
            fail(f"page errors: {errors}")
    with workspace(port=8197, width=390, height=844) as (page, errors):
        page.evaluate(set_lang, "de")
        page.reload()
        page.wait_for_selector("#left .req", timeout=120000)
        page.wait_for_function("!document.body.classList.contains('busy')", timeout=120000)
        page.click('[data-act="select"][data-v="NA-2611"]')
        page.wait_for_selector('#right .tabs')
        page.wait_for_timeout(500)
        page.screenshot(path="/tmp/i18n-app-390.png", full_page=True)
        w = page.evaluate("document.documentElement.scrollWidth")
        if w > 390:
            fail(f"German page is {w} px wide at 390 px")
        page.click('#more-btn'); page.click('[data-act="mode"][data-v="capacity"]')
        page.wait_for_selector('#left [data-act="cappick"]', timeout=180000)
        page.screenshot(path="/tmp/i18n-app-390-capacity.png", full_page=True)
        w = page.evaluate("document.documentElement.scrollWidth")
        if w > 390:
            fail(f"German capacity map is {w} px wide at 390 px")
        if errors:
            fail(f"page errors at 390 px: {errors}")


if __name__ == "__main__":
    static_check()
    if "--project" in sys.argv:
        project_check()
    elif "--static" not in sys.argv and not failures:
        browser_check()
        project_check()
    if failures:
        print(f"{len(failures)} failure(s)")
        sys.exit(1)
    print("ok")
