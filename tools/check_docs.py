#!/usr/bin/env python3
"""Check documentation references against the implementation (run in CI).

Checks in docs/**/*.md and README.md:
  * `smo_*` metric names exist in the exporter;
  * repository paths written in backticks (src/…, charm/…, dashboards/…, docs/…, …) exist;
  * charm option names written as `[option]` in CONFIGURATION.md exist in charmcraft.yaml;
  * Juju action names listed in an "## Actions" section exist in charmcraft.yaml;
  * relative Markdown links point to files that exist;
  * every runbook anchor used by the alert rules exists in TROUBLESHOOTING.md.
"""
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
EXPORTER = (ROOT / "src/smo_observability/metrics/exporter.py").read_text()
METRICS = set(re.findall(r'"(smo_[a-z_]+)"', EXPORTER))
CHARM = yaml.safe_load((ROOT / "charm/charmcraft.yaml").read_text())
OPTIONS = set(CHARM["config"]["options"])
ACTIONS = set(CHARM["actions"])
PATH_RX = re.compile(r"`((?:src|charm|dashboards|alert-rules|deployment|containers|tests|tools|docs)/[A-Za-z0-9_./-]+)`")
SUFFIX = ("_total", "_bucket", "_sum", "_count", "_info")


def metric_ok(m: str) -> bool:
    return (m in METRICS or any(m.endswith(s) and m[: -len(s)] in METRICS for s in SUFFIX)
            or any(x.startswith(m + "_") for x in METRICS))   # a prefix used to filter, e.g. grep ^smo_stream


def main() -> int:
    errs = []
    docs = [p for p in [ROOT / "README.md", ROOT / "CONTRIBUTING.md", *sorted((ROOT / "charm").glob("*.md")),
                        *sorted((ROOT / "docs").rglob("*.md"))] if p.exists()]
    for f in docs:
        t = f.read_text()
        rel = f.relative_to(ROOT)
        for m in set(re.findall(r"\b(smo_[a-z_]+[a-z])\b", t)):
            if not metric_ok(m) and not m.startswith(("smo_observability", "smo_peers", "smo_observability_peers")):
                errs.append(f"{rel}: unknown metric {m}")
        for p in set(PATH_RX.findall(t)):
            clean = p.rstrip(".,)")
            if "<" in clean or "*" in clean:
                continue
            if not (ROOT / clean).exists():
                errs.append(f"{rel}: path {clean} does not exist")
    conf = (ROOT / "docs/CONFIGURATION.md").read_text()
    for opt in re.findall(r"\[([a-z0-9-]+)\]", conf):
        if opt not in OPTIONS:
            errs.append(f"docs/CONFIGURATION.md: charm option [{opt}] not in charmcraft.yaml")
    for f in docs:
        if "## Actions" not in (text := f.read_text()):
            continue
        sect = text.split("## Actions", 1)[1].split("\n## ", 1)[0]
        for a in re.findall(r"^\s*[-|] `([a-z]+(?:-[a-z]+)+)`", sect, re.M):
            if a not in ACTIONS:
                errs.append(f"{f.relative_to(ROOT)}: action {a} not in charmcraft.yaml")
    for f in docs:
        for target in re.findall(r"\]\((?!https?:|mailto:|#)([^)#\s]+)", f.read_text()):
            if not (f.parent / target).exists():
                errs.append(f"{f.relative_to(ROOT)}: link to missing {target}")
    trouble = (ROOT / "docs/TROUBLESHOOTING.md").read_text()
    anchors = {re.sub(r"[^a-z0-9 -]", "", h.lower()).strip().replace(" ", "-") for h in re.findall(r"^## (.+)$", trouble, re.M)}
    for rules in (ROOT / "alert-rules").glob("*.rules"):
        text = rules.read_text()
        for a in re.findall(r"TROUBLESHOOTING\.md#([a-z0-9-]+)", text):
            if a not in anchors:
                errs.append(f"{rules.name}: runbook anchor #{a} missing in TROUBLESHOOTING.md")
        for name in re.findall(r"alert: ([A-Za-z]+)", text):         # every alert has a runbook entry
            if name not in trouble:
                errs.append(f"{rules.name}: alert {name} not described in TROUBLESHOOTING.md")
        if "github.com" in text or "docs/" in text:                   # shipped to users: no repository links
            errs.append(f"{rules.name}: links into the repository; put the operator hint in the description")
    print(f"{len(docs)} documents checked, {len(errs)} problems")
    for e in errs:
        print("  " + e)
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
