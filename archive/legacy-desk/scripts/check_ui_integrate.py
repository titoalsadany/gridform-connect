"""Browser check for the PDF report button, the battery sizing in the Day tab, the Evidence text and the header File menu.

    python3 scripts/check_ui_integrate.py [port]     # prints "ok", exits non-zero on any failure

Uses the village network and its sample list (NA-2611: 22 kW charger at the far home). Screenshots go to /tmp/ui-integrate-*.png.
"""
import secrets
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from browser import workspace  # noqa: E402

EV = "NA-2611"
LONG = 240_000
PROJECT = "Grid study for the north feeder"[:30]          # 30 characters
APPLICANT = "Wohnungsbaugenossenschaft Essen-Rüttenscheid eG, Hausverwaltung Nord"


def need(cond, msg):
    if not cond:
        raise SystemExit(f"FAIL: {msg}")


def idle(page):
    page.wait_for_function("!document.body.classList.contains('busy')", timeout=LONG)


def shot(page, name, tall=False):
    size = page.viewport_size
    if tall:
        page.set_viewport_size({"width": size["width"], "height": 2600})
        page.wait_for_timeout(200)
    page.screenshot(path=f"/tmp/ui-integrate-{name}.png")
    if tall:
        page.set_viewport_size(size)


def select(page, rid):
    page.click(f'[data-act="select"][data-v="{rid}"]')
    page.wait_for_selector(f'.head .eyebrow:has-text("{rid}")')


def tab(page, name):
    page.click(f'[data-act="tab"][data-v="{name}"]')
    page.wait_for_selector(f'[data-act="tab"][data-v="{name}"][aria-selected="true"]')


def top_height(page):
    return page.evaluate("document.querySelector('.top').getBoundingClientRect().height")


def battery(page, scale):
    page.click(f'[data-act="dayopt"][data-v="scale:{scale}"]')
    page.wait_for_selector(f'[data-act="dayopt"][data-v="scale:{scale}"][aria-pressed="true"]')
    page.click('[data-act="ck-batt"]')
    need("15 to 20 seconds" in page.inner_text(".ck-batt"), "battery loading text must say it takes 15 to 20 seconds")
    page.wait_for_selector('.ck-batt .ck-st, .ck-batt [data-act="ck-retry"]', timeout=90_000)
    need(page.query_selector('.ck-batt [data-act="ck-retry"]') is None, f"battery sizing failed: {page.inner_text('.ck-batt')!r}")
    return page.inner_text(".ck-batt")


def main(port):
    with workspace(port=port) as (page, errors):
        page.wait_for_selector(f'[data-act="select"][data-v="{EV}"]', timeout=LONG)
        idle(page)
        page.wait_for_selector('#account [data-act="acct-signin"]')
        h_out = top_height(page)
        select(page, EV)

        # PDF report in German: a real PDF with the -de filename
        with page.expect_download(timeout=LONG) as dl:
            page.click('.pdf-ctl [data-act="pdf"][data-v="de"]')
            page.wait_for_selector(".pdf-ctl .spin")
            need(page.is_disabled('.pdf-ctl [data-act="pdf"][data-v="en"]'), "PDF buttons disabled while the report is written")
        d = dl.value
        need(d.suggested_filename.endswith("-de.pdf"), f"PDF filename should end with -de.pdf, got {d.suggested_filename!r}")
        need(Path(d.path()).read_bytes()[:4] == b"%PDF", "download is not a PDF")
        page.wait_for_selector('.pdf-ctl [data-act="pdf"][data-v="de"]:not([disabled])')

        # Day tab: smallest battery at demand x 2, then no battery needed as today
        tab(page, "day")
        if page.query_selector('[data-act="ck-view"][data-v="day"]'):
            page.click('[data-act="ck-view"][data-v="day"]')
        text = battery(page, 2)
        head = page.inner_text(".ck-batt [data-ck-batt]") if page.query_selector(".ck-batt [data-ck-batt]") else ""
        need("kWh" in head and "kW" in head.replace("kWh", ""), f"battery headline needs kWh and kW: {text!r}")
        need(page.query_selector(".ck-batt svg.chart.batt") is not None, "battery chart <svg> missing")
        need(len(page.query_selector_all(".ck-batt svg.batt polyline")) == 4, "battery chart needs four lines")
        need(len(page.query_selector_all(".ck-btbl tbody tr")) == 2, "two-row comparison with the fixed rule missing")
        need("Checked again with the power flow:" in text, "verification line missing")
        need(page.query_selector(".ck-batt details:not([open]) summary") is not None, "closed assumptions <details> missing")
        shot(page, "battery-1440", tall=True)
        text = battery(page, 1)
        need("No battery is needed on this day: the request stays inside every limit." in text, f"no-battery sentence missing: {text!r}")

        # Evidence tab tells the truth about what is covered
        tab(page, "evidence")
        ev = page.inner_text(".tabbody")
        need("Phase imbalance, protection, short-circuit" not in ev, "Evidence still says phase imbalance etc. are not covered")
        need("Harmonics and flicker" in ev and "educational model" in ev, "Evidence 'Not covered' list incomplete")

        # File menu: keyboard open, Escape closes and returns focus; Export Excel downloads an .xlsx
        page.focus("#file-btn")
        page.keyboard.press("Enter")
        page.wait_for_selector("#file-menu:not([hidden])")
        need(page.evaluate("document.activeElement.getAttribute('role')") == "menuitem", "keyboard open focuses the first item")
        need(page.evaluate("document.activeElement.dataset.act") == "upload", "the first item is Upload requests")
        page.keyboard.press("ArrowDown")
        page.keyboard.press("ArrowDown")
        need(page.evaluate("document.activeElement.dataset.act") == "export", "ArrowDown moves past the sample file to Export Excel")
        page.keyboard.press("Escape")
        need(page.is_hidden("#file-menu"), "Escape closes the File menu")
        need(page.evaluate("document.activeElement.id") == "file-btn", "focus returns to the File button")
        page.click("#file-btn")
        page.wait_for_selector("#file-menu:not([hidden])")
        page.mouse.click(700, 500)
        need(page.is_hidden("#file-menu"), "outside click closes the File menu")
        page.click("#file-btn")
        with page.expect_file_chooser(timeout=10000) as fc:
            page.click('#file-menu [data-act="upload"]')
        need(fc.value.element.get_attribute("id") == "file", "Upload requests under File opens the request file picker")
        need(page.is_hidden("#file-menu"), "Upload requests closes the File menu")
        page.click("#file-btn")
        with page.expect_download(timeout=LONG) as dl:
            page.click('#file-menu [data-act="export"]')
        need(dl.value.suggested_filename.endswith(".xlsx"), f"Export Excel should download .xlsx, got {dl.value.suggested_filename!r}")
        idle(page)

        # a request with a long applicant name, for the right panel at 1440 and 390 px
        page.click('#left [data-act="form-new"]')
        page.wait_for_selector("dialog#dlg[open] #f-p")
        page.fill("#f-p", "11")
        page.fill("#f-applicant", APPLICANT)
        page.click('dialog#dlg button[type="submit"]')
        page.wait_for_selector('.toast:has-text("added and checked")', timeout=LONG)
        idle(page)
        tab(page, "why")
        shot(page, "right-long-applicant-1440", tall=True)

        # header: signed in with a long username and an open 30-character project keeps one row
        base = page.url.split("/", 3)
        origin = base[0] + "//" + base[2]
        user = "integration_check_" + secrets.token_hex(5)
        r = page.request.post(origin + "/api/auth/register", data={"username": user, "password": "correct-horse-battery"})
        need(r.status in (200, 201), f"register answered {r.status}")
        page.reload()
        page.wait_for_selector(".acct-user", timeout=60000)
        idle(page)
        page.click('[data-act="acct-menu"]')
        page.click('#acct-menu [data-act="acct-saveas"]')
        page.wait_for_selector("dialog#dlg[open] #p-name")
        page.fill("#p-name", PROJECT)
        page.click('dialog#dlg button[type="submit"]')
        page.wait_for_selector(".acct-pname")
        need(len(PROJECT) == 30 and page.inner_text(".acct-pname") == PROJECT, "30-character project open in the header")
        page.wait_for_timeout(300)
        shot(page, "header-1440")
        need(abs(top_height(page) - h_out) < 1, f"header wraps at 1440 px signed in: {top_height(page)} vs {h_out} signed out")
        for w in (1280, 1024):
            page.set_viewport_size({"width": w, "height": 900})
            page.wait_for_timeout(300)
            shot(page, f"header-{w}")
            if w == 1280:
                need(abs(top_height(page) - h_out) < 1, f"header wraps at 1280 px signed in: {top_height(page)} vs {h_out}")
            need(page.evaluate("document.documentElement.scrollWidth") <= w, f"horizontal overflow at {w} px")

        # 390 px: no horizontal overflow, menu inside the viewport
        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(300)
        shot(page, "390")
        need(page.evaluate("document.documentElement.scrollWidth") <= 390, "horizontal overflow at 390 px")
        page.click("#file-btn")
        page.wait_for_selector("#file-menu:not([hidden])")
        box = page.eval_on_selector("#file-menu", "e => { const r = e.getBoundingClientRect(); return [r.left, r.right] }")
        need(box[0] >= 0 and box[1] <= 390, f"File menu outside the viewport at 390 px: {box}")
        shot(page, "390-filemenu")
        page.keyboard.press("Escape")
        page.evaluate("document.getElementById('right').scrollIntoView()")
        page.wait_for_timeout(200)
        shot(page, "390-right")
        need(page.evaluate("document.documentElement.scrollWidth") <= 390, "horizontal overflow at 390 px in the right panel")
        need(errors == [], f"page errors: {errors}")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 8183)
    print("ok")
