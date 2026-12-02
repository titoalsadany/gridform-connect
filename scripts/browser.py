"""Open the workspace in headless Chromium for checks: starts the server, serves three.js locally, collects page errors.

    from browser import workspace
    with workspace(port=8140) as (page, errors):
        page.click('[data-act="mode"][data-v="grid"]'); ...
        assert not errors

Run as a script for a smoke check:  python scripts/browser.py [port]
"""
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
THREE = Path(os.environ.get("THREE_JS", str(ROOT / "src/gridform/web/vendor/three.module.js")))


@contextmanager
def workspace(port=8140, width=1440, height=900, env=None):
    from playwright.sync_api import sync_playwright
    db = tempfile.mkdtemp(prefix="gridform-browser-")
    server = subprocess.Popen([sys.executable, "-m", "uvicorn", "gridform.api:create_app", "--factory", "--port", str(port)],
                              cwd=ROOT, env={**os.environ, "PYTHONPATH": str(ROOT / "src"), "GRIDFORM_DB": f"{db}/studies.sqlite3", **(env or {})},
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(100):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=1)
                break
            except OSError:
                time.sleep(0.2)
        else:
            raise RuntimeError("server did not start")
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=os.environ.get("CHROMIUM_BIN"), args=["--use-gl=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"])
            page = browser.new_page(viewport={"width": width, "height": height})
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("console", lambda m: errors.append(m.text) if m.type == "error" and "Failed to load resource" not in m.text else None)
            page.route("**/three.module.js", lambda r: r.fulfill(path=str(THREE), content_type="text/javascript"))
            page.route("**/fonts.g*/**", lambda r: r.abort())
            page.goto(f"http://127.0.0.1:{port}/")
            page.wait_for_selector("#left .row, #left button, #left li", timeout=60000)
            yield page, errors
            browser.close()
    finally:
        server.terminate()
        try:
            server.wait(timeout=10)
        except subprocess.TimeoutExpired:   # a calculation the page left behind is still running: stop it
            server.kill()
            server.wait(timeout=10)


if __name__ == "__main__":
    with workspace(int(sys.argv[1]) if len(sys.argv) > 1 else 8140) as (page, errors):
        page.wait_for_timeout(1500)
        page.screenshot(path="/tmp/gridform-smoke.png")
        print("title:", page.title(), "| errors:", errors)
