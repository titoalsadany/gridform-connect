"""Browser check for the Planning Studio (studio.html).

    python3 scripts/check_ui_studio.py [port]     # prints "ok", exits non-zero on any failure

Runs the default case (five-house feeder, house 5): recommendation card and binding label per stage, the SVG diagram
with a charger, the highlighted binding element and the new cable for a cable option, the scenario grid cells,
a decision that persists after a reload, a second run with another label, two windows and a measured input,
the comparison of both runs (two columns), the PDF buttons, no page errors and no horizontal overflow at 390 px
and 1280 px. Screenshots go to /tmp/ui-studio-*.png.
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from browser import workspace  # noqa: E402

LONG = 240_000
BINDING = re.compile(r"(Voltage|Cable|Transformer) \S+.* · [\d.]+ (p\.u\.|%) / [\d.]+ (p\.u\.|%) · [−+][\d.]+ (p\.u\.|pp)")


def need(cond, msg):
    if not cond:
        raise SystemExit(f"FAIL: {msg}")


def run_case(page, label):
    page.fill("#label", label)
    page.click("#run")
    page.wait_for_function(f"document.querySelector('#results .meta')?.innerText.includes({label!r})", timeout=LONG)
    page.wait_for_selector("#result-diagram svg", timeout=10_000)


def run_id(page):
    return page.evaluate("location.hash").split("=", 1)[1]


def overflow(page, step):
    for w in (1280, 390):
        page.set_viewport_size({"width": w, "height": 900 if w > 400 else 844})
        page.wait_for_timeout(250)
        need(page.evaluate("document.documentElement.scrollWidth") <= w, f"horizontal overflow at {w} px ({step})")
        page.screenshot(path=f"/tmp/ui-studio-{step}-{w}.png", full_page=True)
    page.set_viewport_size({"width": 1440, "height": 900})


def main(port):
    with workspace(port=port) as (page, errors):
        need(page.query_selector('a.studio-link[href="/studio.html"]') is not None, "main app header needs the Planning Studio link")
        base = page.url.split("#")[0].rstrip("/")
        page.goto(base + "/studio.html")
        need(page.url.endswith("/studio.html"), f"did not open the Studio: {page.url}")
        page.wait_for_selector("#back-requests", timeout=LONG)
        page.wait_for_selector("#run:not([disabled])", timeout=LONG)
        need(page.get_attribute("#back-requests", "href") == "/", "Studio header needs the link back to Requests")
        need(page.query_selector("#map svg [data-charger]") is not None, "input diagram needs the charger at the connection point")

        # windows editor: add up to four, remove back to one
        for _ in range(3):
            page.click("#add-window")
        need(len(page.query_selector_all("#windows li")) == 4 and page.is_disabled("#add-window"), "at most four windows")
        for _ in range(3):
            page.click("#windows li:last-child .w-remove")
        need(len(page.query_selector_all("#windows li")) == 1 and page.is_disabled(".w-remove"), "at least one window")

        # 1. default case: verdict first
        run_case(page, "Base case")
        first = run_id(page)
        cards = page.query_selector_all(".verdict")
        need(len(cards) == 2, "one verdict card per stage")
        today = page.inner_text('.verdict[data-stage="today"]')
        future = page.inner_text('.verdict[data-stage="future"]')
        need("Parallel cable" in today and "Cable + managed charging" in future, f"recommendations: {today!r} / {future!r}")
        need(BINDING.search(page.inner_text('.verdict[data-stage="today"] .binding')), f"binding label: {today!r}")
        need(re.search(r"[✓✗] (Within limit|Limit exceeded)", today), "binding status needs an icon and text")
        first_child = page.evaluate("document.querySelector('#results').firstElementChild.className")
        need(first_child == "verdicts", "the verdict cards come first in the results")
        need(len(page.query_selector_all('section.stage[data-stage="today"] tbody tr[data-option]')) == 4, "four options per stage")

        # 2. diagram: charger, highlighted binding element with label, new cable for a cable option
        svg = "#result-diagram svg"
        need(page.query_selector(f"{svg} [data-charger]") is not None, "result diagram needs a charger")
        need(page.query_selector(f'{svg} [data-binding="house_5"]') is not None, "binding element must be highlighted")
        need(re.search(r"p\.u\. / [\d.]+ p\.u\. · [−+]", page.text_content(f"{svg} .bind-tag") or ""), "diagram binding label")
        need(page.query_selector(f"{svg} [data-new-cable]") is not None, "recommended cable option must draw the new cable")
        page.click('section.stage[data-stage="today"] [data-select="full_power"]')
        page.wait_for_selector(f"{svg} [data-new-cable]", state="detached")
        need("Full power" in page.inner_text("#diagram-caption"), "diagram caption follows the selected option")

        # 3. scenario grid: 3 demand samples x 1 window, icon + text, full power fails the grid everywhere
        cells = page.query_selector_all('.scen[data-stage="today"] td.cell')
        need(len(cells) == 3, f"scenario grid cells: {len(cells)}")
        need(all("✗ Grid" in c.inner_text() and "✓ Energy" in c.inner_text() for c in cells), "full power grid cells")
        page.click('section.stage[data-stage="today"] tr[data-option="cable"] td.n')
        page.wait_for_selector(f"{svg} [data-new-cable]")
        need(all("✓ Grid" in c.inner_text() for c in page.query_selector_all('.scen[data-stage="today"] td.cell')), "cable cells pass")

        # 4. decision persistence: choose with a note, reload, still chosen
        page.fill('.note[data-stage="today"]', "Cheapest passing option")
        page.click('section.stage[data-stage="today"] [data-choose="cable"]')
        try:
            page.wait_for_selector('section.stage[data-stage="today"] tr[data-option="cable"] .chosen', timeout=15_000)
        except Exception:
            raise SystemExit("FAIL: decision persistence: the chosen option is not marked after Choose")
        page.reload()
        page.wait_for_selector('.verdict[data-stage="today"]', timeout=LONG)
        need(page.query_selector('section.stage[data-stage="today"] tr[data-option="cable"] .chosen') is not None,
             "decision persistence: chosen option lost after reload")
        hist = page.inner_text('.hist[data-stage="today"]')
        need("Parallel cable" in hist and "Cheapest passing option" in hist, f"decision history: {hist!r}")
        need("Parallel cable" in page.inner_text('.verdict[data-stage="today"] .decision'), "verdict card shows the decision")
        page.wait_for_selector(".run.current .run-decision")
        need("Today: Parallel cable" in page.inner_text(".run.current"), "runs list shows the decision")
        need("Base case" in page.inner_text(".run.current .run-label"), "runs list shows the label")

        # PDF buttons (the route may not exist yet)
        probe = page.request.get(f"{base}/api/planning-cases/{first}/report.pdf?lang=de")
        if probe.status == 404:
            page.click('[data-act="pdf"][data-lang="de"]')
            page.wait_for_function("document.querySelector('#status').innerText.includes('The German study PDF is not available yet')")
        else:
            with page.expect_download(timeout=LONG) as dl:
                page.click('[data-act="pdf"][data-lang="de"]')
            need(Path(dl.value.path()).read_bytes()[:4] == b"%PDF", "German study is not a PDF")
        need(page.query_selector('[data-act="pdf"][data-lang="en"]') is not None, "English PDF button missing")
        overflow(page, "result")

        # 5. second run: other label, a second window, measured energy
        page.click("#add-window")
        page.fill("#windows li:last-child .w-arrive", "07:00")
        page.fill("#windows li:last-child .w-depart", "09:00")
        page.fill("#windows li:last-child .w-label", "Morning")
        page.check('input[name="measured"][value="energy_kwh"]')
        need(page.text_content('[data-prov="energy_kwh"]') == "measured", "measured tag")
        run_case(page, "Morning top-up")
        second = run_id(page)
        need(second != first, "second run must be a new run")
        need(len(page.query_selector_all('.scen[data-stage="today"] td.cell')) == 6, "scenario grid: 3 demands x 2 windows")
        need("Energy per car" in page.inner_text("#results .meta"), "measured input listed with the result")

        # 6. compare both runs
        page.wait_for_selector(f'#runs input[value="{first}"]:not([disabled])')
        page.check(f'#runs input[value="{first}"]')
        page.check(f'#runs input[value="{second}"]')
        page.click("#compare-btn")
        page.wait_for_selector("#compare-view table")
        need(len(page.query_selector_all("#compare-view thead th")) == 3, "comparison needs two run columns")
        diffs = [r.inner_text() for r in page.query_selector_all("#compare-view tr.diff")]
        need(any(d.startswith("Run label") for d in diffs) and any("Parking windows" in d for d in diffs), f"differing inputs: {diffs!r}")
        cmp = page.inner_text("#compare-view")
        need("Recommendation" in cmp and "Binding limit" in cmp and "Cable + managed charging" in cmp, "comparison rows")
        decided = [line for line in cmp.splitlines() if line.startswith("Decision")]
        need(decided and re.search(r"\tParallel cable\t—$", decided[0]), f"comparison shows the decision of the first run: {decided!r}")
        overflow(page, "compare")
        need(errors == [], f"page errors: {errors}")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 8263)
    print("ok")
