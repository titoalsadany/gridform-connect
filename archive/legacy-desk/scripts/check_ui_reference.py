"""Browser check for the Reference circuit view (hand calculation versus solver).

    python3 scripts/check_ui_reference.py [port]     # prints "ok", exits non-zero on any failure

Open Reference circuit from the More menu; check the table holds hand and solver numbers for the default case,
change the power and see the numbers change; no horizontal overflow at 390 px and 1280 px.
Screenshots: /tmp/ui-reference-1280.png and /tmp/ui-reference-390.png.
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from browser import workspace  # noqa: E402


def need(cond, msg):
    if not cond:
        raise SystemExit(f"FAIL: {msg}")


def first_numbers(row_text):
    return [float(x) for x in re.findall(r"\d+\.\d+", row_text)]


def main(port):
    with workspace(port=port) as (page, errors):
        page.click("#more-btn")
        page.click('#more-menu [data-act="mode"][data-v="reference"]')
        page.wait_for_selector(".rf-tbl tbody tr", timeout=30_000)
        rows = {r.query_selector("th").inner_text().strip().lower(): r.inner_text() for r in page.query_selector_all(".rf-tbl tbody tr")}
        head = page.inner_text(".rf-tbl thead").lower()
        need("hand calculation" in head and "solver" in head and "difference" in head, f"table head: {head!r}")
        cur = first_numbers(rows["current"])
        need(len(cur) >= 2 and abs(cur[0] - 15.877) < 0.001 and abs(cur[1] - 15.900) < 0.001, f"default current row: {rows["current"]!r}")
        need(page.query_selector("#right svg.rf-svg") is not None, "one-line diagram missing")
        right = page.text_content("#right")
        need("√3" in right and "slightly larger" in right and "Balanced three-phase" in right, "formulas, explanation and assumptions missing")

        page.fill("#rf-p_kw", "50")
        page.press("#rf-p_kw", "Tab")
        page.wait_for_function("document.querySelector('.rf-tbl tbody tr td')?.innerText.includes('72.')", timeout=15_000)
        need(page.inner_text("#left").count("aria-invalid") == 0, "valid values must not be flagged")
        page.fill("#rf-p_kw", "0")
        page.press("#rf-p_kw", "Tab")
        page.wait_for_selector("#left [role=alert]")
        page.fill("#rf-p_kw", "11")
        page.press("#rf-p_kw", "Tab")
        page.wait_for_selector(".rf-tbl tbody tr")

        for w, h in ((1280, 900), (390, 844)):
            page.set_viewport_size({"width": w, "height": h})
            page.wait_for_timeout(250)
            need(page.evaluate("document.documentElement.scrollWidth") <= w, f"horizontal overflow at {w} px")
            page.screenshot(path=f"/tmp/ui-reference-{w}.png", full_page=True)
        need(errors == [], f"page errors: {errors}")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 8199)
    print("ok")
