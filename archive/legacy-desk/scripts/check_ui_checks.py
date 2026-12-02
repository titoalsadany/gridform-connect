"""Browser check for the Rules tab, the cost comparison under Fixes and the Year view of the Day tab.

    python scripts/check_ui_checks.py [port]     # prints "ok", exits non-zero on any failure

Uses the village network and its sample list (NA-2611: 22 kW charger at the far home, NA-2613: 25 kW solar there).
Screenshots go to /tmp/ui-checks-*.png.
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from browser import workspace  # noqa: E402

EV, PV = "NA-2611", "NA-2613"
LONG = 240_000   # the server calculates one request at a time; the slowest step waits behind others


def need(cond, msg):
    if not cond:
        raise SystemExit(f"FAIL: {msg}")


def shot(page, name, tall=True):
    size = page.viewport_size
    if tall:
        page.set_viewport_size({"width": size["width"], "height": 3200})
        page.wait_for_timeout(150)
    page.screenshot(path=f"/tmp/ui-checks-{name}.png")
    if tall:
        page.set_viewport_size(size)


def select(page, rid):
    page.click(f'[data-act="select"][data-v="{rid}"]')
    page.wait_for_selector(f'.head .eyebrow:has-text("{rid}")')


def tab(page, name):
    page.click(f'[data-act="tab"][data-v="{name}"]')
    page.wait_for_selector(f'[data-act="tab"][data-v="{name}"][aria-selected="true"]')


def rules_ready(page):
    page.wait_for_function("document.querySelectorAll('.ck').length === 3 && !document.querySelector('.ck .loading')", timeout=LONG)


def main(port):
    with workspace(port=port) as (page, errors):
        page.wait_for_selector(f'[data-act="select"][data-v="{EV}"]', timeout=LONG)
        select(page, EV)

        # Rules: three cards, short-circuit status word and chart
        tab(page, "rules")
        rules_ready(page)
        need(not page.query_selector(".ck .bad + .actions-row [data-act='ck-retry']"), "a Rules card shows an error")
        st = page.inner_text(".ck-sc .ck-st")
        need(any(w in st for w in ("Passes", "Check with real fuse data", "Fails")), f"short-circuit status word missing: {st!r}")
        need(page.query_selector(".ck-sc svg.chart.xy") is not None, "short-circuit chart <svg> missing")
        need(len(page.query_selector_all(".ck-sc svg.chart.xy polyline")) == 2, "short-circuit chart needs two lines")
        need("rule is for generators" in page.inner_text(".ck-vc"), "3 % card should say the rule is for generators for an EV")
        shot(page, "rules-ev")

        # Single-phase: 22 kW on one phase is not allowed
        page.click('[data-act="ck-phases"][data-v="1"]')
        page.wait_for_selector(".ck-ph [data-ck-rule]", timeout=LONG)
        rule = page.inner_text(".ck-ph [data-ck-rule]")
        need("Not allowed" in rule, f"22 kW single-phase must be not allowed, got {rule!r}")
        need("4.6" in page.inner_text(".ck-ph"), "4.6 kVA limit missing")
        need(len(page.query_selector_all(".ck-ph .tiles .tile")) == 2, "single- vs three-phase tiles missing")
        shot(page, "rules-single-phase")

        # PV: the 3 % card shows a percent value
        select(page, PV)
        rules_ready(page)
        vc = page.inner_text(".ck-vc")
        need(re.search(r"\d+\.\d+ %", vc), f"3 % card shows no percent value: {vc[:200]!r}")
        need(page.query_selector(".ck-vc svg.chart") is not None, "3 % card margin bar missing")
        shot(page, "rules-pv")

        # Fixes: compare by cost, then change the cable price and recalculate
        select(page, EV)
        tab(page, "fixes")
        fixed = page.inner_text(".ck-fixed")
        need(fixed.strip() == "Costs are planning assumptions, not official prices.", f"fixed assumptions line: {fixed!r}")
        page.click('[data-act="ck-cost"]')
        page.wait_for_selector(".ck-tbl tbody tr", timeout=LONG)
        need(any("€" in r.inner_text() for r in page.query_selector_all(".ck-tbl tbody tr")), "no table row with €")
        need(page.query_selector(".ck-fixed") is not None, "fixed assumptions line gone after loading")
        cable = '[data-ck-row="parallel_cable"] .ck-eur'
        need(page.query_selector(cable) is not None, "cable option missing")
        before = page.inner_text(cable)
        page.click('[data-act="ck-row"][data-v="parallel_cable"]')
        need(page.query_selector(".ck-detail") is not None, "expandable row did not open")
        page.click(".ck-edit summary")
        page.fill('[data-ck-cost="cable_eur_per_m"]', "200")
        page.click('[data-act="ck-recalc"]')
        page.wait_for_function(f"(() => {{ const e = document.querySelector('{cable}'); return e && e.textContent !== {before!r}; }})()", timeout=LONG)
        after = page.inner_text(cable)
        need(after != before, "cable cost did not change")
        shot(page, "fixes-cost")

        # Day -> Year
        tab(page, "day")
        page.click('[data-act="ck-view"][data-v="year"]')
        page.wait_for_selector(".ck-year .tiles", timeout=LONG)
        need(len(page.query_selector_all(".ck-year .tiles .tile")) == 3, "year headline tiles missing")
        need(len(page.query_selector_all(".ck-year svg.months rect")) == 24, "month chart needs 12 x 2 bars")
        need("Screened all" in page.inner_text(".ck-year"), "screening line missing")
        shot(page, "year")

        need(errors == [], f"page errors: {errors}")

        # Phone width: no horizontal overflow with the Rules tab open
        page.set_viewport_size({"width": 390, "height": 844})
        tab(page, "rules")
        rules_ready(page)
        page.wait_for_timeout(300)
        sw = page.evaluate("document.documentElement.scrollWidth")
        need(sw <= 390, f"horizontal overflow at 390 px: scrollWidth {sw}")
        page.evaluate("document.querySelector('.ck').scrollIntoView()")
        page.screenshot(path="/tmp/ui-checks-390-rules.png", full_page=True)
        tab(page, "fixes")
        page.wait_for_selector(".ck-tbl")
        need(page.evaluate("document.documentElement.scrollWidth") <= 390, "horizontal overflow at 390 px in Fixes")
        page.screenshot(path="/tmp/ui-checks-390-fixes.png", full_page=True)
        tab(page, "day")
        page.wait_for_selector(".ck-year .tiles")
        need(page.evaluate("document.documentElement.scrollWidth") <= 390, "horizontal overflow at 390 px in Year")
        page.screenshot(path="/tmp/ui-checks-390-year.png", full_page=True)
        need(errors == [], f"page errors: {errors}")
    print("ok")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 8151)
