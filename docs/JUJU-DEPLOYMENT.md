# Juju deployment

Step-by-step lab: `LAB-QUICKSTART.md`. This page is the reference.

## Charm

| Item | Value |
|---|---|
| Name | `kaldrivon-smo-observability-k8s` |
| Base | ubuntu@24.04, amd64 |
| Workload container | `connector`, resource `connector-image` (OCI image from `containers/`) |
| Juju | ≥ 3.4 (Pebble log forwarding); 3.6 LTS recommended |
| Libraries (pinned commits in `charm/lib/SOURCES.txt`) | `prometheus_k8s.v0.prometheus_scrape` (LIBPATCH 67), `grafana_k8s.v0.grafana_dashboard` (54), `loki_k8s.v1.loki_push_api` (35), `tls_certificates_interface.v4.tls_certificates` (30) |

Install from Charmhub: `juju deploy kaldrivon-smo-observability-k8s --channel=latest/edge --trust`
(the image comes with it as the `connector-image` resource).

Build locally: `python3 charm/sync_assets.py && cd charm && charmcraft pack`.

Releases: pushing a tag `vX.Y.Z` (matching `pyproject.toml` and `containers/rockcraft.yaml`) runs
`.github/workflows/release.yaml`, which packs the rock and the charm on an Ubuntu 24.04 runner, uploads both to
Charmhub and releases them to `latest/edge`. Promote to stable by hand with `charmcraft release … --channel=latest/stable`.

## Relations

| Endpoint | Interface | Typical provider | What happens |
|---|---|---|---|
| `metrics-endpoint` (provides) | `prometheus_scrape` | `prometheus` (COS) | Prometheus scrapes `*:8080/metrics` on every unit; alert rules from `charm/src/prometheus_alert_rules` are forwarded |
| `grafana-dashboard` (provides) | `grafana_dashboard` | `grafana` (COS) | Dashboards 01–20 (and 21 when enabled) appear in Grafana |
| `logging` (requires) | `loki_push_api` | `loki` (COS) | Pebble forwards the connector's stdout (events, logs) to Loki |
| `certificates` (requires, optional) | `tls-certificates` | `self-signed-certificates`, Vault, … | Certificate for the HTTPS callback port |
| `smo-peers` (peer) | — | — | Reserved for coordination data |

Cross-model with COS (COS in model `cos`):

```bash
juju offer cos.prometheus:metrics-endpoint prometheus-scrape
juju offer cos.grafana:grafana-dashboard grafana-dashboards
juju offer cos.loki:logging loki-logging
juju integrate kaldrivon-smo-observability-k8s admin/cos.prometheus-scrape
juju integrate kaldrivon-smo-observability-k8s admin/cos.grafana-dashboards
juju integrate kaldrivon-smo-observability-k8s admin/cos.loki-logging
```

## Secrets

```bash
SECRET=$(juju add-secret smo-credentials token=<TOKEN> ves-password=<OPTIONAL>)
juju grant-secret smo-credentials kaldrivon-smo-observability-k8s
juju config kaldrivon-smo-observability-k8s credentials-secret=$SECRET
# rotation: juju update-secret smo-credentials token=<NEW>   (charm restarts the service)
```

OAuth 2.0 instead of a static token: put the client secret under the key `client-secret` and set
`juju config kaldrivon-smo-observability-k8s oauth2-token-url=https://<IDP>/oauth2/token oauth2-client-id=<ID> oauth2-scope="<SCOPES>"`.

TMF642 as the alarm source: `juju config kaldrivon-smo-observability-k8s tmf642-base=https://<HOST>/tmf-api/alarm/v4 fault-interface=tmf642-alarm-management`.

The charm writes the token to `/etc/smo-observability/secrets/token` (mode 0600, workload user) inside the
workload container; it never appears in `juju config`, the rendered configuration or logs.

## Configuration

`juju config kaldrivon-smo-observability-k8s` lists every option; mapping to the connector keys in `CONFIGURATION.md`.

## Actions (all read-only toward the producer)

`check-connectivity`, `discover-capabilities`, `show-enabled-interfaces`, `validate-config`,
`show-collection-statistics`, `show-subscription-status`, `reconcile-alarms`, `show-standards-coverage`,
`diagnostic-report`. Example: `juju run kaldrivon-smo-observability-k8s/0 diagnostic-report`.

## Status

| Status | Meaning |
|---|---|
| blocked | configuration or secret problem (message says which) |
| waiting | container not reachable / connector not answering yet |
| maintenance | service starting |
| active "N interface(s) available" | leader, collecting |
| active "degraded: …" | some interfaces unreachable / unauthorized |
| active "standby" | another unit is leader (`ha-mode=kubernetes-lease`) |

## Upgrade and rollback

```bash
juju refresh kaldrivon-smo-observability-k8s --path ./kaldrivon-smo-observability-k8s_amd64.charm --resource connector-image=<NEW_IMAGE>
juju refresh kaldrivon-smo-observability-k8s --path ./<PREVIOUS>.charm --resource connector-image=<PREVIOUS_IMAGE>   # rollback
```

The connector keeps no state that a new version must migrate (only the optional subscription record).

## Not verified

`charmcraft pack`, deployment and relations were not executed in the development environment (no Juju there);
the charm's logic is covered by `ops.testing` state tests. First real deployment: follow LAB-QUICKSTART and report
differences.
