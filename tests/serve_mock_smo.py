"""Serve the test mock producer (tests/mock_producer.py) over HTTPS, for the charm's integration tests and tutorial.

ALL DATA IS SYNTHETIC: three network functions with coordinates, two active alarms and a TS 32.435 measurement file
from tests/fixtures. It is a test peer written from the 3GPP and TM Forum resource shapes, not a product, and its
results are never interoperability evidence.

    python3 tests/serve_mock_smo.py --cert chain.pem --key key.pem --url https://192.0.2.10:9443 [--token T]

The certificate file should hold the server certificate followed by its CA, so a client can trust the CA it is
sent (as the charm's trust-producer-certificate action does). Needs the connector's dependencies (requirements.lock).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from urllib.parse import urlsplit

import uvicorn

sys.path.insert(0, str(Path(__file__).parent))
from mock_producer import FIXTURES, MockProducer  # noqa: E402


def build(token: str) -> MockProducer:
    p = MockProducer(token=token)
    p.add_nf("SubNetwork=Synthetic,ManagedElement=SYN-DU-1", "SYN-DU-1", "O-DU", lat=43.65, lon=-79.38)
    p.add_nf("SubNetwork=Synthetic,ManagedElement=SYN-CU-1", "SYN-CU-1", "O-CU-CP", lat=45.50, lon=-73.57)
    p.add_nf("SubNetwork=Synthetic,ManagedElement=SYN-RU-1", "SYN-RU-1", "O-RU", op="disable", lat=49.28, lon=-123.12)
    p.raise_alarm("SubNetwork=Synthetic,ManagedElement=SYN-DU-1", "MAJOR", "Link down (synthetic)")
    p.raise_alarm("SubNetwork=Synthetic,ManagedElement=SYN-RU-1", "CRITICAL", "Power loss (synthetic)")
    pm = FIXTURES / "pm_measTypes_list.xml"
    if pm.is_file():
        p.add_file("A20261216.1200-0500-1215-0500_SYN-DU-1.xml", pm.read_bytes())
    return p


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--url", required=True, help="https address the connector uses, e.g. https://192.0.2.10:9443")
    ap.add_argument("--cert", required=True, help="PEM: server certificate, then its CA")
    ap.add_argument("--key", required=True, help="PEM private key of the server certificate")
    ap.add_argument("--token", default="synthetic-test-token", help="bearer token the mock accepts (test only)")
    ap.add_argument("--bind", default="0.0.0.0", help="address to listen on")  # noqa: S104 - a test server
    a = ap.parse_args()
    port = urlsplit(a.url).port or 443
    app = build(a.token).app(base_url=a.url.rstrip("/"))
    uvicorn.run(app, host=a.bind, port=port, ssl_certfile=a.cert, ssl_keyfile=a.key, log_level="warning")


if __name__ == "__main__":
    main()
