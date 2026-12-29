#!/usr/bin/env python3
"""
Report where the demo has drifted from its upstream sources. Read-only.

    python3 scripts/check_drift.py

Checks, each against the newest public source:
  * hrx-loom pin in strix-halo/01_install_loom.sh and frontend/index.html
    vs the latest release on PyPI
  * data/catalog.json `generated` and model count vs loom-fun.dev/assets/loom-data.js
    (counting models on the same primary device the catalog was built for)
  * the SKILLS list in frontend/app.js vs the skills table in the loom-skills README
  * every https link in frontend/index.html and README.md still answers

Exit status 0 = nothing drifted, 1 = drift found, 2 = a source was unreachable.
Standard library only, so it runs anywhere the demo does.
"""

import json
import pathlib
import re
import sys
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
UA = {"User-Agent": "hrx-loom-demo-drift-check"}
PYPI = "https://pypi.org/pypi/hrx-loom/json"
LOOM_DATA = "https://loom-fun.dev/assets/loom-data.js"
SKILLS_README = "https://raw.githubusercontent.com/loom-fun/loom-skills/main/README.md"


def fetch(url, timeout=30):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:   # follows redirects
        return r.read().decode("utf-8", errors="replace")


def loom_data(text):
    body = text[text.index("window.LOOM_DATA"):]
    body = body[body.index("=") + 1:].strip()
    depth = 0
    for i, ch in enumerate(body):
        depth += (ch == "{") - (ch == "}")
        if depth == 0 and ch == "}":
            return json.loads(body[:i + 1])
    raise ValueError("unbalanced LOOM_DATA object")


def main():
    drift, unreachable = [], []

    def check(name, ours, theirs):
        status = "ok   " if ours == theirs else "DRIFT"
        if ours != theirs:
            drift.append(name)
        print(f"  {status} {name}: demo={ours!r} upstream={theirs!r}")

    print("hrx-loom version")
    pins = set(re.findall(r'LOOM_VERSION-([0-9][0-9.]*)',
                          (ROOT / "strix-halo" / "01_install_loom.sh").read_text()))
    pins |= set(re.findall(r"hrx-loom\[hf\]==([0-9][0-9.]*)",
                           (ROOT / "frontend" / "index.html").read_text()))
    try:
        info = json.loads(fetch(PYPI))
        latest = info["info"]["version"]
        date = (info["releases"].get(latest) or [{}])[0].get("upload_time", "")[:10]
        check(f"pinned version (latest released {date})", sorted(pins), [latest])
    except (urllib.error.URLError, KeyError, ValueError) as e:
        unreachable.append(f"PyPI: {e}")

    print("catalog")
    cat = json.loads((ROOT / "data" / "catalog.json").read_text(encoding="utf-8"))
    device = (cat.get("device") or {}).get("id", "strix-halo")
    try:
        up = loom_data(fetch(LOOM_DATA))
        n = sum(1 for m in up.get("models", [])
                if (m.get("primary_device") or "strix-halo") == device)
        check("generated", cat.get("generated"), up.get("generated"))
        # Shown models plus those build_catalog.py left out for lacking a
        # CI-linked run, so a newly published model still shows as drift.
        ours = cat.get("model_count", 0) + len(cat.get("excluded_no_ci") or [])
        check(f"models on {device} (shown + no-CI excluded)", ours, n)
    except (urllib.error.URLError, ValueError) as e:
        unreachable.append(f"loom-data.js: {e}")

    print("skills")
    ours = re.findall(r'^\s*\["(loom[a-z-]*)",', (ROOT / "frontend" / "app.js").read_text(), re.M)
    try:
        readme = fetch(SKILLS_README)
        theirs = re.findall(r"^\| `(loom[a-z-]*)` \|", readme, re.M)
        check("skills table", sorted(ours), sorted(theirs))
    except urllib.error.URLError as e:
        unreachable.append(f"loom-skills README: {e}")

    print("links")
    links = set()
    for f in ("frontend/index.html", "README.md"):
        links |= set(re.findall(r'https://[^\s"\'<>)\]]+', (ROOT / f).read_text(encoding="utf-8")))
    for url in sorted(links):
        if "<" in url or "huggingface.co/loom-fun/" in url and "resolve" in url:
            continue   # templated command text, not a link
        try:
            req = urllib.request.Request(url, headers=UA, method="HEAD")
            with urllib.request.urlopen(req, timeout=20) as r:
                final = r.geturl()
            moved = final.rstrip("/") != url.rstrip("/")
            print(f"  {'MOVED' if moved else 'ok   '} {url}" + (f" -> {final}" if moved else ""))
            if moved:
                drift.append(f"link {url}")
        except urllib.error.HTTPError as e:
            if e.code in (403, 405, 429):   # HEAD refused or rate-limited; not evidence of drift
                print(f"  ?     {url} (HTTP {e.code} to HEAD)")
            else:
                print(f"  DRIFT {url} (HTTP {e.code})")
                drift.append(f"link {url}")
        except urllib.error.URLError as e:
            unreachable.append(f"{url}: {e.reason}")

    print()
    if unreachable:
        print("unreachable:\n  " + "\n  ".join(unreachable))
    print("drift:", ", ".join(drift) if drift else "none")
    return 2 if unreachable else (1 if drift else 0)


if __name__ == "__main__":
    sys.exit(main())
