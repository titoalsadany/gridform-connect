"""Take the README screenshots into docs/img (English and one German view) and render the PDF report page."""
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from browser import workspace

IMG = Path(__file__).resolve().parents[1] / "docs" / "img"
EV, LONG = "NA-2611", 120000


def main(port=8146):
    IMG.mkdir(parents=True, exist_ok=True)
    with workspace(port=port) as (page, errors):
        page.wait_for_selector(f'[data-act="select"][data-v="{EV}"]', timeout=LONG)
        page.click(f'[data-act="select"][data-v="{EV}"]')
        page.wait_for_selector(f'.head .eyebrow:has-text("{EV}")')
        page.wait_for_timeout(1500)
        page.screenshot(path=str(IMG / "requests.png"))
        page.click('[data-act="tab"][data-v="rules"]')
        page.wait_for_function("document.querySelectorAll('.ck').length === 3 && !document.querySelector('.ck .loading')", timeout=LONG)
        page.set_viewport_size({"width": 1440, "height": 1500})
        page.wait_for_timeout(600)
        page.screenshot(path=str(IMG / "rules.png"))
        page.evaluate("import('/gf-i18n.js').then(m => m.setLang('de'))")
        page.wait_for_timeout(1200)
        page.screenshot(path=str(IMG / "rules-de.png"))
        body = {"network_id": "simbench_rural3_v1", "request": {"kind": "ev", "bus_id": "home_24", "p_kw": 22}, "lang": "en", "reference": EV}
        pdf = page.request.post(page.url.rstrip("/") + "/api/report/pdf", data=body, timeout=LONG)
        assert pdf.ok, pdf.status
        (IMG / "report.pdf").write_bytes(pdf.body())
        assert not errors, errors
    subprocess.run(["pdftoppm", "-png", "-r", "90", "-singlefile", str(IMG / "report.pdf"), str(IMG / "report")], check=True)
    (IMG / "report.pdf").unlink()
    print("ok", sorted(p.name for p in IMG.iterdir()))


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 8146)
