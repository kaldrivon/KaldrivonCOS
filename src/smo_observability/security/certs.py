"""Certificate expiry of the files the connector uses (client certificate, server certificate)."""
from __future__ import annotations

import ssl
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional


def not_after(pem_file: Optional[Path]) -> Optional[float]:
    """Expiry of the first certificate in a PEM file as a Unix timestamp, or None."""
    if not pem_file or not Path(pem_file).exists():
        return None
    try:
        info = ssl._ssl._test_decode_cert(str(pem_file))  # stdlib helper, no extra dependency
    except Exception:  # noqa: BLE001 - unreadable certificate: no metric
        return None
    na = info.get("notAfter")
    if not na:
        return None
    return datetime.strptime(na, "%b %d %H:%M:%S %Y %Z").replace(tzinfo=timezone.utc).timestamp()
