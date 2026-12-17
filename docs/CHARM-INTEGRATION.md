# Integrating with the charm

For developers of charms or systems that integrate with `kaldrivon-smo-observability-k8s`. Operator instructions
are in `charm/README.md`. The charm implements standard COS and TLS interfaces only; it defines no interface of its
own and provides no charm library.

## Endpoints and relation data

| Endpoint | Role | Interface | Library (commit in `charm/lib/SOURCES.txt`) | Optional |
|---|---|---|---|---|
| `metrics-endpoint` | provides | `prometheus_scrape` | `charms.prometheus_k8s.v0.prometheus_scrape` | yes |
| `grafana-dashboard` | provides | `grafana_dashboard` | `charms.grafana_k8s.v0.grafana_dashboard` | yes |
| `logging` | requires | `loki_push_api` | `charms.loki_k8s.v1.loki_push_api` (`LogForwarder`) | yes |
| `certificates` | requires (limit 1) | `tls-certificates` | `charms.tls_certificates_interface.v4.tls_certificates` | yes |
| `receive-ca-cert` | requires | `certificate_transfer` | none (read directly, v0 and v1 data) | yes |
| `smo-peers` | peers | `smo_observability_peers` | — | — |

### metrics-endpoint (`prometheus_scrape`)

- Scrape job: `*:8080`, path `/metrics`, every unit. Units in standby (`ha-mode=kubernetes-lease`) export only the
  connector's own health metrics, so series are never doubled.
- Alert rules: the rule group from `charm/src/prometheus_alert_rules/`, with Juju topology labels added by the
  library.
- Every metric carries `source` (the `source-id` option); Prometheus adds the Juju topology labels
  (`juju_model`, `juju_application`, `juju_unit`, …). Names, labels and meanings: `docs/METRICS-CATALOG.md`.
- Cardinality is bounded: `max-pm-series` (default 20 000) caps measurement series; dropped series are counted in
  `smo_pm_series_dropped`.

### grafana-dashboard (`grafana_dashboard`)

Dashboards from `charm/src/grafana_dashboards/` (plus 21 when `cross-domain-dashboard=true`). Panels use the
template variables `${prometheusds}` and `${lokids}`, which the Grafana charm maps to its Prometheus and Loki data
sources.

### logging (`loki_push_api`)

The charm uses `LogForwarder`: Pebble in the workload container pushes the connector's stdout (one JSON event per
line: `event`, `source`, plus event fields) to every Loki push endpoint in the relation. Needs Juju 3.4 or later.
If the Loki address is HTTPS with a private CA, the CA must come through `receive-ca-cert`.

### certificates (`tls-certificates`, v4)

The charm requests one certificate per unit (`Mode.UNIT`): common name = application name; DNS names = the pod's
FQDN and `<application>.<model>.svc.cluster.local`, plus the host of `callback-base-url` (DNS name or IP address).
The certificate and chain serve port 8443 (notifications, streams, VES). When the relation goes, the charm renders
the configuration without them and restarts the connector, which then no longer listens on port 8443.

### receive-ca-cert (`certificate_transfer`)

The charm accepts both versions of the interface: v1 (application data `certificates`, a JSON list of PEM strings;
the charm's leader sets `version: "1"` in its application data) and v0 (unit data `ca` and `chain`). All CAs are
written to `/etc/ssl/certs/kaldrivon-receive-ca.pem` in the workload container. They are used only for Pebble's log
forwarding; the connector's connections to the management system use their own trust (`trusted-ca` option or
`trust-producer-certificate`).

### smo-peers

Application data, written by the leader: `stream-target-secret` (random path segment of the streaming target) and
`producer-certificate` (the certificate confirmed with `trust-producer-certificate`: URL, SHA-256, PEM). Not an
interface for other charms.

## Data flow

```
management system --(HTTPS, read-only; optional notifications to :8443)--> connector (workload container)
connector :8080/metrics  <-- Prometheus scrape (metrics-endpoint)
connector stdout --Pebble--> Loki (logging)
charm --> Grafana dashboards (grafana-dashboard)
TLS provider --> certificate for :8443 (certificates);  CA provider --> trust for log pushes (receive-ca-cert)
```

## Compatibility

| Component | Tested |
|---|---|
| Juju | 3.6 (integration tests, lab); 3.4 is the minimum declared (`assumes`) |
| Kubernetes | MicroK8s (integration tests), Canonical Kubernetes (lab) |
| COS | `prometheus-k8s`, `grafana-k8s`, `loki-k8s` from track `2/stable` (integration tests); COS Lite from the `cos-lite` Terraform module (lab) |
| TLS | `self-signed-certificates` `1/stable` |

Using the connector's data from something other than COS: scrape `:8080/metrics` (Prometheus text format) and read
the JSON events from the container log. The connector has no API for writing.
