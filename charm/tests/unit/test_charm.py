"""Charm state-transition tests (ops.testing). The workload is simulated; no Juju or Kubernetes needed."""
import sys
from pathlib import Path

import ops
import yaml
from ops import testing

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "lib")]
from charm import CONF, SECRETS, SmoObservabilityCharm  # noqa: E402


def ctx():
    return testing.Context(SmoObservabilityCharm, charm_root=ROOT)


def container(tmp_path, **kw):
    return testing.Container("connector", can_connect=True,
                             mounts={"etc": testing.Mount(location="/etc/smo-observability", source=tmp_path)},
                             execs={testing.Exec(["smo-observability", "--version"], stdout="0.1.0\n")}, **kw)


def secret():
    return testing.Secret(tracked_content={"token": "t0ken-value"}, owner=None)


def test_blocked_without_endpoint(tmp_path):
    out = ctx().run(ctx().on.config_changed(), testing.State(containers={container(tmp_path)}))
    assert isinstance(out.unit_status, ops.BlockedStatus)


def test_blocked_without_secret(tmp_path):
    st = testing.State(containers={container(tmp_path)}, config={"mns-root": "https://smo:8770/3GPPManagement"})
    out = ctx().run(ctx().on.config_changed(), st)
    assert out.unit_status == ops.BlockedStatus("set credentials-secret (a Juju secret with key `token`)")


def test_rejects_plain_http(tmp_path):
    st = testing.State(containers={container(tmp_path)}, config={"mns-root": "http://smo/3GPPManagement"})
    out = ctx().run(ctx().on.config_changed(), st)
    assert "https" in out.unit_status.message


def test_renders_config_pushes_token_and_layer(tmp_path):
    s = secret()
    con = container(tmp_path)
    st = testing.State(leader=True, containers={con}, secrets={s},
                       config={"mns-root": "https://smo:8770/3GPPManagement", "credentials-secret": s.id,
                               "tmf639-base": "https://smo:8770/tmf-api/resourceInventoryManagement/v4",
                               "inventory-dns": "ManagedElement=A; ManagedElement=B", "source-id": "lab",
                               "pm-rewrite-file-hosts": "10.0.0.5", "pm-allowed-file-hosts": "192.0.2.2",
                               "inventory-container-dns": "SubNetwork=Lab; SubNetwork=East", "trusted-ca": "-----BEGIN CERTIFICATE-----\nX\n-----END CERTIFICATE-----"})
    c = ctx()
    out = c.run(c.on.pebble_ready(con), st)
    cfg = yaml.safe_load((tmp_path / "config.yaml").read_text())
    assert cfg["source"]["id"] == "lab" and cfg["source"]["token_file"] == f"{SECRETS}/token"
    assert cfg["inventory"]["dns"] == ["ManagedElement=A", "ManagedElement=B"]
    assert cfg["pm_files"]["rewrite_file_hosts"] == ["10.0.0.5"]
    assert cfg["pm_files"]["allowed_file_hosts"] == ["192.0.2.2"]
    assert cfg["inventory"]["container_dns"] == ["SubNetwork=Lab", "SubNetwork=East"]
    assert cfg["source"]["ca_file"].endswith("trusted-ca.pem")
    assert (tmp_path / "secrets" / "token").read_text() == "t0ken-value"
    from smo_observability.configuration.settings import Settings       # the connector accepts what the charm renders
    Settings.model_validate(cfg)
    assert "t0ken-value" not in (tmp_path / "config.yaml").read_text()        # never in the config file
    layer = out.get_container("connector").layers["smo-observability"]
    svc = layer.services["smo-observability"]
    assert svc.command == f"smo-observability run --config {CONF}"
    assert svc.user_id == 584792
    assert set(layer.checks) == {"alive", "ready"}
    assert out.opened_ports == {testing.TCPPort(8080), testing.TCPPort(8443)}


def test_subscription_needs_tls(tmp_path):
    s = secret()
    st = testing.State(containers={container(tmp_path)}, secrets={s},
                       config={"mns-root": "https://smo/3GPPManagement", "credentials-secret": s.id,
                               "fault-subscribe": True, "callback-base-url": "https://conn.example:30443"})
    out = ctx().run(ctx().on.config_changed(), st)
    assert out.unit_status == ops.BlockedStatus("fault-subscribe needs TLS: integrate with a tls-certificates provider")


def test_show_enabled_interfaces_action(tmp_path):
    st = testing.State(containers={container(tmp_path)}, config={"mns-root": "https://smo/3GPPManagement", "ves-enabled": True})
    c = ctx()
    c.run(c.on.action("show-enabled-interfaces"), st)
    assert c.action_results["ves"] == "True" and c.action_results["tmf639"] == "False"


def test_oauth2_and_tmf642_render(tmp_path):
    s = testing.Secret(tracked_content={"client-secret": "cs-value"}, owner=None)
    con = container(tmp_path)
    st = testing.State(leader=True, containers={con}, secrets={s},
                       config={"tmf642-base": "https://nms:9443/tmf-api/alarm/v4", "fault-interface": "tmf642-alarm-management",
                               "oauth2-token-url": "https://idp:8443/oauth2/token", "oauth2-client-id": "cos",
                               "oauth2-scope": "alarm.read", "credentials-secret": s.id})
    c = ctx()
    c.run(c.on.pebble_ready(con), st)
    cfg = yaml.safe_load((tmp_path / "config.yaml").read_text())
    assert cfg["fault"]["interface"] == "tmf642-alarm-management"
    assert cfg["source"]["oauth2"]["client_secret_file"].endswith("client-secret") and "token_file" not in cfg["source"]
    assert (tmp_path / "secrets" / "client-secret").read_text() == "cs-value"
    from smo_observability.configuration.settings import Settings
    Settings.model_validate(cfg)


def test_tmf642_interface_needs_base(tmp_path):
    st = testing.State(containers={container(tmp_path)}, config={"mns-root": "https://smo/3GPPManagement",
                                                                 "fault-interface": "tmf642-alarm-management"})
    out = ctx().run(ctx().on.config_changed(), st)
    assert out.unit_status == ops.BlockedStatus("fault-interface tmf642-alarm-management needs tmf642-base")
