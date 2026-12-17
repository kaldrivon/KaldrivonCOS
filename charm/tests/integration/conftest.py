"""Integration test fixtures: a temporary Juju model on a real Kubernetes cloud (no mocks of Juju or Kubernetes).

Environment (prepare.sh writes it):
  CHARM_PATH       packed charm (default: the one *.charm file in charm/)
  CONNECTOR_IMAGE  OCI image for the connector-image resource, already available to the cluster
  MOCK_SMO_URL     https address of the synthetic test management system (tests/serve_mock_smo.py)
  MOCK_SMO_TOKEN   bearer token that test system accepts
  MOCK_SMO_CA      PEM of the CA that signed its certificate (to compare the fingerprint, as an operator would)
  COS_CHANNEL      channel of prometheus-k8s, grafana-k8s and loki-k8s (default 2/stable)
  SSC_CHANNEL      channel of self-signed-certificates (default 1/stable)
  KEEP_MODEL=1     keep the model after the run
"""

from __future__ import annotations

import os
import pathlib
from dataclasses import dataclass

import jubilant
import pytest

CHARM_ROOT = pathlib.Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Peer:
    """The synthetic test management system the connector reads from."""

    url: str
    token: str
    ca_pem: str


def _need(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        pytest.fail(f"{name} is not set: run charm/tests/integration/prepare.sh and source its env file")
    return value


@pytest.fixture(scope="session")
def charm() -> pathlib.Path:
    """The packed charm under test."""
    path = os.environ.get("CHARM_PATH")
    if not path:
        found = sorted(CHARM_ROOT.glob("*.charm"))
        assert len(found) == 1, f"expected one .charm in {CHARM_ROOT}, found {found}; or set CHARM_PATH"
        path = str(found[0])
    p = pathlib.Path(path).resolve()
    assert p.is_file(), f"{p} is not a file"
    return p


@pytest.fixture(scope="session")
def image() -> str:
    """The connector image (resource connector-image)."""
    return _need("CONNECTOR_IMAGE")


@pytest.fixture(scope="session")
def peer() -> Peer:
    """Address, token and CA of the synthetic test management system."""
    return Peer(_need("MOCK_SMO_URL"), _need("MOCK_SMO_TOKEN"), pathlib.Path(_need("MOCK_SMO_CA")).read_text())


@pytest.fixture(scope="session")
def cos_channel() -> str:
    """Channel of the COS charms."""
    return os.environ.get("COS_CHANNEL", "2/stable")


@pytest.fixture(scope="session")
def ssc_channel() -> str:
    """Channel of self-signed-certificates."""
    return os.environ.get("SSC_CHANNEL", "1/stable")


@pytest.fixture(scope="module")
def juju(request: pytest.FixtureRequest):
    """A temporary model; its debug log is printed when a test failed."""
    with jubilant.temp_model(keep=os.environ.get("KEEP_MODEL") == "1") as j:
        j.wait_timeout = 20 * 60
        yield j
        if request.session.testsfailed:
            print(j.debug_log(limit=2000), end="")
