"""German interface check (dictionary). Prints "ok" and exits 0, or prints every failure and exits 1.

    python3 scripts/check_i18n.py --scope modules        # keys of gf-checks, gf-account, gf-lang
    python3 scripts/check_i18n.py --scope all            # keys of every web module

Every t('…') key used in scope has a German text; dictionary values keep the key's {placeholders}, are not empty and
are not the English key itself (except ALLOW). In the modules scope, t(non-literal) is an error, because the parser
cannot see such a key. --static is accepted for older callers; the browser part drove the legacy desk and is archived
(archive/legacy-desk/scripts/check_i18n.py). The German project screens are checked by check_i18n_app.py --project.
"""
import argparse
import base64
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "src" / "gridform" / "web"
MODULES = ["gf-checks.js", "gf-account.js", "gf-lang.js"]
SKIP = {"gf-de-app.js", "gf-de-modules.js", "gf-i18n.js"}
ALLOW = {"Winter", "PowerFactory (.zip)", "kW", "kWh", "kVA", "EN", "DE", "PDF", "p.u.", "OK", "pp", "Download", "Import", "Details", "1", "2", "3", "Version", "Version {n}", "{q} m × {u} €/m"}   # the same word in both languages

# t('…'), t("…") or t(`…`) where t is a whole identifier (not .t( or fmt().
CALL = re.compile(r"(?<![\w.$])t\(\s*(?:'((?:[^'\\\n]|\\.)*)'|\"((?:[^\"\\\n]|\\.)*)\"|`((?:[^`\\$]|\\.)*)`)")
ANY_CALL = re.compile(r"(?<![\w.$])t\(\s*(?!['\"`])([^)\n]{0,40})")
PH = re.compile(r"\{(\w+)\}")


def unescape(s):
    return re.sub(r"\\(.)", lambda m: {"n": "\n", "t": "\t"}.get(m.group(1), m.group(1)), s)


def keys_in(path):
    text = path.read_text(encoding="utf-8")
    keys = [unescape(next(g for g in m.groups() if g is not None)) for m in CALL.finditer(text)]
    # identifiers named t that are not the translation function: arrow/loop variables such as (t) => or const t =
    dynamic = [m.group(1).strip() for m in ANY_CALL.finditer(text)]
    return keys, dynamic


def load_dict(name):
    src = (WEB / name).read_text(encoding="utf-8")
    url = "data:text/javascript;base64," + base64.b64encode(src.encode()).decode()
    out = subprocess.run(["node", "--input-type=module", "-e", f"const m = await import({json.dumps(url)}); console.log(JSON.stringify(m.default));"],
                         capture_output=True, text=True, check=False)
    if out.returncode:
        raise SystemExit(f"FAIL: could not load {name}:\n{out.stderr}")
    return json.loads(out.stdout)


def static(scope):
    fails, warns = [], []
    files = [WEB / f for f in MODULES] if scope == "modules" else sorted(p for p in WEB.glob("*.js") if p.name not in SKIP)
    used = {}
    for path in files:
        keys, dynamic = keys_in(path)
        for k in keys:
            used.setdefault(k, path.name)
        for d in dynamic:
            (fails if scope == "modules" else warns).append(f"{path.name}: t() with a non-literal key: t({d}…")
    mod, app = load_dict("gf-de-modules.js"), load_dict("gf-de-app.js")
    de = mod if scope == "modules" else {**app, **mod}
    for k, where in sorted(used.items(), key=lambda kv: (kv[1], kv[0])):
        if k not in de:
            fails.append(f"missing German text ({where}): {k!r}")
    checked = {"gf-de-modules.js": mod} if scope == "modules" else {"gf-de-modules.js": mod, "gf-de-app.js": app}
    for name, d in checked.items():
        for k, v in d.items():
            if not isinstance(v, str) or not v.strip():
                fails.append(f"{name}: empty value for {k!r}")
            elif v == k and k not in ALLOW:
                fails.append(f"{name}: value is the English key: {k!r}")
            elif sorted(PH.findall(k)) != sorted(PH.findall(v)):
                fails.append(f"{name}: placeholders differ for {k!r}: {sorted(set(PH.findall(k)))} vs {sorted(set(PH.findall(v)))}")
    if scope == "modules":
        unused = sorted(set(mod) - set(used))
        warns += [f"gf-de-modules.js: entry not used by the modules: {k!r}" for k in unused]
    return fails, warns, len(used), len(mod)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scope", choices=["modules", "all"], default="modules")
    ap.add_argument("--static", action="store_true", help="accepted for older callers: the check is static only")
    a = ap.parse_args()
    fails, warns, n_used, n_mod = static(a.scope)
    for w in warns:
        print("warning:", w)
    for f in fails:
        print("FAIL:", f)
    print(f"{n_used} keys in scope, {n_mod} entries in gf-de-modules.js")
    if fails:
        sys.exit(1)
    print("ok")


if __name__ == "__main__":
    main()
