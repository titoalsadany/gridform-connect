"""Browser check for the Research view and the growth test in the Plan step.

    python3 scripts/check_ui_research.py [port]     # prints "ok", exits non-zero on any failure

On the village (simbench_rural3_v1): open Research from the More menu, run it with 3 random draws, and check the
findings, the chart, one table row per adoption level and the session cache; no horizontal overflow at 390 px and
1280 px. On the training street (five_house_v1) with the two-charger plan of check_ui_plan.py: test the plan
against growth, check the verdict (also after a reload and in the Report step), then change a decision and check
that the verdict is cleared and the solver's note gives way to "You changed the solved plan". Screenshots go to
/tmp/ui-research-*.png.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from browser import workspace  # noqa: E402
from check_ui_plan import LONG, PAIR, euros, idle, mode, need, open_list, total  # noqa: E402

CHANGED = "You changed the solved plan. The totals below are for your version."


def overflow(page, step):
    for w in (1280, 390):
        page.set_viewport_size({"width": w, "height": 900 if w > 400 else 844})
        page.wait_for_timeout(250)
        need(page.evaluate("document.documentElement.scrollWidth") <= w, f"horizontal overflow at {w} px in the {step} view")
        page.screenshot(path=f"/tmp/ui-research-{step}-{w}.png", full_page=True)
    page.set_viewport_size({"width": 1440, "height": 900})


def research(page):
    page.click("#more-btn")
    page.click('#more-menu [data-act="mode"][data-v="research"]')
    page.wait_for_selector('[data-act="mode"][data-v="research"][aria-current="page"]', state="attached")
    page.wait_for_selector("#left .rs-run")


def main(port):
    with workspace(port=port) as (page, errors):
        calls = []
        page.on("request", lambda r: calls.append(r.url) if r.url.endswith("/api/growth/scenarios") else None)
        page.wait_for_selector('[data-act="select"]', timeout=LONG)
        idle(page)
        need(page.eval_on_selector("#net", "e => e.value") == "simbench_rural3_v1", "the village is the first network")

        # Research view: intro, settings, run with 3 draws
        research(page)
        left = page.inner_text("#left")
        need("What happens to this grid as more homes get an 11 kW charger?" in left, f"intro sentence missing: {left!r}")
        page.click('label:has(input[name="rs-seeds"][value="3"])')
        page.click('[data-act="rs-run"]')
        page.wait_for_selector(".rs-find li", timeout=LONG)
        idle(page)
        found = page.query_selector_all(".rs-find li")
        need(found and all(li.inner_text().strip().endswith(".") for li in found), "at least one conclusion sentence")
        sections = [h.inner_text().lower() for h in page.query_selector_all("#right .rs h3")]
        need(sections and sections[0] == "findings", f"the findings come first: {sections!r}")
        need(page.query_selector("#right .rs-chart svg.chart") is not None, "chart SVG missing")
        rows = [r.inner_text().split("\t")[0].strip() for r in page.query_selector_all(".rs-tbl tbody tr")]
        need(rows == ["10 %", "20 %", "30 %", "40 %", "50 %"], f"one table row per adoption level: {rows!r}")
        right = page.inner_text("#right")
        labels = page.text_content("#right .rs-chart svg")
        need("No action" in labels and "Reinforcement" in labels, f"direct line labels missing: {labels!r}")
        same = "In this screening dimming gives the same result as no action; use the year simulation to judge dimming." in right
        need(same != ("Dimming" in labels), "either a dimming line or the sentence that dimming changes nothing, not both")
        need(page.query_selector("#right details:not([open]) summary") is not None, "assumptions are collapsed by default")
        need("Engineering review required." in right, "the note must always be visible")
        overflow(page, "research")

        # cached for the session: leaving and coming back does not run it again
        n = len(calls)
        mode(page, "requests")
        research(page)
        need(page.query_selector(".rs-find li") is not None and len(calls) == n, "results must come from the session cache")

        # Plan step on the training street: the two-charger plan, then the growth test
        mode(page, "requests")
        open_list(page, PAIR, "R1")
        mode(page, "plan")
        page.click('[data-act="pl-solve"]')
        page.wait_for_selector("#left .pl-cmp", timeout=LONG)
        idle(page)
        need(CHANGED not in page.inner_text("#left"), "an unchanged plan must not say it was changed")
        page.click('label:has(input[name="pl-glevel"][value="0.3"])')
        page.click('[data-act="pl-grow"]')
        page.wait_for_selector(".pl-grow-r", timeout=LONG)
        idle(page)
        verdict = page.inner_text(".pl-grow-r")
        need("With this plan" in verdict and "random draws at 30 % adoption" in verdict, f"verdict text: {verdict!r}")
        need(" of 5 draws at 30 % adoption." in verdict and "limit" in verdict, f"draw count and first limit: {verdict!r}")
        overflow(page, "plan")

        # stored with the plan: back after a reload, and one line in the Report step
        page.reload()
        page.wait_for_selector('[data-act="select"]', timeout=LONG)
        idle(page)
        open_list(page, PAIR, "R1")
        mode(page, "plan")
        page.wait_for_selector(".pl-grow-r", timeout=10_000)
        mode(page, "report")
        need("Growth test at 30 % adoption: holds in" in page.inner_text("#left"), "Report needs the growth line")
        mode(page, "plan")

        # change A5 to "reject": the verdict is cleared, the solver's note gives way, the saving uses the new total
        page.click('[data-act="pl-change"][data-v="A5"]')
        page.check('.pl-edit input[name="pl-dec"][value="reject"]')
        page.click('.pl-edit button[type="submit"]')
        page.wait_for_selector(".pl-hist li", timeout=LONG)
        idle(page)
        left = page.inner_text("#left")
        need(page.query_selector(".pl-grow-r") is None, "the growth verdict must be cleared when the plan changes")
        need(CHANGED in left and "Cheapest plan built" not in left and "Best plan found" not in left, "changed-plan sentence instead of the solver's note")
        tile = page.inner_text("#left .pl-tot .tile:nth-child(2)")
        need("Saving vs. one by one" in tile.replace("\n", " ") or "SAVING VS. ONE BY ONE" in tile, f"saving tile label: {tile!r}")
        # one saving rule: a plan that rejects a request one by one connects is not comparable, so no euro saving
        need("Not comparable" in tile and not euros(tile), f"saving tile after a rejection must say Not comparable: {tile!r}")
        need("your plan rejects A5" in left, f"the reason must name the rejected request: {left!r}")
        mode(page, "report")
        rep = page.inner_text("#left")
        need(CHANGED in rep and "Growth test at" not in rep, "Report: changed-plan sentence and no old growth line")
        need(errors == [], f"page errors: {errors}")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 8198)
    print("ok")
