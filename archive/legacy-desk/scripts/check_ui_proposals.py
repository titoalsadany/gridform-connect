"""Browser check: decisions from the Requests step are proposals, one saving everywhere, one status model.

    python3 scripts/check_ui_proposals.py [port]     # prints "ok", exits non-zero on any failure

On the training street (five_house_v1) with two 11 kW chargers at house 4 (A4) and house 5 (A5): decide A4 = second
cable to house 4 on the Requests step and Solve. The Plan step says the choice costs 38,400 € more than the solver's
plan (one cable to house 5 serves both); Keep hides that until the plan changes (here: Solve again). Switch: total
48,000 €, a history entry; Undo: 86,400 € and the notice again; Switch again: the Requests step shows A4 as "Changed
in Plan". The Report's status equals the Requests step's for A4 and A5. With A5 rejected in the plan, the Report and
the area PDF say "Not comparable" instead of a saving. Screenshots go to /tmp/ui-proposals-*.png.
"""
import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from browser import workspace  # noqa: E402
from check_ui_plan import LONG, PAIR, euros, history, idle, mode, need, open_list, total  # noqa: E402


def code(page, sel):
    return page.get_attribute(f"{sel} [data-state]", "data-state")


def requests_states(page):
    mode(page, "requests")
    return {rid: code(page, f'[data-act="select"][data-v="{rid}"] [data-dc-row]') for rid in ("A4", "A5")}


def report_states(page):
    mode(page, "report")
    out = {}
    for tr in page.query_selector_all(".pl-tbl tbody tr"):
        rid = next(r for r in ("A4", "A5") if r in tr.inner_text())
        out[rid] = tr.eval_on_selector("[data-status] [data-state]", "e => e.dataset.state")
    return out


def solve(page):
    page.click('[data-act="pl-solve"]')
    page.wait_for_selector(".pl-solve[aria-busy='true']")
    page.wait_for_selector('[data-act="pl-solve"]:not([disabled])', timeout=LONG)
    idle(page)


def notice(page):
    el = page.query_selector(".pl-prop")
    return el.inner_text() if el else None


def shot(page, name):
    page.screenshot(path=f"/tmp/ui-proposals-{name}.png", full_page=True)


def main(port):
    with workspace(port=port) as (page, errors):
        page.wait_for_selector('[data-act="select"]', timeout=LONG)
        idle(page)
        open_list(page, PAIR, "R1")

        # Requests step: A4 = a second cable to house 4
        page.click('[data-act="dc-open"][data-v="A4"]')
        page.wait_for_selector('.dc-form input[name="dc-pick"][data-holds]', timeout=LONG)
        idle(page)
        need(page.query_selector('.dc-form input[name="dc-pick"][value="parallel_cable"][data-holds="true"]'), "A4 offers a second cable that fits")
        cost = euros(page.inner_text('.dc-form label:has(input[value="parallel_cable"])'))[0]
        need(cost == 38_400, f"the second cable to house 4 costs 38,400 €: {cost}")
        page.check('.dc-form input[name="dc-pick"][value="parallel_cable"]')
        page.click('.dc-form button[type="submit"]')
        page.wait_for_selector(".dc-form", state="detached")
        need(requests_states(page) == {"A4": "requests", "A5": "open"}, "A4 decided on Requests, A5 open")

        # Plan: Solve keeps the choice and says what it costs against the solver's own plan
        mode(page, "plan")
        solve(page)
        need(total(page) == 86_400, f"the plan keeps the choice: {total(page)}")
        text = notice(page)
        need(text and "cost 38,400 € more than the solver's plan" in text and "A4" in text and "A5" not in text, f"notice: {text!r}")
        need(page.query_selector('.pl-prop [data-act="pl-switch"]') and page.query_selector('.pl-prop [data-act="pl-keep"]'), "Switch and Keep")
        left = page.inner_text("#left")
        need("The solver's plan saves 38,400 € against one by one." in left, f"the solver's saving, once and labelled: {left!r}")
        tile = page.inner_text("#left .pl-tot .tile:nth-child(2)")
        need(euros(tile) == [0], f"your plan costs what one by one costs: {tile!r}")
        need("Your plan: 86,400 € · One by one: 86,400 € · Saving: 0 €" in left, f"your plan's own saving, apart from the solver's: {left!r}")
        shot(page, "notice")

        # Keep hides the notice until the plan changes; a new solve is such a change
        page.click('[data-act="pl-keep"]')
        need(notice(page) is None and total(page) == 86_400, "Keep keeps the plan and hides the notice")
        solve(page)
        need(notice(page) and total(page) == 86_400, "a new solve brings the notice back")

        # Switch: the solver's plan, in the history, undoable
        page.click('[data-act="pl-switch"]')
        idle(page)
        need(total(page) == 48_000 and notice(page) is None, f"Switch: {total(page)}")
        h = history(page)
        need("Switched to the solver's plan" in h[0] and "−38,400 €" in h[0], f"history entry: {h[0]!r}")
        need("changed in plan" in page.inner_text('.pl-row[data-id="A4"] .tag').lower(), "A4 changed in Plan")
        page.click('[data-act="pl-undo"]')
        idle(page)
        need(total(page) == 86_400 and notice(page), f"Undo restores the choice: {total(page)}")
        page.click('[data-act="pl-switch"]')
        idle(page)
        need(total(page) == 48_000, "Switch again")

        # one status model: Requests and Report agree
        req = requests_states(page)
        need(req == {"A4": "changed", "A5": "open"}, f"Requests step statuses: {req}")
        need("Changed in Plan" in page.inner_text('[data-act="select"][data-v="A4"] [data-dc-row]'), "A4 says Changed in Plan on the Requests step")
        need(page.inner_text("[data-dc-progress]").startswith("1 of 2 decided"), page.inner_text("[data-dc-progress]"))
        rep = report_states(page)
        need(rep == req, f"Report statuses {rep} differ from Requests {req}")
        left = page.inner_text("#left")
        need(euros(page.inner_text("#left .pl-tot .tile:nth-child(2)")) == [38_400], f"the switched plan's saving: {left!r}")

        # reject A5 in the plan: no saving anywhere, the reason instead
        mode(page, "plan")
        page.click('[data-act="pl-change"][data-v="A5"]')
        page.check('.pl-edit input[name="pl-dec"][value="reject"]')
        page.click('.pl-edit button[type="submit"]')
        page.wait_for_function("document.querySelectorAll('.pl-hist li').length === 2", timeout=LONG)
        idle(page)
        need("The plan holds for the 1 connected request; 1 rejected." in page.inner_text("#left"), "the plan holds only for the connected request")
        req = requests_states(page)
        need(req == {"A4": "changed", "A5": "rejected"}, f"Requests step statuses after the reject: {req}")
        rep = report_states(page)
        need(rep == req, f"Report statuses {rep} differ from Requests {req}")
        left = page.inner_text("#left")
        tile = page.inner_text("#left .pl-tot .tile:nth-child(2)")
        need("Not comparable" in tile and not euros(tile), f"Report saving tile: {tile!r}")
        need("Not comparable: your plan rejects A5, one by one connects it." in left, f"the reason: {left!r}")
        need("Saving:" not in left, f"no saving is claimed: {left!r}")
        shot(page, "report")
        with page.expect_download(timeout=LONG) as dl:
            page.click('[data-act="pl-pdf"]')
        from pypdf import PdfReader
        pdf = " ".join(" ".join(p.extract_text() for p in PdfReader(io.BytesIO(Path(dl.value.path()).read_bytes())).pages).split())
        need("Not comparable: this plan rejects A5, which one by one connects" in pdf, f"PDF summary: {pdf[:600]!r}")
        need("saving 48,000" not in pdf.lower() and "rejected by the planner: a5" in pdf.lower(), f"PDF claims: {pdf[:600]!r}")
        need("changed in Plan" in pdf and "rejected" in pdf, "PDF status column uses the same states")

        # The status is the plan's whenever the plan holds something else than the Requests step's record: reject A5
        # on Requests, Solve (the plan takes the reject), Undo (the solver's plan again, A5 connected at 11 kW).
        mode(page, "requests")
        page.click('[data-act="select"][data-v="A5"]')
        page.click('[data-act="dc-open"][data-v="A5"]')
        page.wait_for_selector('.dc-form input[name="dc-pick"][value="reject"]', timeout=LONG)
        page.check('.dc-form input[name="dc-pick"][value="reject"]')
        page.click('.dc-form button[type="submit"]')
        page.wait_for_selector(".dc-form", state="detached")
        mode(page, "plan")
        with page.expect_response(lambda r: "/api/plan/sensitivity" in r.url, timeout=LONG):   # done before the end
            solve(page)
        need(code(page, '.pl-row[data-id="A5"]') == "rejected", "the solve takes A5's reject from the Requests step")
        page.click('[data-act="pl-undo"]')
        idle(page)
        need(total(page) == 48_000, f"Undo: the solver's plan, both connected: {total(page)}")
        plan_rows = {rid: code(page, f'.pl-row[data-id="{rid}"]') for rid in ("A4", "A5")}
        need(plan_rows == {"A4": "open", "A5": "open"}, f"Plan rows show the plan's state, not the Requests records: {plan_rows}")
        rep = report_states(page)
        need(rep == plan_rows, f"Report statuses {rep} differ from the plan's {plan_rows}")
        need(errors == [], f"page errors: {errors}")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 8203)
    print("ok")
