"""German interface check. Prints "ok" and exits 0, or prints every failure and exits 1.

    python3 scripts/check_i18n.py --scope modules        # keys of gf-checks, gf-form, gf-account, gf-lang
    python3 scripts/check_i18n.py --scope all            # keys of every web module except gf-learn.js
    python3 scripts/check_i18n.py --scope all --static   # dictionary part only, no browser

Static part: every t('…') key used in scope has a German text; dictionary values keep the key's {placeholders},
are not empty and are not the English key itself (except ALLOW). In the modules scope, t(non-literal) is an error,
because the parser cannot see such a key.
Browser part (scripts/browser.py, port 8191): switches to German with the header control and checks the Rules tab,
the cost comparison, the Year view, the new-request form and the sign-in dialog for German text, absent English text
and a decimal comma; switches back, reloads, and checks 390 px. Screenshots go to /tmp/i18n-modules-*.png.
"""
import argparse
import base64
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "src" / "gridform" / "web"
MODULES = ["gf-checks.js", "gf-form.js", "gf-account.js", "gf-lang.js"]
SKIP = {"gf-learn.js", "gf-de-app.js", "gf-de-modules.js", "gf-i18n.js"}
ALLOW = {"kW", "kWh", "kVA", "EN", "DE", "PDF", "p.u.", "OK", "pp", "Download", "Import", "Details", "1", "2", "3", "Version", "Version {n}"}   # the same word in both languages

# t('…'), t("…") or t(`…`) where t is a whole identifier (not .t( or fmt().
CALL = re.compile(r"(?<![\w.$])t\(\s*(?:'((?:[^'\\\n]|\\.)*)'|\"((?:[^\"\\\n]|\\.)*)\"|`((?:[^`\\$]|\\.)*)`)")
ANY_CALL = re.compile(r"(?<![\w.$])t\(\s*(?!['\"`])([^)\n]{0,40})")
PH = re.compile(r"\{(\w+)\}")


def unescape(s):
    return re.sub(r"\\(.)", lambda m: {"n": "\n", "t": "\t"}.get(m.group(1), m.group(1)), s)


def keys_in(path):
    text = path.read_text(encoding="utf-8")
    keys = [unescape(next(g for g in m.groups() if g is not None)) for m in CALL.finditer(text)]
    # identifiers named t that are not the translation function: arrow/loop variables such as (t) => or const t =
    dynamic = [m.group(1).strip() for m in ANY_CALL.finditer(text)]
    return keys, dynamic


def load_dict(name):
    src = (WEB / name).read_text(encoding="utf-8")
    url = "data:text/javascript;base64," + base64.b64encode(src.encode()).decode()
    out = subprocess.run(["node", "--input-type=module", "-e", f"const m = await import({json.dumps(url)}); console.log(JSON.stringify(m.default));"],
                         capture_output=True, text=True, check=False)
    if out.returncode:
        raise SystemExit(f"FAIL: could not load {name}:\n{out.stderr}")
    return json.loads(out.stdout)


def static(scope):
    fails, warns = [], []
    files = [WEB / f for f in MODULES] if scope == "modules" else sorted(p for p in WEB.glob("*.js") if p.name not in SKIP)
    used = {}
    for path in files:
        keys, dynamic = keys_in(path)
        for k in keys:
            used.setdefault(k, path.name)
        for d in dynamic:
            (fails if scope == "modules" else warns).append(f"{path.name}: t() with a non-literal key: t({d}…")
    mod, app = load_dict("gf-de-modules.js"), load_dict("gf-de-app.js")
    de = mod if scope == "modules" else {**app, **mod}
    for k, where in sorted(used.items(), key=lambda kv: (kv[1], kv[0])):
        if k not in de:
            fails.append(f"missing German text ({where}): {k!r}")
    checked = {"gf-de-modules.js": mod} if scope == "modules" else {"gf-de-modules.js": mod, "gf-de-app.js": app}
    for name, d in checked.items():
        for k, v in d.items():
            if not isinstance(v, str) or not v.strip():
                fails.append(f"{name}: empty value for {k!r}")
            elif v == k and k not in ALLOW:
                fails.append(f"{name}: value is the English key: {k!r}")
            elif sorted(PH.findall(k)) != sorted(PH.findall(v)):
                fails.append(f"{name}: placeholders differ for {k!r}: {sorted(set(PH.findall(k)))} vs {sorted(set(PH.findall(v)))}")
    if scope == "modules":
        unused = sorted(set(mod) - set(used))
        warns += [f"gf-de-modules.js: entry not used by the modules: {k!r}" for k in unused]
    return fails, warns, len(used), len(mod)


# ---------- browser ----------
# Texts the modules render in German, and English texts from the same areas that must be gone.
GERMAN = [
    # Rules tab
    "Drei Prüfungen nach den deutschen Anschlussregeln",
    "Spannungsänderung", "Einphasiger Anschluss", "Kurzschluss und Schutz",
    "Diese Regel gilt für Erzeugungsanlagen",
    "Dreiphasig", "Einphasig", "Abgangssicherung", "Hausanschlusssicherung",
    "Annahmen dieser Prüfung", "Erläuterungen des Rechenkerns werden auf Englisch angezeigt.",
    "Kurzschlussstrom entlang des Abgangs", "Abgangssicherung trägt die Last",
    "Netzstärke",
    # Fixes: cost comparison
    "Vergleich nach Kosten", "Kosten sind Planungsannahmen, keine offiziellen Preise.",
    "Maßnahme · Kostenträger · Vorlaufzeit", "Kosten", "Leistung", "Zweites Kabel",
    "Kostenannahmen bearbeiten", "Neu berechnen", "Netzbetreiber",
    # Day -> Year
    "Tag", "Jahr", "Haushaltslast", "Wie heute",
    "Stunden außerhalb, mit der Anfrage", "Nicht gelieferte Energie",
    "Viertelstunden außerhalb eines Grenzwerts, je Monat", "Auslastung des Transformators im Jahresverlauf",
    "Mär", "Okt",
    # new-request form
    "Netzanschlussantrag", "Neue Anfrage", "Antragsteller", "Ladeeinrichtung", "PV-Anlage", "Leistung in kW",
    "Anschlusspunkt", "Geplanter Zeitpunkt", "Hinzufügen und prüfen", "Abbrechen",
    # sign-in dialog
    "Anmelden", "Konto erstellen", "Benutzername", "Passwort",
]
ENGLISH = [
    "Three checks from the German connection rules", "3 % voltage change", "Single-phase connection",
    "Short circuit and protection", "This rule is for generators", "Three-phase", "Assumptions behind this check",
    "Feeder fuse", "House connection fuse", "Fault current along the feeder", "Grid strength",
    "Feeder fuse carries the load", "Room before the request",
    "Compare by cost", "Costs are planning assumptions", "Option · who pays · lead time", "Edit cost assumptions",
    "Recalculate", "grid operator", "Lay a second cable",
    "Household demand", "As today", "Hours outside, with the request", "Energy not delivered",
    "Quarter-hours outside a limit", "Transformer loading over the year",
    "New request", "Applicant", "EV charger", "Solar system", "Power in kW", "Connection point", "Planned start",
    "Add and check", "Cancel", "Create account", "Username", "Password",
]
GERMAN_BACK = ["Compare by cost", "Edit cost assumptions", "Household demand", "Hours outside, with the request"]


def browser():
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from browser import workspace  # noqa: E402
    LONG = 240_000
    fails = []

    def need(cond, msg):
        if not cond:
            fails.append(msg)
            print("FAIL:", msg)
        return cond

    def shot(page, name, tall=True):
        size = page.viewport_size
        if tall:
            page.set_viewport_size({"width": size["width"], "height": 3200})
            page.wait_for_timeout(150)
        page.screenshot(path=f"/tmp/i18n-modules-{name}.png")
        if tall:
            page.set_viewport_size(size)

    def tab(page, name):
        page.click(f'[data-act="tab"][data-v="{name}"]')
        page.wait_for_selector(f'[data-act="tab"][data-v="{name}"][aria-selected="true"]')

    def rules_ready(page):
        page.wait_for_function("document.querySelectorAll('.ck').length === 3 && !document.querySelector('.ck .loading')", timeout=LONG)

    def idle(page):
        page.wait_for_function("!document.body.classList.contains('busy')", timeout=LONG)

    seen = []   # visible text of every area the modules render, in German
    # innerText follows CSS text-transform; compare the text as written
    PLAIN = "document.head.insertAdjacentHTML('beforeend', '<style>* { text-transform: none !important }</style>')"

    with workspace(port=8191, width=1440) as (page, errors):
        EV = "NA-2611"
        page.wait_for_selector(f'[data-act="select"][data-v="{EV}"]', timeout=LONG)
        idle(page)
        page.evaluate(PLAIN)
        # the control
        need(page.get_attribute("#langsw [role=group]", "aria-label") == "Language / Sprache", "language control has no accessible name")
        need(page.get_attribute('#langsw [data-lang="en"]', "aria-pressed") == "true", "EN is not pressed at the start")
        page.click('#langsw [data-lang="de"]')
        need(page.get_attribute('#langsw [data-lang="de"]', "aria-pressed") == "true", "DE is not pressed after the switch")
        need(page.evaluate("document.documentElement.lang") == "de", "<html lang> is not de")

        page.click(f'[data-act="select"][data-v="{EV}"]')
        page.wait_for_selector(f'.head .eyebrow:has-text("{EV}")')
        tab(page, "rules")
        rules_ready(page)
        page.click('[data-act="ck-phases"][data-v="1"]')
        page.wait_for_selector(".ck-ph [data-ck-rule]", timeout=LONG)
        rules = page.inner_text(".tabbody")
        seen.append(rules)
        # numbers the modules format (server sentences keep their English decimal point)
        nums = page.eval_on_selector_all(".ck .num, .ck .tv", "els => els.map(e => e.innerText)")
        need(any(re.search(r"\d,\d", n) for n in nums), f"no number with a decimal comma in the Rules tab: {nums}")
        bad = [n for n in nums if re.search(r"\b0\.\d|\d\.\d{1,2}(?!\d)", n)]
        need(not bad, f"a number with a decimal point in the Rules tab: {bad}")
        page.click('[data-act="ck-phases"][data-v="3"]')
        page.wait_for_selector(".ck-ph .ck-st", timeout=LONG)
        rules_ready(page)
        shot(page, "rules-1440")

        tab(page, "fixes")
        page.click('[data-act="ck-cost"]')
        page.wait_for_selector(".ck-tbl tbody tr", timeout=LONG)
        page.click('[data-act="ck-row"][data-v="parallel_cable"]')
        page.click(".ck-edit summary")
        seen.append(page.inner_text(".ck-cost"))
        shot(page, "fixes-1440")

        tab(page, "day")
        page.click('[data-act="ck-view"][data-v="year"]')
        page.wait_for_selector(".ck-year .tiles", timeout=LONG)
        seen.append(page.inner_text(".tabbody"))
        shot(page, "year-1440")

        page.click('#left [data-act="form-new"]')
        page.wait_for_selector("dialog#dlg[open] #f-p")
        seen.append(page.inner_text("dialog#dlg"))
        shot(page, "form-1440", tall=False)
        page.click('[data-act="form-cancel"]')
        page.wait_for_function("!document.getElementById('dlg').open")

        page.click('#account [data-act="acct-signin"]')
        page.wait_for_selector("dialog#dlg[open] #a-user")
        page.click('[data-act="acct-mode"][data-v="new"]')
        seen.append(page.inner_text("dialog#dlg"))
        shot(page, "signin-1440", tall=False)
        page.click('[data-act="acct-close"]')
        page.wait_for_function("!document.getElementById('dlg').open")

        text = "\n".join(seen)
        for g in GERMAN:
            need(g in text, f"German text missing: {g!r}")
        for e in ENGLISH:
            need(e not in text, f"English text still shown in German: {e!r}")
        need(len(GERMAN) >= 25 and len(ENGLISH) >= 25, "need 25+ expected and 25+ absent strings")

        # header at 1280 px signed in, in German: one row
        page.evaluate("""fetch('/api/auth/register', {method: 'POST', headers: {'content-type': 'application/json'},
                         body: JSON.stringify({username: 'i18n-check', password: 'correct-horse-battery'})})""")
        page.reload()
        page.wait_for_selector('#account .acct-btn', timeout=LONG)
        idle(page)
        page.evaluate(PLAIN)
        for w in (1280, 1440):
            page.set_viewport_size({"width": w, "height": 900})
            page.wait_for_timeout(200)
            h = page.evaluate("document.querySelector('.top').getBoundingClientRect().height")
            mids = page.evaluate("[...document.querySelectorAll('.top > *:not(.progress)')].filter(e => e.getClientRects().length).map(e => { const r = e.getBoundingClientRect(); return Math.round(r.top + r.height / 2); })")
            need(max(mids) - min(mids) < 10, f"header is not one row at {w} px in German: centres {mids}, height {h}")
            page.screenshot(path=f"/tmp/i18n-modules-header-{w}.png", clip={"x": 0, "y": 0, "width": w, "height": 120})
        need(page.evaluate("document.documentElement.lang") == "de", "German was not kept after reload")
        need(page.get_attribute('#langsw [data-lang="de"]', "aria-pressed") == "true", "DE not pressed after reload")

        # 390 px, German, Rules tab open: no horizontal overflow (signed in, the app opens on Projects: back to Requests)
        page.click('#modes [data-act="mode"][data-v="requests"]')
        idle(page)
        page.set_viewport_size({"width": 390, "height": 844})
        page.click(f'[data-act="select"][data-v="{EV}"]')
        page.wait_for_selector(f'.head .eyebrow:has-text("{EV}")')
        tab(page, "rules")
        rules_ready(page)
        page.wait_for_timeout(300)
        sw = page.evaluate("document.documentElement.scrollWidth")
        need(sw <= 390, f"horizontal overflow at 390 px in German Rules: scrollWidth {sw}")
        page.evaluate("document.querySelector('.ck').scrollIntoView()")
        page.screenshot(path="/tmp/i18n-modules-390-rules.png", full_page=True)
        tab(page, "fixes")
        page.click('[data-act="ck-cost"]')
        page.wait_for_selector(".ck-tbl tbody tr", timeout=LONG)
        need(page.evaluate("document.documentElement.scrollWidth") <= 390, "horizontal overflow at 390 px in German Fixes")
        tw = page.evaluate("(() => { const s = document.querySelector('.ck-cost .scroll'); return [s.scrollWidth, s.clientWidth]; })()")
        need(tw[0] <= tw[1], f"the German cost table scrolls sideways at 390 px: {tw}")
        page.screenshot(path="/tmp/i18n-modules-390-fixes.png", full_page=True)
        tab(page, "day")
        page.click('[data-act="ck-view"][data-v="year"]')
        page.wait_for_selector(".ck-year .tiles", timeout=LONG)
        need(page.evaluate("document.documentElement.scrollWidth") <= 390, "horizontal overflow at 390 px in German Year")
        page.screenshot(path="/tmp/i18n-modules-390-year.png", full_page=True)
        page.locator('#left [data-act="form-new"]').first.click()
        page.wait_for_selector("dialog#dlg[open] #f-p")
        need(page.evaluate("document.documentElement.scrollWidth") <= 390, "horizontal overflow at 390 px in the German form")
        page.screenshot(path="/tmp/i18n-modules-390-form.png")
        page.click('[data-act="form-cancel"]')
        page.wait_for_function("!document.getElementById('dlg').open")

        # back to English: the English texts return, the German ones go
        page.set_viewport_size({"width": 1440, "height": 900})
        page.click('#langsw [data-lang="en"]')
        need(page.evaluate("document.documentElement.lang") == "en", "<html lang> is not en after switching back")
        tab(page, "fixes")
        page.wait_for_selector(".ck-cost")
        tab(page, "day")
        page.wait_for_selector(".ck-year .tiles", timeout=LONG)
        back = page.inner_text(".tabbody")
        tab(page, "fixes")
        back += page.inner_text(".ck-cost")
        for e in GERMAN_BACK:
            need(e in back, f"English text did not return: {e!r}")
        need("Haushaltslast" not in back and "Neu berechnen" not in back, "German text left after switching back")
        page.reload()
        page.wait_for_selector("#langsw [data-lang]", timeout=LONG)
        need(page.evaluate("document.documentElement.lang") == "en", "English was not kept after reload")
        need(errors == [], f"page errors: {errors}")
    return fails


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scope", choices=["modules", "all"], default="modules")
    ap.add_argument("--static", action="store_true", help="dictionary part only")
    a = ap.parse_args()
    fails, warns, n_used, n_mod = static(a.scope)
    for w in warns:
        print("warning:", w)
    for f in fails:
        print("FAIL:", f)
    print(f"{n_used} keys in scope, {n_mod} entries in gf-de-modules.js")
    if not fails and not a.static:
        fails += browser()
    if fails:
        sys.exit(1)
    print("ok")


if __name__ == "__main__":
    main()
