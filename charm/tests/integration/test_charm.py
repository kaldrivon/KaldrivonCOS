"""Deploy the charm on a real Juju Kubernetes model and check it end to end with the COS charms.

The management system on the other side is the synthetic test peer from tests/serve_mock_smo.py (two alarms, three
network functions, one measurement file; all synthetic). Prometheus, Grafana, Loki and self-signed-certificates are
the real charms from Charmhub. The tests run in order and share one model.
"""

from __future__ import annotations

import base64
import json
import re
import socket
import ssl
import time
import urllib.parse
import urllib.request
from collections.abc import Callable
from pathlib import Path

import jubilant
import pytest
from conftest import Peer
from cryptography import x509
from cryptography.hazmat.primitives import hashes

APP = "smo-observability"
UNIT = f"{APP}/0"
CHARM_SRC = Path(__file__).resolve().parents[2] / "src"
RECEIVE_CA_PATH = "/etc/ssl/certs/kaldrivon-receive-ca.pem"
READY = re.compile(r"^\d+ interface\(s\) available$")


# ---------------------------------------------------------------------------------------------------------- helpers
def address(juju: jubilant.Juju, unit: str) -> str:
    """Pod address of a unit (reachable from the host on MicroK8s). Juju can report a unit active before it has
    published the address, so callers inside `eventually` read it again on every try."""
    app = unit.split("/")[0]
    addr = juju.status().apps[app].units[unit].address
    assert addr, f"{unit} has no address yet"
    return addr


def http_get(url: str, headers: dict[str, str] | None = None, timeout: float = 10) -> str:
    """GET over plain http inside the cluster network."""
    assert url.startswith("http://")
    req = urllib.request.Request(url, headers=headers or {})  # noqa: S310 - fixed http URL built by the test
    with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310
        return r.read().decode()


def eventually(check: Callable[[], object], what: str, timeout: float = 600, every: float = 10) -> object:
    """Call `check` until it returns a truthy value (exceptions count as not yet)."""
    deadline, last = time.monotonic() + timeout, None
    while time.monotonic() < deadline:
        try:
            value = check()
            if value:
                return value
        except Exception as e:  # noqa: BLE001 - the service may not answer yet
            last = e
        time.sleep(every)
    raise AssertionError(f"timed out waiting for {what} (last error: {last!r})")


def metrics(juju: jubilant.Juju) -> str:
    """The connector's /metrics text."""
    return http_get(f"http://{address(juju, UNIT)}:8080/metrics")


def metric_value(text: str, name: str) -> float:
    """Sum of all samples of one metric."""
    total = 0.0
    for line in text.splitlines():
        if line.startswith((name + "{", name + " ")):
            total += float(line.rsplit(" ", 1)[1])
    return total


def message(status: jubilant.Status) -> str:
    """The unit's workload status message."""
    return status.apps[APP].units[UNIT].workload_status.message


def wait_ready(juju: jubilant.Juju) -> None:
    """Active, leader, collecting, and nothing degraded."""
    juju.wait(lambda s: jubilant.all_active(s, APP) and bool(READY.match(message(s))), error=jubilant.any_error)


def fingerprint(pem: str) -> str:
    """SHA-256 fingerprint as an operator reads it from the management system (AA:BB:...)."""
    digest = x509.load_pem_x509_certificate(pem.encode()).fingerprint(hashes.SHA256())
    return ":".join(f"{b:02X}" for b in digest)


def tls_verifies(host: str, port: int, ca_pem: str, server_name: str) -> bool:
    """Whether the TLS server at host:port presents a certificate for server_name issued under ca_pem."""
    ctx = ssl.create_default_context(cadata=ca_pem)
    try:
        with (
            socket.create_connection((host, port), timeout=10) as sock,
            ctx.wrap_socket(sock, server_hostname=server_name),
        ):
            return True
    except OSError:  # ssl.SSLError included; also refused while the service restarts
        return False


def dashboard_titles() -> set[str]:
    """Titles of the dashboards the charm ships."""
    return {json.loads(p.read_text())["title"] for p in (CHARM_SRC / "grafana_dashboards").glob("*.json")}


def alert_names() -> set[str]:
    """Alert names of the charm's Prometheus rules."""
    text = "\n".join(p.read_text() for p in (CHARM_SRC / "prometheus_alert_rules").iterdir() if p.is_file())
    return set(re.findall(r"alert:\s*(\S+)", text))


# ---------------------------------------------------------------------------------------------------------- deploy
def test_deploy_blocks_until_configured(juju: jubilant.Juju, charm: Path, image: str):
    """Without an address the charm says what is missing; it never claims to be active."""
    juju.deploy(charm, APP, resources={"connector-image": image}, trust=True)
    status = juju.wait(lambda s: jubilant.all_blocked(s, APP), error=jubilant.any_error)
    assert "set smo-url" in message(status)


def test_active_after_address_secret_and_certificate(juju: jubilant.Juju, peer: Peer):
    """The operator path: address, token in a Juju secret, then confirm the system's certificate by fingerprint."""
    uri = juju.add_secret("smo-credentials", {"token": peer.token})
    juju.grant_secret("smo-credentials", APP)
    juju.config(APP, {"smo-url": peer.url, "credentials-secret": str(uri)})
    # TLS is verified and nothing is trusted by default: blocked until an operator confirms the certificate
    juju.wait(
        lambda s: jubilant.all_blocked(s, APP) and "certificate not trusted" in message(s), error=jubilant.any_error
    )

    shown = juju.run(UNIT, "trust-producer-certificate").results
    assert shown["sha256-fingerprint"] == fingerprint(peer.ca_pem)  # the CA the system sent, compared out of band
    done = juju.run(UNIT, "trust-producer-certificate", {"fingerprint": shown["sha256-fingerprint"]}).results
    assert done["result"].startswith("trusted")
    wait_ready(juju)

    def collected():
        text = metrics(juju)
        return text if metric_value(text, "smo_alarms_active") == 2 else None

    text = eventually(collected, "two synthetic alarms in /metrics")
    assert 'smo_managed_element_info{name="SYN-DU-1"' in str(text)


def test_actions_read_only_and_without_secrets(juju: jubilant.Juju, peer: Peer):
    """Diagnostic actions answer and never show the token."""
    for action in ("check-connectivity", "show-enabled-interfaces", "show-collection-statistics", "diagnostic-report"):
        results = juju.run(UNIT, action).results
        assert results
        assert peer.token not in json.dumps(results)


# ---------------------------------------------------------------------------------------------------------- COS
def test_prometheus_scrapes_metrics_and_loads_alert_rules(juju: jubilant.Juju, cos_channel: str):
    """metrics-endpoint: Prometheus scrapes the connector and receives its alert rules."""
    juju.deploy("prometheus-k8s", "prometheus", channel=cos_channel, trust=True)
    juju.integrate(f"{APP}:metrics-endpoint", "prometheus:metrics-endpoint")
    juju.wait(lambda s: jubilant.all_active(s, APP, "prometheus"), error=jubilant.any_error)
    query = urllib.parse.quote(f'smo_alarms_active{{juju_application="{APP}"}}')

    def api(path: str) -> dict:
        return json.loads(http_get(f"http://{address(juju, 'prometheus/0')}:9090/api/v1/{path}"))["data"]

    def scraped():
        return sum(float(r["value"][1]) for r in api(f"query?query={query}")["result"]) == 2

    def rules_loaded():
        return alert_names() <= {r["name"] for g in api("rules")["groups"] for r in g["rules"]}

    eventually(scraped, "the connector's alarms in Prometheus")
    eventually(rules_loaded, "the connector's alert rules in Prometheus", timeout=300)


def test_grafana_receives_dashboards(juju: jubilant.Juju, cos_channel: str):
    """grafana-dashboard: every shipped dashboard appears in Grafana."""
    juju.deploy("grafana-k8s", "grafana", channel=cos_channel, trust=True)
    juju.integrate(f"{APP}:grafana-dashboard", "grafana:grafana-dashboard")
    # grafana-k8s patches its own StatefulSet (resource limits) after it first reports active, which replaces its pod:
    # wait until it has been active and idle for a while, then give its API time to come up
    juju.wait(
        lambda s: jubilant.all_active(s, APP, "grafana") and jubilant.all_agents_idle(s, "grafana"),
        error=jubilant.any_error,
        successes=30,
    )
    password = eventually(
        lambda: juju.run("grafana/0", "get-admin-password").results["admin-password"],
        "Grafana's admin password",
        timeout=900,
    )
    auth = "Basic " + base64.b64encode(f"admin:{password}".encode()).decode()

    def present():
        url = f"http://{address(juju, 'grafana/0')}:3000/api/search?type=dash-db"
        titles = {d["title"] for d in json.loads(http_get(url, {"Authorization": auth}))}
        return dashboard_titles() <= titles

    eventually(present, "the charm's dashboards in Grafana")


def test_loki_receives_logs(juju: jubilant.Juju, cos_channel: str):
    """logging: Pebble forwards the connector's output to Loki."""
    juju.deploy("loki-k8s", "loki", channel=cos_channel, trust=True)
    juju.integrate(f"{APP}:logging", "loki:logging")
    juju.wait(lambda s: jubilant.all_active(s, APP, "loki"), error=jubilant.any_error)

    def logged():
        url = f"http://{address(juju, 'loki/0')}:3100/loki/api/v1/label/juju_application/values"
        return APP in json.loads(http_get(url))["data"]

    eventually(logged, "the connector's logs in Loki")


# ---------------------------------------------------------------------------------------------------------- TLS
def test_certificates_relation_serves_issued_certificate(juju: jubilant.Juju, ssc_channel: str):
    """certificates: the notification port serves the certificate issued by the TLS provider."""
    juju.deploy("self-signed-certificates", "ssc", channel=ssc_channel)
    juju.integrate(f"{APP}:certificates", "ssc:certificates")
    juju.wait(lambda s: jubilant.all_active(s, APP, "ssc"), error=jubilant.any_error)
    ca = juju.run("ssc/0", "get-ca-certificate").results["ca-certificate"]
    name = f"{APP}.{juju.model}.svc.cluster.local"
    eventually(lambda: tls_verifies(address(juju, UNIT), 8443, ca, name), "the issued certificate on port 8443")
    wait_ready(juju)


def test_receive_ca_cert_installs_ca_for_log_forwarding(juju: jubilant.Juju):
    """receive-ca-cert: the provider's CA is written where Pebble's log forwarding trusts it."""
    juju.integrate(f"{APP}:receive-ca-cert", "ssc:send-ca-cert")
    ca = juju.run("ssc/0", "get-ca-certificate").results["ca-certificate"].strip()

    def installed():
        return ca in juju.ssh(UNIT, "cat", RECEIVE_CA_PATH, container="connector")

    eventually(installed, "the CA in the workload container")
    wait_ready(juju)  # the charm restarts the workload once when log forwarding was already running


# ---------------------------------------------------------------------------------------------------------- lifecycle
def test_config_error_and_recovery(juju: jubilant.Juju, peer: Peer):
    """A wrong option blocks with the reason; fixing it restores collection."""
    juju.config(APP, {"smo-url": "http://not-https.example"})
    status = juju.wait(lambda s: jubilant.all_blocked(s, APP), error=jubilant.any_error)
    assert "smo-url must start with https://" in message(status)
    juju.config(APP, {"smo-url": peer.url})
    wait_ready(juju)


def test_workload_restart_reconciles(juju: jubilant.Juju):
    """After the service restarts, the connector reads the alarm list again and the unit returns to ready."""
    before = metric_value(metrics(juju), "smo_connector_uptime_seconds")
    juju.ssh(
        UNIT,
        "env",
        "PEBBLE_SOCKET=/charm/containers/connector/pebble.socket",
        "/charm/bin/pebble",
        "restart",
        "smo-observability",
    )

    def restarted():
        text = metrics(juju)
        return (
            metric_value(text, "smo_connector_uptime_seconds") < before and metric_value(text, "smo_alarms_active") == 2
        )

    eventually(restarted, "a restarted connector with the alarms read again")
    wait_ready(juju)


@pytest.mark.parametrize(
    ("endpoint", "remote"),
    [
        ("receive-ca-cert", "ssc:send-ca-cert"),
        ("certificates", "ssc:certificates"),
        ("logging", "loki:logging"),
        ("grafana-dashboard", "grafana:grafana-dashboard"),
        ("metrics-endpoint", "prometheus:metrics-endpoint"),
    ],
)
def test_relation_removal_keeps_the_unit_working(juju: jubilant.Juju, endpoint: str, remote: str):
    """Every optional relation can go away; the connector keeps collecting and the charm cleans up after it."""
    ca = juju.run("ssc/0", "get-ca-certificate").results["ca-certificate"] if endpoint == "certificates" else ""
    juju.remove_relation(f"{APP}:{endpoint}", remote)
    juju.wait(lambda s: not s.apps[APP].relations.get(endpoint), error=jubilant.any_error)
    wait_ready(juju)
    if endpoint == "receive-ca-cert":
        listing = juju.ssh(UNIT, "ls", "/etc/ssl/certs", container="connector")
        assert Path(RECEIVE_CA_PATH).name not in listing.split()
    if endpoint == "certificates":
        name = f"{APP}.{juju.model}.svc.cluster.local"
        eventually(lambda: not tls_verifies(address(juju, UNIT), 8443, ca, name), "the issued certificate withdrawn")
    assert metric_value(metrics(juju), "smo_alarms_active") == 2
