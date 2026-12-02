"""Browser check for one workflow (docs/specs/2026-12-01-one-workflow-cleanup.md): signed out the app opens on the
sign-in screen; signed in it opens on Projects. Inside a project every header and menu item (Projects, the project
bar, the version picker, Undo, Download, the language switch and the account menu) and the request panel keep the
project (body.in-project) or show the Projects list, and the legacy desk is gone: no network picker, no 1-2-3 steps,
no File or More menu, no "Leave project". The project views (decision 3): Map, Capacity, Grid data and Evidence each
keep the project bar, History, Undo, Download and the step list; Capacity lists the homes and a picked home offers
Add connection here, Grid data shows the transformer in kVA, Evidence the PowerFactory comparison (0.99848); Ctrl+Z
works in a view and keeps it; the labels are German in German. Exits non-zero on the first failure and prints "ok".

    PYTHONPATH=src python scripts/check_ui_one_workflow.py
Screenshots: /tmp/ui-one-workflow-*.png
"""
import re
import sys

from browser import workspace

LONG = 300000
LEGACY = "#net, #modes .step, #file-btn, #filemenu, #more-btn, #more-menu, #more-leave, a[href$='studio.html']"


def check(cond, msg):
    if not cond:
        print("FAIL:", msg)
        sys.exit(1)


def idle(page):
    page.wait_for_function("!document.body.classList.contains('busy')", timeout=LONG)


def where(page):
    """'project' (body.in-project and the project bar), 'projects' (the Projects page) or 'other'."""
    return page.evaluate("""() => { const pj = document.body.classList.contains('in-project');
      if (pj && !document.getElementById('pjbar').hidden) return 'project';
      return pj && document.querySelector('#right .pj-card, #right [data-act="pj-demo"], #left [data-act="pj-new"], #left [data-act="acct-signin"]') ? 'projects' : 'other'; }""")


def no_legacy(page, label):
    check(page.locator(LEGACY).count() == 0, f"{label}: legacy navigation in the page")
    text = page.inner_text("body")
    for word in ("Leave project", "Planning Studio", "Continue without an account", "Plan step", "My projects", "Save project"):
        check(word not in text, f"{label}: {word!r} in the page")


def after(page, label, allowed=("project", "projects")):
    page.wait_for_timeout(250)
    idle(page)
    w = where(page)
    page.screenshot(path=f"/tmp/ui-one-workflow-{label}.png")
    check(w in allowed, f"{label}: the page left the project and Projects (shows {w!r})")
    no_legacy(page, label)


def header_items(page):
    """Every visible control in the header, as (selector, label), Finalize and Sign out last-excluded."""
    return page.evaluate("""() => [...document.querySelectorAll('header.top button, header.top select')]
      .filter((e) => e.getClientRects().length && !e.disabled)
      .map((e, i) => { e.dataset.owf = i; return [`[data-owf="${i}"]`, (e.dataset.act || e.id || e.tagName) + ':' + (e.dataset.v || e.dataset.lang || '')]; })""")


VIEW_LABELS = {"en": ["Map", "Capacity", "Grid data", "Evidence"], "de": ["Karte", "Kapazität", "Netzdaten", "Nachweise"]}


def view(page, v):
    page.click(f'#pjviews [data-act="pj-view"][data-v="{v}"]')
    idle(page)
    check(page.get_attribute(f'#pjviews [data-act="pj-view"][data-v="{v}"]', "aria-pressed") == "true", f"view {v}: its button is not pressed")


def project_frame(page, label):
    """What every view keeps: the project bar with History, Undo and Download, and the step list."""
    for sel in ("#pjbar .pj-name", "#pj-ver", '#pjbar [data-act="pj-undo"]', '#pjbar [data-act="pj-dl-menu"]', '#left [data-act="pj-step"]'):
        check(page.is_visible(sel), f"{label}: {sel} is not visible")


def views(page):
    """The project views, from the Map and back to it."""
    if page.get_attribute('#langsw [data-lang="en"]', "aria-pressed") != "true":   # the header sweep may end in German
        page.click('#langsw [data-lang="en"]')
        idle(page)
    view(page, "map")
    labels = page.eval_on_selector_all('#pjviews [data-act="pj-view"]', "els => els.map((e) => e.textContent.trim())")
    check(labels == VIEW_LABELS["en"], f"view switch labels: {labels}")
    # a home clicked on the map: its popup links to the Capacity view, which opens with that home selected
    page.evaluate("() => { const c = document.querySelector('[data-layer=\"names\"]'); c.checked = true; c.dispatchEvent(new Event('change', { bubbles: true })); }")
    page.wait_for_timeout(600)
    label = page.locator('#scene .labels .lb[data-bus^="home_"]').nth(3)
    box = label.bounding_box()
    for dy in (18, 30, 44, 8):
        page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] + dy)
        page.wait_for_timeout(400)
        if page.locator("#inspector:not([hidden])").count():
            break
    check(page.locator("#inspector:not([hidden])").count(), "a click below a home label opens the home popup")
    home = page.get_attribute("#inspector", "data-bus")
    page.click('#inspector [data-act="pj-view"][data-v="capacity"]')
    idle(page)
    check(page.get_attribute('#pjviews [data-act="pj-view"][data-v="capacity"]', "aria-pressed") == "true", "the popup link did not open the Capacity view")
    page.wait_for_selector('#capacity-home', timeout=LONG)
    check(page.input_value('#capacity-home') == home, 'selected capacity home matches map selection')
    check(page.locator('#inspector [data-act="pj-view"]').count() == 0, "the Capacity view still links to itself")
    page.evaluate("() => { const c = document.querySelector('[data-layer=\"names\"]'); c.checked = false; c.dispatchEvent(new Event('change', { bubbles: true })); }")
    page.click('#inspector [data-act="insp-close"]')
    view(page, "map")
    # Capacity: the note, the homes; a picked home offers the project's add-request flow
    view(page, "capacity")
    page.wait_for_selector('#capacity-home', timeout=LONG)
    after(page, "view-capacity", ("project",))
    project_frame(page, "capacity")
    check("Selected saved version and step" in page.inner_text("#right"), "capacity: saved-step context missing")
    page.select_option('#capacity-home', index=1)
    page.click('[data-act=project-capacity]')
    page.wait_for_selector('[data-project-capacity]', timeout=LONG)
    check(page.inner_text('#right [data-act="pj-home-request"]').strip() == "Add connection here", "capacity: no Add connection here")
    after(page, "view-capacity-home", ("project",))
    # Add connection here leads back into the workflow: the Map view's add form for that home; adding saves a version
    bus = page.get_attribute('#right [data-act="pj-home-request"]', "data-v")
    before = page.inner_text("#pjbar .pj-save").strip()
    page.click('#right [data-act="pj-home-request"]')
    page.wait_for_selector("#pj-one-home", timeout=LONG)
    check(page.get_attribute('#pjviews [data-act="pj-view"][data-v="map"]', "aria-pressed") == "true", "Add connection here did not return to the Map")
    check(page.input_value("#pj-one-home") == bus.split("_")[-1], f"the add form is not for {bus}")
    page.fill("#pj-one-kw", "3.7")
    page.click('form[data-form="pj-one"] button[type="submit"]')
    page.wait_for_function("(b) => document.querySelector('#pjbar .pj-save')?.textContent.trim() !== b", arg=before, timeout=LONG)
    idle(page)
    after(page, "view-capacity-added", ("project",))
    # Grid data: the step's transformer in kVA and the feeders
    view(page, "grid")
    page.wait_for_selector("#right [data-grid-trafo]", timeout=LONG)
    after(page, "view-grid", ("project",))
    project_frame(page, "grid data")
    kva = page.inner_text("#right [data-grid-trafo]")
    check(re.search(r"\d+ kVA", kva), f"grid data: no transformer kVA ({kva!r})")
    check(page.locator('#right tr[data-act="feeder"]').count() > 0, "grid data: no feeder table")
    # Evidence: the reference circuit, PowerFactory, validation, how results are checked; no map
    view(page, "evidence")
    page.wait_for_selector("#right .rf-tbl", timeout=LONG)
    page.wait_for_selector("#right [data-ev-val]", timeout=LONG)
    after(page, "view-evidence", ("project",))
    project_frame(page, "evidence")
    text = page.text_content("#right")   # headings are upper-cased by CSS in inner_text
    check("0.99848" in text and "0.9984814" in text and "tests/test_reference_powerfactory.py" in text, "evidence: the PowerFactory comparison is missing")
    check("How the results are checked" in text, "evidence: How the results are checked is missing")
    check(not page.is_visible("#stage"), "evidence: the map is still shown")
    # a step action from a non-map view opens the step's content on the map: Check the grid shows the grid-health verdict
    page.click('[data-act="pj-check"]')
    idle(page)
    check(page.get_attribute('#pjviews [data-act="pj-view"][data-v="map"]', "aria-pressed") == "true", "Check the grid in Evidence did not switch to the Map")
    page.wait_for_selector("#right .head .verdict", timeout=LONG)
    check(page.is_visible("#stage"), "Check the grid in Evidence: the map is not shown")
    view(page, "evidence")
    # German labels
    page.click('#langsw [data-lang="de"]')
    idle(page)
    labels = page.eval_on_selector_all('#pjviews [data-act="pj-view"]', "els => els.map((e) => e.textContent.trim())")
    check(labels == VIEW_LABELS["de"], f"German view switch labels: {labels}")
    check("0,99848" in page.text_content("#right") and "Wie die Ergebnisse geprüft werden" in page.text_content("#right"), "evidence in German")
    view(page, "capacity")
    check("gespeicherte version" in page.inner_text("#right").lower(), "saved-step capacity note in German")
    after(page, "view-capacity-de", ("project",))
    page.click('#langsw [data-lang="en"]')
    idle(page)
    # back to the Map: the step's own panel and the 3D view
    view(page, "map")
    after(page, "view-map", ("project",))
    project_frame(page, "map")
    check(page.is_visible("#stage") and page.locator("#right .pj-todo, #right [data-act='pj-req'], #right .pj-summary").count() > 0, "map: the step panel or the map is missing")


def undo_in_view(page):
    """Ctrl+Z in the Grid data view saves the restore as a new version and stays in that view and the project."""
    if page.is_disabled('#pjbar [data-act="pj-undo"]'):
        return
    view(page, "grid")
    before = page.inner_text("#pjbar .pj-save")
    page.locator("#right .head h2").click()
    page.keyboard.press("Control+z")
    page.wait_for_function("(b) => document.querySelector('#pjbar .pj-save')?.textContent.trim() !== b && !document.body.classList.contains('busy')", arg=before.strip(), timeout=LONG)
    page.wait_for_selector("#right [data-grid-trafo]", timeout=LONG)
    after(page, "view-grid-undo", ("project",))
    check(page.get_attribute('#pjviews [data-act="pj-view"][data-v="grid"]', "aria-pressed") == "true", "Ctrl+Z left the Grid data view")
    view(page, "map")


def run():
    with workspace(port=8232) as (page, errors):
        idle(page)
        # signed out: the sign-in screen, nothing else to go to
        page.wait_for_selector('#left [data-act="acct-signin"]')
        after(page, "signed-out", ("projects",))
        page.evaluate("""fetch('/api/auth/register', {method: 'POST', headers: {'content-type': 'application/json'},
                         body: JSON.stringify({username: 'one-workflow', password: 'correct-horse-battery'})})""")
        page.wait_for_timeout(500)
        page.reload()
        page.wait_for_selector("#account .acct-btn", timeout=LONG)
        # signed in: Projects
        page.wait_for_selector('#right [data-act="pj-demo"]', timeout=LONG)
        after(page, "projects", ("projects",))
        # a project: a copy of the first demo
        page.click('#right [data-act="pj-demo"] >> nth=0')
        page.wait_for_selector("#pjbar:not([hidden]) .pj-save", timeout=LONG)
        after(page, "project", ("project",))

        # every header control, one at a time; each is followed by Escape, and the project is opened again if it was left
        seen = set()
        for _ in range(40):
            todo = [(sel, label) for sel, label in header_items(page) if label not in seen
                    and not label.startswith(("pj-finalize", "acct-signout", "pj-dl:"))]
            if not todo:
                break
            sel, label = todo[0]
            seen.add(label)
            if page.locator(sel).evaluate("e => e.tagName") == "SELECT":
                values = page.locator(sel).evaluate("e => [...e.options].map((o) => o.value)")
                page.select_option(sel, values[-1])
            else:
                page.click(sel)
            after(page, "header-" + "".join(c if c.isalnum() else "-" for c in label))
            for menu in ("#pj-dl-menu", "#acct-menu"):   # the menus' own items, without downloading or signing out
                if page.is_visible(menu):
                    items = page.eval_on_selector_all(f"{menu} [role=menuitem]", "els => els.map((e) => e.dataset.act + ':' + (e.dataset.v || ''))")
                    check(items and all(i.startswith(("pj-dl:", "acct-signout")) for i in items), f"{menu} holds only downloads or Sign out: {items}")
            page.keyboard.press("Escape")
            page.mouse.click(5, 880)   # closes any open menu
            if where(page) == "projects":
                page.click('#right [data-act="pj-open"] >> nth=0')
                page.wait_for_selector("#pjbar:not([hidden]) .pj-save", timeout=LONG)
            if page.is_visible('[data-act="pj-newest"]'):
                page.click('[data-act="pj-newest"]')
            idle(page)
        check(any(l.startswith("mode:projects") for l in seen) and any(l.startswith("lang") or ":de" in l or ":en" in l for l in seen),
              f"the header sweep reached Projects and the language switch: {sorted(seen)}")

        # the project views (Map, Capacity, Grid data, Evidence), ending on the Map
        views(page)

        # the request panel of the last request step: its tabs keep the project
        last = page.locator('#left [data-act="pj-step"]').count() - 1
        page.click(f'#left [data-act="pj-step"][data-v="{last}"]')
        idle(page)
        if page.locator('#right [data-act="pj-req"]').count():
            page.wait_for_selector('#right [data-act="pj-req"]:not([disabled])', timeout=LONG)
            page.click('#right [data-act="pj-req"] >> nth=0')
            page.wait_for_selector("#right .tabs")
            for tab in ("why", "fixes", "rules", "day", "evidence"):
                page.click(f'#right [data-act="tab"][data-v="{tab}"]')
                after(page, f"request-{tab}", ("project",))
            page.click('#right [data-act="pj-req-back"]')
            after(page, "request-back", ("project",))
        undo_in_view(page)
        check(not errors, f"page errors: {errors}")
    print(f"header items checked: {', '.join(sorted(seen))}")
    print("ok")


if __name__ == "__main__":
    run()
