"""Browser check for finishing a grid project (0.6 phase C): open a copy of a demo project (finalized, read only),
Reopen, Finalize, the summary panel, download the report, the results and the project file, rename and delete a
project, and import the downloaded project file. Exits non-zero on the first failure and prints "ok".

    PYTHONPATH=src python scripts/check_ui_project_finish.py
Screenshots: /tmp/ui-project-finish-*.png
"""
import json
from pathlib import Path
import secrets
import sys

from browser import workspace

PASSWORD = "correct-horse-battery"
LONG = 300000   # the summary recomputes every step of the demo on a fresh server
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def check(cond, msg):
    if not cond:
        print("FAIL:", msg)
        sys.exit(1)


def idle(page):
    page.wait_for_function("!document.body.classList.contains('busy')", timeout=LONG)


def steps(page):
    return page.locator('#left .pj-steps [data-act="pj-step"]').count()


def server(page, path=""):
    return page.evaluate(f"async () => (await (await fetch('/api/grid-projects' + {json.dumps(path)})).json())")


def current(page):
    return server(page, "/" + page.evaluate("localStorage.getItem('gridform.project')"))


def no_overflow(page, width, label):
    page.set_viewport_size({"width": width, "height": 844 if width < 600 else 900})
    page.wait_for_timeout(300)
    sw = page.evaluate("document.documentElement.scrollWidth")
    page.screenshot(path=f"/tmp/ui-project-finish-{label}-{width}.png")
    # On failure: the deepest elements whose removal ends the overflow.
    wide = [] if sw <= width else page.evaluate("""(w) => {
      const out = [], root = document.documentElement;
      const walk = (el, depth) => { for (const c of [...el.children]) { const d = c.style.display; c.style.display = 'none';
        const fixes = root.scrollWidth <= w; c.style.display = d; if (fixes) { out.push(`${c.tagName}.${c.className}#${c.id} ${Math.round(c.getBoundingClientRect().width)}`); if (depth < 12) walk(c, depth + 1); } } };
      walk(document.body, 0); const wr = document.querySelector(".pj-sum-wrap"); if (wr) out.push("wrap overflowX=" + getComputedStyle(wr).overflowX + " sw=" + wr.scrollWidth + " cw=" + wr.clientWidth + " right overflow=" + getComputedStyle(document.getElementById("right")).overflowX); return out.slice(-7); }""", width)
    check(sw <= width, f"{label}: no horizontal overflow at {width} px (scrollWidth {sw}) {wide}")
    page.set_viewport_size({"width": 1440, "height": 900})


def summary(page, total):
    page.wait_for_selector(f'#right .pj-summary ~ * [data-pj-total]:has-text("{total}")', timeout=LONG)
    idle(page)


def fetched(page, selector, part, menu=False):
    """Click a download button; the response of the file and the download."""
    with page.expect_response(lambda r: part in r.url and r.request.method == "GET", timeout=LONG) as res, \
            page.expect_download(timeout=LONG) as down:
        if menu:
            page.click('#pjbar [data-act="pj-dl-menu"]')
            page.wait_for_selector("#pj-dl-menu:not([hidden])")
        page.click(selector)
    idle(page)
    return res.value, down.value


def run():
    with workspace(port=8173) as (page, errors):
        idle(page)
        user = "pfin_" + secrets.token_hex(4)
        page.click('[data-act="acct-signin"]')
        page.click('[data-act="acct-mode"][data-v="new"]')
        page.fill("#a-user", user)
        page.fill("#a-pass", PASSWORD)
        page.click('dialog#dlg button[type="submit"]')
        page.wait_for_selector(".acct-user")
        page.click("#pj-nav")

        # the Projects page lists the demo projects
        page.wait_for_selector('#right [data-act="pj-demo"][data-v="village-today-stress-test"]')
        demos = len(list((Path(__file__).resolve().parents[1] / "src/gridform/data/demo_projects").glob("*.gridform.json")))
        check(page.locator('#right [data-act="pj-demo"]').count() == demos, f"all {demos} demo projects are listed")
        check("Finalized" in page.text_content("#right .pj-demos"), "the finalized demo is marked")
        no_overflow(page, 390, "projects")

        # Open a copy: the user's own project, finalized and read only
        page.click('#right [data-act="pj-demo"][data-v="village-today-stress-test"]')
        page.wait_for_selector('#pjbar .pj-finalized:has-text("Finalized · version 7")', timeout=LONG)
        check(steps(page) == 8, f"the copy has the demo's 8 steps: {steps(page)}")
        check(page.locator('#left .pj-fin-ro [data-act="pj-reopen"]').count() == 1, "a finalized project offers Reopen")
        check(page.locator('#left [data-act="pj-requests"]').is_disabled(), "Add requests is off while finalized")
        check(page.locator('#pjbar [data-act="pj-finalize"]').count() == 0, "no Finalize on a finalized project")
        summary(page, "18,300 €")
        check(page.locator("#right .pj-sum tbody tr").count() == 8, "the summary has a row per step")
        check(page.locator("#right [data-pj-verdict].ok").count() == 1, "the final check holds")
        check(page.locator("#right [data-act='pj-use'], #right [data-act='pj-rm']").count() == 0, "nothing to change while finalized")
        no_overflow(page, 390, "summary")
        no_overflow(page, 1280, "summary")

        # Reopen: a new version without the Finalized step
        page.click('#left [data-act="pj-reopen"]')
        page.wait_for_selector('#pjbar .pj-save.ok:has-text("Saved · version 8")', timeout=LONG)
        doc = current(page)
        check(doc["state"]["finalized"] is False and len(doc["state"]["steps"]) == 7, "Reopen saves version 8, not finalized, 7 steps")
        check(not page.locator('#left [data-act="pj-requests"]').is_disabled(), "Add requests is on again")
        idle(page)

        # Finalize: a new finalized version and the summary panel
        page.click('#pjbar [data-act="pj-finalize"]')
        page.wait_for_selector('#pjbar .pj-finalized:has-text("Finalized · version 9")', timeout=LONG)
        doc = current(page)
        check(doc["state"]["finalized"] is True and doc["state"]["steps"][-1]["kind"] == "final", "Finalize saves a final step")
        check(steps(page) == 8, "the plan ends with the Finalized step")
        summary(page, "18,300 €")

        # the files: report in English, results, project file from the header's Download menu
        res, down = fetched(page, '#right [data-act="pj-dl"][data-v="pdf-en"]', "report.pdf")
        check(res.status == 200 and res.headers["content-type"] == "application/pdf", f"report: {res.status} {res.headers.get('content-type')}")
        check("lang=en" in res.url and down.suggested_filename.endswith("-report-en.pdf"), f"English report: {down.suggested_filename}")
        res, down = fetched(page, '#right [data-act="pj-dl"][data-v="xlsx"]', "results.xlsx")
        check(res.status == 200 and res.headers["content-type"] == XLSX and down.suggested_filename.endswith(".xlsx"), "results workbook")
        res, down = fetched(page, '#pj-dl-menu [data-act="pj-dl"][data-v="file"]', "/export", menu=True)
        check(res.status == 200 and down.suggested_filename.endswith(".gridform.json"), f"project file: {down.suggested_filename}")
        path = "/tmp/ui-project-finish.gridform.json"
        down.save_as(path)
        with open(path, encoding="utf-8") as f:
            file = json.load(f)
        check(len(file["versions"]) == 10 and len(file["versions"][-1]["state"]["steps"]) == 8, "the file has every version")
        check(page.locator("#pj-dl-menu:not([hidden])").count() == 0, "the menu closes after a choice")

        # Projects page: rename, then delete with a confirmation
        page.click('#pjbar [data-act="mode"][data-v="projects"]')
        page.wait_for_selector('#right [data-act="pj-rename"]')
        page.click('#right [data-act="pj-rename"]')
        page.fill("#pj-rename-name", "Village study, finished")
        page.click('#right form[data-form="pj-rename"] button[type="submit"]')
        page.wait_for_selector('#right .pj-card h3:has-text("Village study, finished")')
        check(server(page)["projects"][0]["name"] == "Village study, finished", "renamed on the server")
        page.click('#right [data-act="pj-del"]')
        page.wait_for_selector('#right .pj-del [data-act="pj-del-yes"]')
        no_overflow(page, 390, "delete")
        check(len(server(page)["projects"]) == 1, "nothing is deleted before the confirmation")
        page.click('#right [data-act="pj-del-yes"]')
        page.wait_for_selector('#right:has-text("No projects yet.")')
        check(server(page)["projects"] == [], "deleted on the server")

        # Open project file: the downloaded file is a new project with the same steps
        page.set_input_files("#left [data-pj-import]", path)
        page.wait_for_selector('#pjbar .pj-finalized:has-text("Finalized · version 9")', timeout=LONG)
        doc = current(page)
        check(len(doc["state"]["steps"]) == len(file["versions"][-1]["state"]["steps"]) == steps(page), "the import has the same steps")
        check(doc["project"]["name"] == file["project"]["name"], "the import keeps the name")
        summary(page, "18,300 €")
        no_overflow(page, 1280, "imported")
        idle(page)
        check(errors == [], f"page errors: {errors}")


if __name__ == "__main__":
    run()
    print("ok")
