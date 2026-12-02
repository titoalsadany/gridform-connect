"""Browser check for grid projects (0.6 phase B1): the Projects page, New project, and the workspace with grid health,
a preview, Use this fix, reload and the version picker; the header is one row at 1280 px in English and German, in and
out of a project. Exits non-zero on the first failure and prints "ok".

    PYTHONPATH=src python scripts/check_ui_project.py
Screenshots: /tmp/ui-project-*.png
"""
import secrets
import sys

from browser import workspace

PASSWORD = "correct-horse-battery"
HEALTH = 300000   # the first grid health of the village under stress runs every case once per option


def check(cond, msg):
    if not cond:
        print("FAIL:", msg)
        sys.exit(1)


def idle(page):
    page.wait_for_function("!document.body.classList.contains('busy')", timeout=HEALTH)


def steps(page):
    return page.locator('#left .pj-steps [data-act="pj-step"]').count()


def saved(page, n):
    page.wait_for_selector(f'#pjbar .pj-save.ok:has-text("Saved · version {n}")', timeout=HEALTH)


def server_version(page):
    return page.evaluate("async () => (await (await fetch('/api/grid-projects/' + localStorage.getItem('gridform.project'))).json()).project.version")


def no_overflow(page, width, label):
    page.set_viewport_size({"width": width, "height": 844 if width < 600 else 900})
    page.wait_for_timeout(300)
    sw = page.evaluate("document.documentElement.scrollWidth")
    page.screenshot(path=f"/tmp/ui-project-{label}-{width}.png")
    check(sw <= width, f"{label}: no horizontal overflow at {width} px (scrollWidth {sw})")


def one_row(page, label):
    """Header at the current width: its own items on one line; in a project, the project bar is a second band of one line."""
    r = page.evaluate("""() => { const vis = (e) => e.getClientRects().length > 0;
      const mids = (sel) => [...document.querySelectorAll(sel)].filter(vis).map((e) => { const b = e.getBoundingClientRect(); return Math.round(b.top + b.height / 2); });
      return { top: mids('header.top > *:not(.progress):not(.pjbar)'), bar: mids('#pjbar > *'), pj: vis(document.getElementById('pjbar')),
               h: Math.round(document.querySelector('header.top').getBoundingClientRect().height) }; }""")
    page.screenshot(path=f"/tmp/ui-project-header-{label}.png", clip={"x": 0, "y": 0, "width": 1280, "height": 150})
    spread = lambda m: max(m) - min(m) if m else 0
    check(spread(r["top"]) < 10 and spread(r["bar"]) < 10 and r["h"] <= (130 if r["pj"] else 66),
          f"{label}: header is not one row at 1280 px: {r}")


def header_rows(page):
    """One header row at 1280 px in English and German, outside a project (Projects page, Requests) and inside one;
    in a project the network, 1-2-3 and the File menu step aside, and More › Leave project goes back."""
    page.set_viewport_size({"width": 1280, "height": 900})
    gone = "#net, #modes .step, #file-btn"
    for lang in ("en", "de"):
        page.click(f'#langsw [data-lang="{lang}"]')
        page.click("#pj-nav")
        page.wait_for_selector("#right .pj-card")
        one_row(page, f"{lang}-projects")
        page.click('#right [data-act="pj-open"]')
        page.wait_for_selector("#pjbar:not([hidden]) .pj-save", timeout=HEALTH)
        idle(page)
        one_row(page, f"{lang}-project")
        check(page.eval_on_selector_all(gone, "els => els.every(e => !e.getClientRects().length)"), f"{lang}: network, steps and File hidden in a project")
        page.click("#more-btn")
        check(page.is_visible("#more-leave"), f"{lang}: Leave project under More")
        page.click("#more-leave")
        page.wait_for_selector('#modes .step[data-v="requests"][aria-current="page"]')
        idle(page)
        check(not page.is_visible("#pjbar") and page.is_visible("#net") and page.is_visible('#modes .step[data-v="plan"]'),
              f"{lang}: Leave project returns to the classic tools")
        one_row(page, f"{lang}-requests")
        page.click("#more-btn")
        check(not page.is_visible("#more-leave"), f"{lang}: no Leave project outside a project")
        page.keyboard.press("Escape")
    page.click('#langsw [data-lang="en"]')
    page.set_viewport_size({"width": 1440, "height": 900})


def run():
    with workspace(port=8171) as (page, errors):
        idle(page)
        # signed out: Projects asks to sign in, and the rest of the app stays usable
        page.click("#pj-nav")
        page.wait_for_selector('#left:has-text("Sign in to keep projects")')
        no_overflow(page, 390, "signed-out")
        page.set_viewport_size({"width": 1440, "height": 900})
        page.click('#left [data-act="mode"][data-v="requests"]')
        page.wait_for_selector("#left .req")

        # sign up: the header gets Projects, and the page lists no project yet
        user = "proj_" + secrets.token_hex(4)
        page.click('[data-act="acct-signin"]')
        page.click('[data-act="acct-mode"][data-v="new"]')
        page.fill("#a-user", user)
        page.fill("#a-pass", PASSWORD)
        page.click('dialog#dlg button[type="submit"]')
        page.wait_for_selector(".acct-user")
        page.click("#pj-nav")
        page.wait_for_selector('#right:has-text("No projects yet")')

        # New project: name, network, load assumption with its sentence
        page.click('[data-act="pj-new"]')
        page.wait_for_selector("#pj-name")
        check(page.locator('input[name="net"]').count() == 7, "seven networks to choose from")
        check("This choice changes the answer, so it stays visible on every screen." in page.inner_text("#right"), "assumption sentence")
        page.fill("#pj-name", "Village test")
        page.check('input[name="net"][value="simbench_rural3_v1"]', force=True)
        page.check('input[name="assumption"][value="stress"]', force=True)
        no_overflow(page, 390, "new")
        no_overflow(page, 1280, "new")
        page.set_viewport_size({"width": 1440, "height": 900})
        page.click('form[data-form="pj-new"] button[type="submit"]')
        saved(page, 0)
        check("Stress test 70–100 %" in page.inner_text("#pjbar .pj-chip"), "assumption chip in the header")
        check("Village test" in page.inner_text("#pjbar .pj-name"), "project name in the header")
        check(steps(page) == 1, f"one step after creation, got {steps(page)}")

        # grid health: the low voltage at Home 24, the tap step first among the holding options
        page.wait_for_selector("#right .pj-probs li", timeout=HEALTH)
        idle(page)
        first = page.inner_text("#right .pj-probs li >> nth=0")
        check("Home 24" in first and "0.8986" in first, f"worst problem at Home 24 with 0.8986: {first!r}")
        holding = page.eval_on_selector_all('#right .pj-opts [data-act="pj-preview"]',
                                            "els => els.filter(e => e.querySelector('.fix-w.ok')).map(e => e.dataset.v)")
        check(holding and holding[0] == "tap_step:-1", f"first holding option is the tap step: {holding}")
        page.screenshot(path="/tmp/ui-project-health-1440.png")
        # the map: the worst case is painted, its labels sit at real positions (a map shown again after the
        # Projects page once lost its size and drew nothing), and Home 24 is labelled outside the limit
        page.wait_for_timeout(800)
        placed = page.eval_on_selector_all("#scene .labels .lb", "els => els.map(e => e.style.transform)")
        check(placed and all("translate(" in x and "NaN" not in x for x in placed), f"map labels placed: {placed[:3]}")
        check(page.locator('#scene .labels .lb.bad:has-text("Home 24")').count() == 1, "Home 24 labelled outside the limit on the map")

        # preview: amber dashed banner, nothing saved
        page.click('#right [data-act="pj-preview"][data-v="tap_step:-1"]')
        page.wait_for_selector("#right .pj-preview")
        check(page.eval_on_selector("#right .pj-preview", "e => getComputedStyle(e).borderTopStyle") == "dashed", "preview banner is dashed")
        check("Preview, not saved" in page.inner_text("#pjbar") and "Preview, not saved" in page.inner_text("#right .pj-preview"), "preview state shown")
        check(server_version(page) == 0, "a preview does not save a version")
        page.screenshot(path="/tmp/ui-project-preview-1440.png")
        page.click('#right [data-act="pj-back"]')
        page.wait_for_selector("#right .pj-preview", state="detached")
        saved(page, 0)
        page.click('#right [data-act="pj-preview"][data-v="tap_step:-1"]')

        # Use this fix: version 1 with two steps, and the grid holds
        page.click('#right [data-act="pj-use"]')
        saved(page, 1)
        check(steps(page) == 2, f"two steps after the fix, got {steps(page)}")
        check(page.get_attribute('#left [data-act="pj-step"][aria-selected="true"]', "data-v") == "1", "the new step is selected")
        page.wait_for_selector("#right .pj-fits", timeout=HEALTH)
        check(server_version(page) == 1, "the fix is saved on the server")
        idle(page)
        page.screenshot(path="/tmp/ui-project-fixed-1440.png")
        page.click('[data-act="pj-ba"][data-v="before"]')
        page.wait_for_selector('[data-act="pj-ba"][data-v="before"][aria-pressed="true"]')
        idle(page)

        # reload: the same project opens again
        page.reload()
        saved(page, 1)
        check(steps(page) == 2, f"still two steps after reload, got {steps(page)}")
        page.wait_for_selector("#right .pj-fits", timeout=HEALTH)
        idle(page)
        no_overflow(page, 390, "workspace")
        no_overflow(page, 1280, "workspace")

        # version picker: version 0 opens read-only
        page.select_option("#pj-ver", "0")
        page.wait_for_selector("#left .pj-ro")
        check("read only" in page.inner_text("#pjbar .pj-save"), "read-only state in the header")
        check(steps(page) == 1, f"version 0 has one step, got {steps(page)}")
        page.wait_for_selector("#right .pj-probs li", timeout=HEALTH)
        check(page.locator('#right [data-act="pj-preview"]').count() == 0, "no fixes offered on an older version")
        page.screenshot(path="/tmp/ui-project-readonly-1280.png")

        # Continue from this version: a new version 2 with version 0's state
        page.click('#left [data-act="pj-restore"]')
        saved(page, 2)
        check(steps(page) == 1 and page.locator("#left .pj-ro").count() == 0, "restored as the newest version")

        # a save from an older base (another tab saved first): the change is made again on top of the newest version,
        # once, with no "Changed elsewhere" toast
        page.evaluate("""async () => { const id = localStorage.getItem('gridform.project');
          const doc = await (await fetch('/api/grid-projects/' + id)).json();
          await fetch('/api/grid-projects/' + id + '/versions', { method: 'POST', headers: { 'content-type': 'application/json' },
            body: JSON.stringify({ base: doc.project.version, note: 'Saved in another tab', state: doc.state }) }); }""")
        page.wait_for_selector('#right [data-act="pj-preview"][data-v="tap_step:-1"]', timeout=HEALTH)
        page.click('#right [data-act="pj-preview"][data-v="tap_step:-1"]')
        page.click('#right [data-act="pj-use"]')
        saved(page, 4)
        notes = [v["note"] for v in page.evaluate("async () => (await (await fetch('/api/grid-projects/' + localStorage.getItem('gridform.project'))).json()).versions")]
        check(server_version(page) == 4 and steps(page) == 2 and notes[-2] == "Saved in another tab"
              and notes[-1].startswith("Grid repair: "), f"the fix is saved on top of the other tab's version: {notes}")
        check(page.locator('.toast:has-text("Changed elsewhere")').count() == 0, "no 'Changed elsewhere' toast")

        # the project list shows it
        page.click("#pjbar .pj-back")
        page.wait_for_selector("#right .pj-card")
        card = page.inner_text("#right .pj-card")
        check("Village test" in card and "Version 4" in card and "Stress test" in card, f"project card: {card!r}")
        no_overflow(page, 390, "projects")
        no_overflow(page, 1280, "projects")
        header_rows(page)
        check(errors == [], f"page errors: {errors}")


if __name__ == "__main__":
    run()
    print("ok")
