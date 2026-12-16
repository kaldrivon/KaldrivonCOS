#!/usr/bin/env python3
"""Assemble the customer release pack in release/ and check it for internal information.

    python3 tools/make_release.py            refresh release/install.sh and release/LICENSE, check, build the zip
    python3 tools/make_release.py --check    only check (CI)

The pack is deliberately small and separate from docs/: USER-GUIDE.md and RELEASE-NOTES.md are written for
customers and edited by hand when a release is requested; install.sh and LICENSE are copied from the repository.
The zip goes to dist/ (not committed).
"""
from __future__ import annotations

import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REL = ROOT / "release"
FILES = ["USER-GUIDE.md", "RELEASE-NOTES.md", "install.sh", "LICENSE"]

# Nothing a customer cannot open or should not see: repository paths and links, internal records, test references.
FORBIDDEN = [
    (r"github\.com/kaldrivon", "link to the private repository"),
    (r"\bdocs/|\bdeployment/|\btests/|\btools/|\bsrc/", "repository path"),
    (r"[A-Z][A-Z-]+\.md\b(?<!USER-GUIDE\.md)(?<!RELEASE-NOTES\.md)", "repository document name"),
    (r"\bGAP-\d+|\bP\d{1,2}\b(?!\w)|\bL\d{2}\b|\bN\d{2}\b", "internal gap, proposal or test number"),
    (r"handbook|TEST-REPORT|evidence|IMPLEMENTATION_PROGRESS|DOCUMENTATION_PROGRESS|ROADMAP", "internal record"),
    (r"install-lab\.sh", "internal script name"),
    (r"\(verify\)|TODO|FIXME", "unfinished text"),
    (r"\b[0-9a-f]{7}\b(?=[^0-9a-f])", "commit id"),
]


def copy_assets() -> None:
    src = (ROOT / "deployment/lab/install-lab.sh").read_text()
    (REL / "install.sh").write_text(src.replace("install-lab.sh", "install.sh"))
    (REL / "install.sh").chmod(0o755)
    (REL / "LICENSE").write_text((ROOT / "LICENSE").read_text())


def check() -> list[str]:
    errs = []
    for name in FILES:
        f = REL / name
        if not f.exists():
            errs.append(f"{name}: missing")
            continue
        if name == "LICENSE":
            continue
        for n, line in enumerate(f.read_text().splitlines(), 1):
            if name == "install.sh" and "observability-stack//terraform" in line:
                continue                                  # Canonical's public COS module, not ours
            for rx, why in FORBIDDEN:
                if name == "install.sh" and why == "commit id":
                    continue                              # hex in shell is not a commit id
                if re.search(rx, line):
                    errs.append(f"{name}:{n}: {why}: {line.strip()[:100]}")
    src = (ROOT / "deployment/lab/install-lab.sh").read_text().replace("install-lab.sh", "install.sh")
    if (REL / "install.sh").exists() and (REL / "install.sh").read_text() != src:
        errs.append("install.sh: differs from deployment/lab/install-lab.sh (run tools/make_release.py)")
    return errs


def main() -> int:
    only_check = "--check" in sys.argv
    if not only_check:
        copy_assets()
    errs = check()
    for e in errs:
        print(e)
    print(f"release pack: {len(FILES)} files, {len(errs)} problems")
    if errs or only_check:
        return 1 if errs else 0
    out = ROOT / "dist"
    out.mkdir(exist_ok=True)
    z = out / "kaldrivon-smo-observability-0.1.0.zip"
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
        for name in FILES:
            info = zipfile.ZipInfo(f"kaldrivon-smo-observability/{name}")
            info.external_attr = (0o755 if name.endswith(".sh") else 0o644) << 16
            zf.writestr(info, (REL / name).read_bytes(), zipfile.ZIP_DEFLATED)
    print(f"wrote {z.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
