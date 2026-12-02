"""Browser check for the area plan: every request planned feeder by feeder, then all feeders checked together.

    python3 scripts/check_ui_area.py [port]     # prints "ok", exits non-zero on any failure

On the village (simbench_rural3_v1), eight requests on four feeders, picked from the network's topology: two 40 kW
chargers alone on two small feeders (together they load the shared transformer) and three 11 kW chargers at the far
end of each of the two largest feeders. Solve, check the feeder sections, the station section and the "All feeders
together" panel; fold a feeder and see it stay folded; reject one charger and see the panel checked again; reload
and see the plan return; the Report step groups the table by feeder, shows the joint check and writes the PDF; a
stored plan of the old single-plan shape counts as no plan. No horizontal overflow at 390 px and 1280 px.
Screenshots go to /tmp/ui-area-*.png.
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from browser import workspace  # noqa: E402
from check_ui_plan import LONG, idle, mode, need  # noqa: E402

SOLVE = 540_000
NET = "simbench_rural3_v1"
SUMMARY = re.compile(r"^Feeder (\d+) · (\d+) requests? · [\d,]+ €$")


def pick(topo):
    """(csv bytes, ids by feeder) for eight requests on four feeders of the village."""
    homes = {}
    for b in topo["buses"]:
        if b["id"].startswith("home_") and b.get("feeder") is not None:
            homes.setdefault(b["feeder"], []).append(b)
    by_size = sorted(homes, key=lambda f: (-len(homes[f]), f))
    big, small = by_size[:2], [f for f in sorted(homes, key=lambda f: (len(homes[f]), f)) if f not in by_size[:2]][:2]
    rows, feeder_of = [], {}
    for n, f in enumerate(small, 1):
        rows.append((f"Z{n}", "ev", homes[f][0]["id"], 40)); feeder_of[f"Z{n}"] = f
    for f in big:
        for b in sorted(homes[f], key=lambda b: -b["dist_m"])[:3]:
            rid = f"Z{len(rows) + 1}"
            rows.append((rid, "ev", b["id"], 11)); feeder_of[rid] = f
    csv = "id,kind,bus,p_kw\n" + "".join(f"{rid},{kind},{bus.split('_')[1]},{kw}\n" for rid, kind, bus, kw in rows)
    return csv.encode(), feeder_of


def upload(page, data):
    if page.eval_on_selector("#net", "e => e.value") != NET:
        page.select_option("#net", NET)
        page.wait_for_selector('[data-act="select"]', timeout=LONG)
        idle(page)
    page.set_input_files("#file", files=[{"name": "area.csv", "mimeType": "text/csv", "buffer": data}])
    page.wait_for_selector('[data-act="select"][data-v="Z8"]', timeout=LONG)
    idle(page)


def overflow(page, step):
    for w in (1280, 390):
        page.set_viewport_size({"width": w, "height": 900 if w > 400 else 844})
        page.wait_for_timeout(250)
        need(page.evaluate("document.documentElement.scrollWidth") <= w, f"horizontal overflow at {w} px in the {step} step")
        page.screenshot(path=f"/tmp/ui-area-{step}-{w}.png", full_page=True)
    page.set_viewport_size({"width": 1440, "height": 900})


def panel(page):
    """(icon, verdict text, data-after, whole text) of the "All feeders together" panel."""
    p = page.query_selector("#right .pl-joint")
    need(p is not None, "the All feeders together panel is missing")
    text = p.inner_text()
    need("All feeders together" in text or "ALL FEEDERS TOGETHER" in text, f"panel heading: {text!r}")
    icon = p.query_selector(".pl-st .g").inner_text() if p.query_selector(".pl-st .g") else ""
    verdict = p.query_selector(".pl-st").inner_text() if p.query_selector(".pl-st") else ""
    return icon, verdict, p.get_attribute("data-after"), text


def feeders(page):
    return [d for d in page.query_selector_all("#right details.pl-fd") if d.get_attribute("data-feeder") != "station"]


def main(port):
    with workspace(port=port) as (page, errors):
        page.wait_for_selector('[data-act="select"]', timeout=LONG)
        idle(page)
        base = page.url.split("#")[0].rstrip("/")
        topo = page.request.get(f"{base}/api/networks/{NET}/topology").json()
        data, feeder_of = pick(topo)
        need(len(set(feeder_of.values())) >= 2, f"requests must sit on at least two feeders: {feeder_of}")
        upload(page, data)

        # Solve: one call to the area route, all eight requests planned, no "left out" notice
        mode(page, "plan")
        calls = []
        page.on("request", lambda r: calls.append(r.url.rsplit("/api/", 1)[-1]) if "/api/plan/" in r.url else None)
        page.click('[data-act="pl-solve"]')
        page.wait_for_selector("#right .pl-joint", timeout=SOLVE)
        idle(page)
        need("plan/solve-area" in calls and "plan/solve" not in calls, f"the solve must call the area route: {calls}")
        need("left out" not in page.inner_text("#left"), "no request may be left out")
        need(len(page.query_selector_all("#right .pl-row")) == 8, "every request has a row")

        # one section per feeder, in feeder order, each with its requests; the station once if it has measures
        secs = feeders(page)
        need(len(secs) >= 2, f"at least two feeder sections, got {len(secs)}")
        seen = []
        for d in secs:
            summ = d.query_selector("summary").inner_text().strip()
            m = SUMMARY.match(summ)
            need(m, f"feeder summary: {summ!r}")
            ids = [r.get_attribute("data-id") for r in d.query_selector_all(".pl-row")]
            need(len(ids) == int(m.group(2)) and all(feeder_of[i] == int(m.group(1)) for i in ids), f"feeder {m.group(1)} rows: {ids}")
            need(d.get_attribute("open") is not None, "feeder sections start open")
            seen.append(int(m.group(1)))
        need(seen == sorted(seen) and set(seen) == set(feeder_of.values()), f"feeder sections: {seen}")
        need(len(page.query_selector_all('#right details.pl-fd[data-feeder="station"]')) <= 1, "the station section appears at most once")

        icon, verdict, after, text = panel(page)
        need(icon in ("✓", "✗"), f"the panel needs an icon, not colour alone: {icon!r}")
        need((icon == "✓" and "All plans hold together." in verdict) or (icon == "✗" and "The plans do not hold together:" in verdict), f"panel verdict: {verdict!r}")
        need(after == "solve" and "Checked when the plan was solved:" in text, f"panel must name the solve's check: {text!r}")
        station = page.query_selector('#right details.pl-fd[data-feeder="station"]')
        if "Fixed by the joint check:" in text:   # the tag below is upper-case on screen
            need(station is not None and "added by the joint check" in station.inner_text().lower(), "the joint check's measure is labelled in the station section")
        tile = page.inner_text("#left .pl-tot .tile:nth-child(2)")
        need(re.search(r"[\d,]+ €|Not comparable", tile), f"saving tile: {tile!r}")
        if "−" in page.inner_text("#left .pl-cmp"):
            need("Planning together costs" in page.inner_text("#left"), "a negative saving is said in words")
        overflow(page, "plan")

        # fold a feeder: it stays folded when the view is drawn again
        key = secs[0].get_attribute("data-feeder")
        page.click(f'#right details.pl-fd[data-feeder="{key}"] > summary')
        other = next(rid for rid, f in feeder_of.items() if str(f) != key)
        first = page.query_selector(f'#right .pl-row[data-id="{other}"] [data-act="pl-accept"]')
        need(first is not None, "an Accept button in a feeder section")
        first.click()
        need(page.query_selector(f'#right details.pl-fd[data-feeder="{key}"][open]') is None, "a folded feeder must stay folded")
        page.click(f'#right details.pl-fd[data-feeder="{key}"] > summary')
        page.click('[data-act="pl-undo"]')

        # reject Z1: the whole area is checked again and the panel says so
        calls.clear()
        page.click('[data-act="pl-change"][data-v="Z1"]')
        page.check('.pl-edit input[name="pl-dec"][value="reject"]')
        page.click('.pl-edit button[type="submit"]')
        page.wait_for_selector(".pl-hist li", timeout=SOLVE)
        idle(page)
        need(calls and all(c == "plan/check" for c in calls), f"a change is checked with /api/plan/check: {calls}")
        icon2, verdict2, after2, text2 = panel(page)
        need(after2 == "change" and "Checked again after your change:" in text2, f"the panel must be checked again after a change: {text2!r}")
        need(icon2 in ("✓", "✗") and verdict2, "the checked panel keeps its icon and text")
        h = [li.inner_text() for li in page.query_selector_all(".pl-hist li")]
        need(len(h) == 1 and "Z1" in h[0] and "Reject the request" in h[0], f"history entry: {h!r}")
        before = page.inner_text("#right .pl-joint")

        # reload: the same list brings the plan back, checked state included
        page.reload()
        page.wait_for_selector('[data-act="select"]', timeout=LONG)
        idle(page)
        upload(page, data)
        mode(page, "plan")
        page.wait_for_selector("#right .pl-joint", timeout=10_000)
        need(page.inner_text("#right .pl-joint") == before, "the joint panel is not restored after reload")
        need(len(page.query_selector_all("#right .pl-row")) == 8 and len(feeders(page)) >= 2, "plan not restored after reload")
        need(page.query_selector(".banner") is None, "a matching list must not be marked stale")

        # Report: table grouped by feeder with a Feeder column, the joint check line, the PDF
        mode(page, "report")
        head = page.inner_text(".pl-tbl thead")
        need(head.split("\t")[0].strip().lower() == "feeder" or head.lower().startswith("feeder"), f"Feeder column first: {head!r}")
        col = [int(td.inner_text()) for td in page.query_selector_all(".pl-tbl tbody tr td:first-child")]
        need(len(col) == 8 and col == sorted(col), f"report rows grouped by feeder: {col}")
        left = page.inner_text("#left")
        need("All feeders together" in left and ("All plans hold together." in left or "The plans do not hold together:" in left), "Report needs the joint check line")
        with page.expect_download(timeout=LONG) as dl:
            page.click('[data-act="pl-pdf"]')
        need(Path(dl.value.path()).read_bytes()[:4] == b"%PDF", "area report is not a PDF")
        overflow(page, "report")

        # a stored plan of the old shape (one /api/plan/solve result) counts as no plan, without an error
        page.evaluate("""() => {
            const k = Object.keys(localStorage).find((x) => x.startsWith('gridform-plan:'));
            const P = JSON.parse(localStorage.getItem(k));
            P.v = 1; delete P.solve.feeders; delete P.view.joint;
            localStorage.setItem(k, JSON.stringify(P));
        }""")
        page.reload()
        page.wait_for_selector('[data-act="select"]', timeout=LONG)
        idle(page)
        upload(page, data)
        mode(page, "plan")
        need("No plan yet" in page.inner_text("#right") and page.query_selector("#left .pl-tot") is None, "an old plan must count as no plan")
        need(errors == [], f"page errors: {errors}")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 8199)
    print("ok")
