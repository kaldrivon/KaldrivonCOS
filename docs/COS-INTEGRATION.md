# COS integration

| Signal | Path | COS component | Retention |
|---|---|---|---|
| Metrics | Prometheus scrapes `:8080/metrics` (job from the `metrics-endpoint` relation) | Prometheus | Prometheus retention setting of COS |
| Alert rules | `charm/src/prometheus_alert_rules/` → relation data → Prometheus | Prometheus → Alertmanager | — |
| Events and logs | JSON lines on stdout → Pebble log forwarding (Juju ≥ 3.4) → Loki push API | Loki | Loki retention setting of COS |
| Dashboards | `charm/src/grafana_dashboards/` → relation data → Grafana provisioning | Grafana | until the relation is removed |

COS adds Juju topology labels (`juju_model`, `juju_application`, `juju_unit`, …) to everything; the connector's
own labels stay small (`source`, `severity`, `interface`, `nf`, `measurement`, `object`).

Without Juju (plain Kubernetes): point a Prometheus at `smo-observability-metrics:8080`, collect container logs
with your log agent into Loki, and import `dashboards/*.json` (set the `prometheusds` / `lokids` variables).

Not used in 0.1.0: `prometheus_remote_write`, OpenTelemetry Collector, tracing. See ROADMAP.
