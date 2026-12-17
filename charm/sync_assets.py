#!/usr/bin/env python3
"""Copy dashboards and alert rules from the repository into the charm (run before `charmcraft pack`; CI checks it)."""
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHARM = ROOT / "charm" / "src"
PLAN = {CHARM / "grafana_dashboards": [p for p in (ROOT / "dashboards").glob("*.json") if not p.name.startswith("21-")],
        CHARM / "grafana_dashboards_optional": list((ROOT / "dashboards").glob("21-*.json")),
        CHARM / "prometheus_alert_rules": list((ROOT / "alert-rules").glob("*.rules"))}


def main(check: bool) -> int:
    stale = []
    for dest, files in PLAN.items():
        dest.mkdir(parents=True, exist_ok=True)
        want = {f.name for f in files}
        for old in dest.iterdir():
            if old.name not in want:
                stale.append(str(old)) if check else old.unlink()
        for f in files:
            t = dest / f.name
            if not t.exists() or t.read_bytes() != f.read_bytes():
                stale.append(str(t)) if check else shutil.copyfile(f, t)
    if check and stale:
        print("charm assets out of date:", *stale, sep="\n  ")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main("--check" in sys.argv))
