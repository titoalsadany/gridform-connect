"""Browser check for the devices on the 3D view, the layers panel, the house inspector and the plan on the grid.

    python scripts/check_ui_devices.py [port]     # prints "ok", exits non-zero on any failure

On the village with its sample list (3 solar and 11 charger requests): the scene reports what it draws through data
attributes on #scene (panels, chargers, markers, labels); switching Solar off in the layers panel removes every
panel and the choice survives a reload; House names adds a name label to every home; a click on a home opens the
inspector with its name and its request; the Plan step shows a decision marker above each request and the plan
layer hides them. No horizontal overflow at 390 px and 1280 px. Screenshots go to /tmp/ui-devices-*.png.

Clean view: with Home 24 selected and the inspector open at most one label is visible for it, no two visible scene
labels overlap, the inspector does not cover the home, the hover card is hidden for it and stays inside the scene
elsewhere; the 2034 village shows its heat pumps and batteries and the picker note counts them. Screenshots go to
/tmp/ui-clean-*.png (1280 and 390).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from browser import workspace  # noqa: E402

LONG = 240_000
EV = "NA-2611"            # 22 kW charger at home 24, which also has a 25 kW solar request (NA-2613)
PV_REQUESTS, EV_REQUESTS, REQUESTS = 3, 11, 14


def need(cond, msg):
    if not cond:
        raise SystemExit(f"FAIL: {msg}")


def idle(page):
    page.wait_for_function("!document.body.classList.contains('busy')", timeout=LONG)


def scene(page, key):
    return int(page.eval_on_selector("#scene", f"e => e.dataset.{key} ?? '-1'"))


def mode(page, v):
    if v == "grid":
        page.click("#more-btn")
    page.click(f'[data-act="mode"][data-v="{v}"]')
    page.wait_for_selector(f'[data-act="mode"][data-v="{v}"][aria-current="page"]', state="attached")


def layer(page, key, on):
    if not page.eval_on_selector("#layers", "e => e.open"):
        page.click("#layers summary")
    box = f'#layers input[data-layer="{key}"]'
    if page.is_checked(box) != on:
        page.click(box)
    need(page.is_checked(box) == on, f"layer {key} should be {'on' if on else 'off'}")


def shots(page, step):
    for w in (1280, 390):
        page.set_viewport_size({"width": w, "height": 900 if w > 400 else 844})
        page.wait_for_timeout(400)
        need(page.evaluate("document.documentElement.scrollWidth") <= w, f"horizontal overflow at {w} px in the {step} step")
        page.screenshot(path=f"/tmp/ui-devices-{step}-{w}.png")
    page.set_viewport_size({"width": 1440, "height": 900})
    page.wait_for_timeout(200)


LABELS = """() => [...document.querySelectorAll('#scene .lb')].map((e) => {
  const r = e.getBoundingClientRect(), cs = getComputedStyle(e);
  return { bus: e.dataset.bus || '', text: e.textContent, l: r.left, t: r.top, r: r.right, b: r.bottom, vis: cs.visibility !== 'hidden' && r.width > 0 };
}).filter((o) => o.vis)"""
RECT = "s => { const r = document.querySelector(s).getBoundingClientRect(); return { l: r.left, t: r.top, r: r.right, b: r.bottom }; }"


def hit(a, b, pad=0):
    return a["l"] < b["r"] + pad and a["r"] > b["l"] - pad and a["t"] < b["b"] + pad and a["b"] > b["t"] - pad


def clean(page, bus, step):
    """One label for the selected home, no overlapping labels, the inspector clear of the home."""
    page.wait_for_timeout(900)   # camera tween and the inspector docking settle
    vis = page.evaluate(LABELS)
    mine = [o for o in vis if o["bus"] == bus]
    need(len(mine) == 1, f"{step}: {len(mine)} visible labels for the selected home: {[o['text'] for o in mine]}")
    for i, a in enumerate(vis):
        for b in vis[i + 1:]:
            need(not hit(a, b), f"{step}: labels overlap: {a['text']!r} and {b['text']!r}")
    insp = page.evaluate(RECT, "#inspector")
    need(not hit(mine[0], insp), f"{step}: the inspector covers the home's label {mine[0]['text']!r}: label {mine[0]} inspector {insp}")
    return mine[0]


def request_homes(page):
    """Homes that have at least one request, from the request list."""
    return page.eval_on_selector_all('[data-act="select"]', "xs => new Set(xs.map((x) => x.textContent.match(/(Home|House) \\d+/)?.[0])).size")


def hover_cards(page):
    """Hover over the scene and return the card rectangles seen, with the scene box."""
    box = page.evaluate(RECT, "#scene")
    seen = []
    for x in range(int(box["r"]) - 8, int(box["l"]) + 40, -22):
        for y in range(int(box["t"]) + 60, int(box["b"]) - 40, 26):
            page.mouse.move(x, y)
            page.wait_for_timeout(35)
            if not page.eval_on_selector("#tip", "e => e.hidden"):
                seen.append((x, y, page.evaluate(RECT, "#tip")))
        if len(seen) >= 12:
            break
    return box, seen


def main(port):
    with workspace(port=port) as (page, errors):
        page.wait_for_selector(f'[data-act="select"][data-v="{EV}"]', timeout=LONG)
        idle(page)
        page.wait_for_function("+document.getElementById('scene').dataset.pv > 0", timeout=10_000)
        req_homes = request_homes(page)

        # devices: existing solar on the roofs plus the requested systems with a status frame, one charger per EV request
        pv, pv_req = scene(page, "pv"), scene(page, "pvRequested")
        need(pv >= 17 and pv_req == PV_REQUESTS, f"panels on the roofs: {pv} drawn, {pv_req} requested")
        need(scene(page, "chargersRequested") == EV_REQUESTS and scene(page, "chargers") >= EV_REQUESTS,
             f"chargers: {scene(page, 'chargers')} drawn, {scene(page, 'chargersRequested')} requested")
        need(scene(page, "labels") >= 2, "the selected home has its label")
        ident = page.inner_text('#scene .lb[data-bus="' + page.eval_on_selector("#scene .lb.bind", "e => e.dataset.bus") + '"]')
        need("Home 24" in ident and " / " in ident and "EV request" not in ident, f"limit label of the selected home: {ident!r}")

        # layers panel: it is the device legend too (shape and words), Solar off removes every panel
        page.click("#layers summary")
        legend = page.inner_text("#layers")
        for word in ("Solar", "Chargers", "Heat pumps", "Batteries", "Plan measures", "House names", "frame", "light"):
            need(word in legend, f"layers panel explains {word!r}: {legend!r}")
        need(page.eval_on_selector_all("#layers label .ic", "xs => xs.length") >= 6, "every layer has its symbol")
        shots(page, "layers")
        layer(page, "pv", False)
        need(scene(page, "pv") == 0 and scene(page, "pvRequested") == 0, f"Solar off leaves {scene(page, 'pv')} panels")
        need(scene(page, "chargersRequested") == EV_REQUESTS, "Solar off keeps the chargers")
        layer(page, "ev", False)
        need(scene(page, "chargers") == 0, "Chargers off removes the chargers")
        layer(page, "ev", True)

        # the choice is remembered
        page.reload()
        page.wait_for_selector(f'[data-act="select"][data-v="{EV}"]', timeout=LONG)
        idle(page)
        page.wait_for_function("+document.getElementById('scene').dataset.chargers > 0", timeout=10_000)
        need(scene(page, "pv") == 0, "Solar stays off after a reload")
        layer(page, "pv", True)
        need(scene(page, "pv") == pv, f"Solar on again draws {scene(page, 'pv')} panels, expected {pv}")

        # house names
        layer(page, "names", True)
        need(scene(page, "names") >= 100, f"House names labels every home: {scene(page, 'names')}")
        layer(page, "names", False)
        need(scene(page, "names") == 0, "House names off")
        page.click("#layers summary")

        # click a home: select NA-2611 (the camera centres on home 24), then click the centre of the 3D view
        page.click(f'[data-act="select"][data-v="{EV}"]')
        page.wait_for_timeout(1200)
        box = page.eval_on_selector("#scene canvas", "c => { const r = c.getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; }")
        page.mouse.click(box[0], box[1])
        page.wait_for_selector("#inspector:not([hidden])", timeout=10_000)
        need(page.inner_text("#inspector [data-insp-name]") == "Home 24", f"inspector name: {page.inner_text('#inspector [data-insp-name]')!r}")
        insp = page.inner_text("#inspector")
        need("Feeder" in insp and "22 kW EV request" in insp and EV in insp and "25 kW solar request" in insp, f"inspector content: {insp!r}")
        need("Voltage in the shown case" in insp, "inspector shows the voltage at the home against its limits")
        need(page.get_attribute(f'[data-act="select"][data-v="{EV}"]', "aria-selected") == "true", "the click keeps the request selected")
        shots(page, "inspector")

        # clean view: one label for Home 24, none overlapping, the inspector clear of the home, no hover card on it
        bus = page.get_attribute("#inspector", "data-bus")
        page.set_viewport_size({"width": 1280, "height": 900})
        clean(page, bus, "1280 px")
        page.mouse.move(box[0], box[1]); page.wait_for_timeout(120)
        need(page.eval_on_selector("#tip", "e => e.hidden"), "no hover card while the inspector is open")
        page.screenshot(path="/tmp/ui-clean-inspector-1280.png")
        page.set_viewport_size({"width": 390, "height": 844})
        clean(page, bus, "390 px")
        page.screenshot(path="/tmp/ui-clean-inspector-390.png")
        page.set_viewport_size({"width": 1440, "height": 900})
        page.wait_for_timeout(300)

        # Plan: a decision marker above each request, the plan layer hides them
        mode(page, "plan")
        idle(page)
        page.wait_for_timeout(300)
        need(scene(page, "markers") == req_homes < REQUESTS, f"plan markers: {scene(page, 'markers')}, one per home with requests: {req_homes}")
        need(scene(page, "chargersRequested") == EV_REQUESTS and scene(page, "pvRequested") == PV_REQUESTS, "Plan shows the requested devices")
        leg = page.inner_text("#legend")
        need("still open" in leg and "rejected" in leg and "new cable" in leg, f"plan legend names each marker: {leg!r}")
        need(page.inner_text("#inspector [data-insp-name]") == "Home 24", "the inspector stays open in Plan")
        shots(page, "plan")
        layer(page, "plan", False)
        need(scene(page, "markers") == 0, "Plan measures off hides the markers")
        layer(page, "plan", True)
        page.click("#layers summary")
        page.click('#inspector [data-act="insp-close"]')
        need(page.is_hidden("#inspector"), "the inspector closes")

        # repainting does not leak geometry
        page.wait_for_timeout(1200)
        geo = scene(page, "geometries")
        for _ in range(3):
            mode(page, "report")
            mode(page, "plan")
        page.wait_for_timeout(1200)
        need(scene(page, "geometries") == geo, f"geometries grow on repaint: {geo} -> {scene(page, 'geometries')}")

        mode(page, "grid")
        page.wait_for_timeout(300)
        need(scene(page, "pv") == pv and scene(page, "chargersRequested") == EV_REQUESTS, "Grid data shows the devices too")
        shots(page, "grid")

        # hover card: never clipped. Back to Requests, inspector closed, scan the scene (near the right and bottom edges too)
        mode(page, "requests")
        page.set_viewport_size({"width": 1280, "height": 900})
        page.click('[data-act="cam"][data-v="fit"]')
        page.wait_for_timeout(900)
        if not page.is_hidden("#inspector"):
            page.click('#inspector [data-act="insp-close"]')
        c = page.evaluate(RECT, "#scene canvas")   # drag the village against the right edge, so the card has to flip
        page.mouse.move(c["l"] + 150, c["t"] + 300); page.mouse.down(); page.mouse.move(c["l"] + 360, c["t"] + 300, steps=6); page.mouse.up()
        page.wait_for_timeout(300)
        sbox, cards = hover_cards(page)
        need(cards, "hovering over homes shows a card")
        for x, y, c in cards:
            need(c["l"] >= sbox["l"] and c["t"] >= sbox["t"] and c["r"] <= sbox["r"] and c["b"] <= sbox["b"],
                 f"hover card {c} sticks out of the scene {sbox} (pointer {x},{y})")
        need(any(x > sbox["r"] - 140 or y > sbox["b"] - 120 for x, y, _ in cards), f"no card was seen near an edge: {[(x, y) for x, y, _ in cards]}")
        page.screenshot(path="/tmp/ui-clean-hover-1280.png")

        # training street, every request decided (rejected): one marker per home with requests, all drawn
        page.select_option("#net", "five_house_v1")
        page.wait_for_selector('[data-act="select"]', timeout=LONG)
        idle(page)
        ids = page.eval_on_selector_all('#left [data-act="select"]', "xs => xs.map((x) => x.dataset.v)")
        for rid in ids:
            page.click(f'[data-act="select"][data-v="{rid}"]')
            page.click(f'[data-act="dc-open"][data-v="{rid}"]')
            page.check('.dc-form input[name="dc-pick"][value="reject"]')
            page.click('.dc-form button[type="submit"]')
            page.wait_for_selector(".dc-form", state="detached")
        buses = request_homes(page)
        idle(page)
        page.wait_for_timeout(400)
        need(len(ids) == 8, f"training street sample has {len(ids)} requests")
        need(scene(page, "markers") == buses and buses < len(ids), f"five houses, {len(ids)} requests all decided: {scene(page, 'markers')} markers for {buses} homes")
        page.screenshot(path="/tmp/ui-clean-markers-1280.png")

        # the 2034 village: its heat pumps, batteries and chargers are drawn and the picker says how many
        page.select_option("#net", "simbench_rural3_2034_v1")
        page.wait_for_function("document.getElementById('scene').dataset.heatPumps !== undefined && +document.getElementById('scene').dataset.heatPumps > 0", timeout=LONG)
        idle(page)
        need(scene(page, "heatPumps") >= 1 and scene(page, "batteries") >= 1, f"2034 village: {scene(page, 'heatPumps')} heat pumps, {scene(page, 'batteries')} batteries drawn")
        need(scene(page, "chargers") >= 1, "2034 village: chargers drawn")
        need(page.is_visible("#net-note"), "the scenario note is visible")
        note = page.inner_text("#net-note")
        need(note.startswith("SimBench 2034 scenario: ") and "EV chargers" in note and "heat pumps" in note and "batteries" in note, f"scenario note: {note!r}")
        groups = page.eval_on_selector_all("#net optgroup", "g => g.map((x) => [x.label, x.querySelectorAll('option').length])")
        need(groups[:2] == [["Village", 3], ["City", 3]], f"picker groups: {groups}")
        page.wait_for_timeout(600)
        for w, h in ((1280, 900), (390, 844)):
            page.set_viewport_size({"width": w, "height": h})
            page.wait_for_timeout(500)
            need(page.evaluate("document.documentElement.scrollWidth") <= w, f"horizontal overflow at {w} px on the 2034 village")
            vis = page.evaluate(LABELS)
            for i, a in enumerate(vis):
                for b in vis[i + 1:]:
                    need(not hit(a, b), f"2034 village at {w} px: labels overlap: {a['text']!r} and {b['text']!r}")
            page.screenshot(path=f"/tmp/ui-clean-2034-{w}.png")
        need(errors == [], f"page errors: {errors}")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 8211)
    print("ok")
