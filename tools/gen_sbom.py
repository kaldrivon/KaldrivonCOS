#!/usr/bin/env python3
"""Write a CycloneDX 1.5 JSON SBOM of the connector's runtime dependencies (sbom/smo-observability.cdx.json).

Components come from requirements.lock (exact versions and sha256 hashes); licence fields from the installed
distributions' metadata when available. Standard library only. `--check` verifies the file matches the lock.
"""
import json
import re
import sys
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOCK = ROOT / "requirements.lock"
OUT = ROOT / "sbom" / "smo-observability.cdx.json"


def pins():
    cur = None
    for line in LOCK.read_text().splitlines():
        if line.startswith("#") or not line.strip():
            continue
        m = re.match(r"^([A-Za-z0-9_.-]+)==([^\s\\]+)", line)
        if m:
            cur = {"name": m.group(1), "version": m.group(2), "hashes": []}
            yield_list.append(cur)
        elif cur and "--hash=sha256:" in line:
            cur["hashes"].append(line.split("--hash=sha256:")[1].split()[0])


def licence(name: str):
    try:
        md = metadata.metadata(name)
    except metadata.PackageNotFoundError:
        return None
    expr = md.get("License-Expression")
    if expr:
        return [{"expression": expr}]
    lic = md.get("License")
    if lic and len(lic) < 80:
        return [{"license": {"name": lic}}]
    cls = [c.split("::")[-1].strip() for c in md.get_all("Classifier") or [] if c.startswith("License ::")]
    return [{"license": {"name": c}} for c in cls] or None


def build() -> dict:
    global yield_list
    yield_list = []
    pins()
    from smo_observability import __version__ as v  # noqa: E402
    comps = []
    for p in yield_list:
        c = {"type": "library", "bom-ref": f"pkg:pypi/{p['name'].lower()}@{p['version']}", "name": p["name"],
             "version": p["version"], "purl": f"pkg:pypi/{p['name'].lower()}@{p['version']}",
             "hashes": [{"alg": "SHA-256", "content": h} for h in p["hashes"]]}
        lic = licence(p["name"])
        if lic:
            c["licenses"] = lic
        comps.append(c)
    return {"bomFormat": "CycloneDX", "specVersion": "1.5", "version": 1,
            "metadata": {"component": {"type": "application", "bom-ref": f"pkg:generic/smo-observability@{v}",
                                       "name": "smo-observability", "version": v,
                                       "supplier": {"name": "Kaldrivon"}, "licenses": [{"license": {"id": "Apache-2.0"}}]}},
            "components": comps,
            "dependencies": [{"ref": f"pkg:generic/smo-observability@{v}", "dependsOn": [c["bom-ref"] for c in comps]}]}


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT / "src"))
    text = json.dumps(build(), indent=2) + "\n"
    if "--check" in sys.argv:
        ok = OUT.exists() and json.loads(OUT.read_text())["components"] == json.loads(text)["components"]
        print("SBOM up to date" if ok else "sbom/smo-observability.cdx.json is out of date")
        sys.exit(0 if ok else 1)
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(text)
    print("wrote", OUT, len(json.loads(text)["components"]), "components")
