"""Browser check: a corrupt stored plan is discarded, never thrown.

    python3 scripts/check_ui_restore.py [port]     # prints "ok", exits non-zero on any failure

Solve a plan on the training street, damage the stored JSON (missing `view`, `history` a string), reload and open the
same list: no page error, the Requests view renders, and the Plan step shows no plan.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from browser import workspace  # noqa: E402
from check_ui_plan import LONG, PAIR, idle, mode, need, open_list  # noqa: E402


def main(port):
    with workspace(port=port) as (page, errors):
        page.wait_for_selector('[data-act="select"]', timeout=LONG)
        idle(page)
        open_list(page, PAIR, "R1")
        mode(page, "plan")
        page.click('[data-act="pl-solve"]')
        page.wait_for_selector("#left .pl-cmp", timeout=LONG)
        idle(page)
        for damage in ({"drop": "view", "history": "oops"}, {"accepted": []}):
            page.evaluate("""d => {
                const k = Object.keys(localStorage).find((x) => x.startsWith('gridform-plan:'));
                const P = JSON.parse(localStorage.getItem(k));
                if (d.drop) delete P[d.drop];
                if (d.history) P.history = d.history;
                if (d.accepted) P.accepted = d.accepted;
                localStorage.setItem(k, JSON.stringify(P));
            }""", damage)
            page.reload()
            page.wait_for_selector('[data-act="select"]', timeout=LONG)
            idle(page)
            open_list(page, PAIR, "R1")
            mode(page, "requests")
            need(page.query_selector('[data-act="select"][data-v="A4"]') is not None, "the Requests view must render")
            mode(page, "plan")
            need(page.query_selector("#left .pl-tot") is None and "No plan yet" in page.inner_text("#right"), "a corrupt plan must count as no plan")
            mode(page, "report")
            need("There is no plan yet" in page.inner_text("#left"), "Report must show no plan")
            mode(page, "plan")
            page.click('[data-act="pl-solve"]')   # a fresh solve replaces the corrupt entry
            page.wait_for_selector("#left .pl-cmp", timeout=LONG)
            idle(page)
            page.wait_for_function("!document.body.innerText.includes('Checking how price changes')", timeout=LONG)   # no request left open at shutdown
        need(errors == [], f"page errors: {errors}")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 8198)
    print("ok")
