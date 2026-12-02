"""Browser check for deciding requests one by one on the Requests step, and the plan on the 3D view.

    python3 scripts/check_ui_decide.py [port]     # prints "ok", exits non-zero on any failure

First, on the village sample: 4 decimals for a voltage within 0.01 p.u. of a limit in the tile and the inspector.
On the training street (five_house_v1) with two 11 kW chargers at house 4 and house 5: the verdict label at the
limiting element, decide request A4 from its calculated options (status in the panel and the list, the progress
line, the new grid measure in the 3D view), "Next open request" moves to A5, undo of the last decision, a reload
keeps the decision, and the Plan step shows it (before and after Solve) with the 3D view visible. No horizontal
overflow at 390 px and 1280 px. Screenshots go to /tmp/ui-decide-*.png.
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from browser import workspace  # noqa: E402
from check_ui_plan import LONG, PAIR, euros, idle, mode, need, open_list  # noqa: E402

PREFER = ("parallel_cable", "transformer_size")   # options the 3D view draws


def progress(page):
    return page.inner_text("[data-dc-progress]")


def row_status(page, rid):
    return page.inner_text(f'[data-act="select"][data-v="{rid}"] [data-dc-row]')


def scene(page, key):
    return page.eval_on_selector("#scene", f"e => e.dataset.{key}")


def shots(page, step):
    for w in (1280, 390):
        page.set_viewport_size({"width": w, "height": 900 if w > 400 else 844})
        page.wait_for_timeout(300)
        need(page.evaluate("document.documentElement.scrollWidth") <= w, f"horizontal overflow at {w} px in the {step} step")
        page.screenshot(path=f"/tmp/ui-decide-{step}-{w}.png", full_page=True)
    page.set_viewport_size({"width": 1440, "height": 900})
    page.wait_for_timeout(200)


def near_limit_decimals(page):
    """Village sample, NA-2612 (11 kW charger): its lowest voltage is within 0.01 p.u. of the 0.90 limit, so the tile
    and the "Limit at this home" inspector show 4 decimals there (3 decimals could round 0.8998 to 0.900)."""
    page.click('[data-act="select"][data-v="NA-2612"]')
    page.wait_for_selector('#right .tiles [data-k="v"]')
    page.wait_for_timeout(900)   # the count-up animation settles on the final text
    tile = page.eval_on_selector('#right .tiles [data-k="v"]', "e => [Number(e.dataset.v), e.textContent]")
    need(abs(tile[0] - 0.90) <= 0.01, f"NA-2612's lowest voltage is near the limit: {tile}")
    need(re.fullmatch(r"0\.\d{4}", tile[1]) and abs(float(tile[1]) - tile[0]) < 0.00006, f"4 decimals near the limit in the tile: {tile}")
    page.wait_for_timeout(600)   # the camera centres on the request's home
    box = page.eval_on_selector("#scene canvas", "c => { const r = c.getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; }")
    page.mouse.click(box[0], box[1])
    page.wait_for_selector("#inspector:not([hidden])", timeout=10_000)
    m = re.search(r"Voltage in the shown case: (\d\.\d+) p\.u\. \(limits 0\.90 to 1\.10\)", page.inner_text("#inspector"))
    need(m, f"inspector voltage line: {page.inner_text('#inspector')!r}")
    v = float(m.group(1)); places = len(m.group(1).split(".")[1])
    need(places == (4 if min(abs(v - 0.90), abs(v - 1.10)) <= 0.0105 else 3), f"inspector decimals: {m.group(1)} has {places}")
    page.screenshot(path="/tmp/ui-decide-near-limit.png")
    page.click('#inspector [data-act="insp-close"]')


def main(port):
    with workspace(port=port) as (page, errors):
        page.wait_for_selector('[data-act="select"]', timeout=LONG)
        idle(page)
        near_limit_decimals(page)
        open_list(page, PAIR, "R1")
        need(page.get_attribute('[data-act="select"][data-v="A4"]', "aria-selected") == "true", "A4 is selected first")

        # the verdict next to the problem: value / limit · margin at the limiting cable or bus
        page.wait_for_selector(".lb.bind", timeout=10_000)
        bind = page.inner_text(".lb.bind")
        need(re.search(r"\d / \d.*·\s*[−+]?\d", bind), f"label at the limiting element: {bind!r}")

        need(progress(page).startswith("0 of 2 decided"), f"progress before deciding: {progress(page)!r}")
        need("Still open" in row_status(page, "A4"), "A4 starts open in the list")

        # decide A4: one of its calculated options, with its cost
        page.click('[data-act="dc-open"][data-v="A4"]')
        page.wait_for_selector('.dc-form input[name="dc-pick"][data-holds]', timeout=LONG)
        idle(page)
        keys = page.eval_on_selector_all('.dc-form input[name="dc-pick"][data-holds="true"]', "xs => xs.map((x) => x.value)")
        need(keys, "A4 needs at least one option that fits")
        pick = next((k for k in PREFER if k in keys), keys[0])
        label = page.inner_text(f'.dc-form label:has(input[value="{pick}"])')
        cost = euros(label)[0]
        page.check(f'.dc-form input[name="dc-pick"][value="{pick}"]')
        page.click('.dc-form button[type="submit"]')
        page.wait_for_selector(".dc-form", state="detached")
        status = page.inner_text("[data-dc-status]")
        need(status.startswith("✓") and "Decided on Requests:" in status, f"panel status after deciding: {status!r}")
        need("Decided on Requests:" in row_status(page, "A4"), f"list status of A4: {row_status(page, 'A4')!r}")
        need(progress(page) == f"1 of 2 decided · {cost:,} € so far", f"progress after deciding: {progress(page)!r}")
        need(scene(page, "chargers") == "2", "one charger beside each EV home")
        if pick == "parallel_cable":
            need(int(scene(page, "newCables")) > 0, "the new cable is drawn in the 3D view")
        if pick == "transformer_size":
            need(int(scene(page, "stationKva")) > 250, "the larger transformer is drawn in the 3D view")

        # next open request, decide it, undo that last decision
        page.click('[data-act="dc-next"]')
        page.wait_for_selector('[data-act="select"][data-v="A5"][aria-selected="true"]')
        page.click('[data-act="dc-open"][data-v="A5"]')
        page.check('.dc-form input[name="dc-pick"][value="reject"]')
        page.click('.dc-form button[type="submit"]')
        need("Rejected" in row_status(page, "A5") and progress(page).startswith("2 of 2 decided"), "A5 rejected")
        page.click('[data-act="dc-undo"]')
        need("Still open" in row_status(page, "A5"), "undo puts A5 back to open")
        need(progress(page).startswith("1 of 2 decided") and "Decided on Requests:" in row_status(page, "A4"), "undo keeps A4 decided")
        idle(page)
        shots(page, "requests")

        # reload: the same network and list bring the decision back
        page.reload()
        page.wait_for_selector('[data-act="select"]', timeout=LONG)
        idle(page)
        open_list(page, PAIR, "R1")
        need("Decided on Requests:" in row_status(page, "A4"), "decision of A4 not restored after reload")
        need(progress(page) == f"1 of 2 decided · {cost:,} € so far", f"progress after reload: {progress(page)!r}")

        # Plan: the decision is shown, the 3D view stays visible
        mode(page, "plan")
        box = page.eval_on_selector("#scene canvas", "c => { const r = c.getBoundingClientRect(); return [r.width, r.height, getComputedStyle(document.getElementById('stage')).display]; }")
        need(box[0] > 200 and box[1] > 150 and box[2] != "none", f"3D view must be visible in Plan: {box}")
        mine = page.inner_text(".pl-mine")
        need("A4" in mine and "Decided on Requests:" in mine and "A5" not in mine, f"Plan lists the Requests-step decision: {mine!r}")
        page.click('[data-act="pl-solve"]')
        page.wait_for_selector("#left .pl-cmp", timeout=LONG)
        idle(page)
        tag = page.inner_text('.pl-row[data-id="A4"] .tag')
        need("decided on requests" in tag.lower(), f"A4 row must show the Requests-step decision: {tag!r}")
        need("Your choice:" in page.inner_text('.pl-row[data-id="A4"]'), "A4 row names the choice")
        need("open" in page.inner_text('.pl-row[data-id="A5"] .tag').lower(), "A5 stays open in the plan")
        need(page.get_attribute(".pl-joint", "data-after") == "requests", "the joint check ran with the Requests-step decisions")
        need(any("Took 1 decision from the Requests step" in li.inner_text() for li in page.query_selector_all(".pl-hist li")), "history entry for the taken decision")
        need(scene(page, "chargers") == "2", "chargers are drawn in the Plan step")

        # repainting releases the plan objects it replaces
        page.wait_for_timeout(1200)
        geo = scene(page, "geometries")
        for _ in range(3):
            mode(page, "report")
            mode(page, "plan")
        page.wait_for_timeout(1200)
        need(scene(page, "geometries") == geo, f"geometries grow on repaint: {geo} -> {scene(page, 'geometries')}")
        page.wait_for_function("!document.body.innerText.includes('Checking how price changes')", timeout=LONG)
        shots(page, "plan")
        need(errors == [], f"page errors: {errors}")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 8199)
    print("ok")
