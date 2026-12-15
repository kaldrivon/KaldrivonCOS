# Chapter 14 — Canonical Observability Stack

**Learning objectives.** Describe what COS and COS Lite consist of; deploy COS Lite; offer its endpoints across
models; relate the connector to it; and know what to check when data does not arrive.

**Key terms:** COS, COS Lite, Prometheus, Mimir, Loki, Grafana, Alertmanager, Traefik, Catalogue, offer, cross-model
relation (CMR), Juju topology, Terraform module.

---

## 14.1 What is in it

COS Lite is a Juju model with six core charms: **Prometheus** (metrics store and rule evaluation), **Loki** (logs),
**Grafana** (dashboards), **Alertmanager** (alert routing and silencing), **Traefik** (ingress: one entry point for
users and for telemetry from other models) and **Catalogue** (a landing page listing the integrated applications).
COS (the scalable flavour) replaces the single Prometheus and Loki with Mimir and Loki coordinator/worker charms,
adds Tempo for traces, and stores data in object storage. The connector does not care which one it is related to.

## 14.2 Deploying COS Lite

Canonical's current tutorials deploy COS Lite with a Terraform module (the older way was the `cos-lite` bundle).
The lab script and `LAB-QUICKSTART.md` section 5 contain the exact module call:

```bash
juju add-model cos
terraform init && terraform apply -var="model=cos"
juju status -m cos --watch 5s          # wait for active/idle on all units
juju run -m cos grafana/leader get-admin-password
```

## 14.3 Offers and cross-model relations

COS lives in its own model; the connector in another. A **cross-model relation** needs an **offer** on the COS side:

```bash
juju offer cos.prometheus:metrics-endpoint prometheus-scrape
juju offer cos.grafana:grafana-dashboard grafana-dashboards
juju offer cos.loki:logging loki-logging

juju integrate kaldrivon-smo-observability-k8s admin/cos.prometheus-scrape
juju integrate kaldrivon-smo-observability-k8s admin/cos.grafana-dashboards
juju integrate kaldrivon-smo-observability-k8s admin/cos.loki-logging
```

What flows over each relation:

| Relation | From the connector | Result in COS |
|---|---|---|
| `metrics-endpoint` | scrape job `*:8080/metrics`, alert rules | Prometheus scrapes every unit; rules appear in Prometheus and alerts in Alertmanager |
| `grafana-dashboard` | the dashboard JSON | dashboards in a folder for the model |
| `logging` | Loki endpoint request | Pebble pushes the workload output to Loki |

COS adds **Juju topology** labels (`juju_model`, `juju_model_uuid`, `juju_application`, `juju_unit`) to metrics,
logs and alert expressions, so many applications in many models never mix.

## 14.4 Checking the chain

| Question | Where to look |
|---|---|
| Does Prometheus scrape the connector? | Grafana > Explore > Prometheus: `up{juju_application="kaldrivon-smo-observability-k8s"}` |
| Are the rules loaded? | Prometheus UI > Alerts (through Catalogue), or `ALERTS{juju_application=...}` |
| Do dashboards exist? | Grafana > Dashboards > folder of the `smo` model |
| Do logs arrive? | Grafana > Explore > Loki: `{juju_application="kaldrivon-smo-observability-k8s"}` |
| Is the relation there? | `juju status --relations -m smo` |

**Not yet captured:** real output of these checks. The development environment had no cluster; the lab run will
add `juju status` output and screenshots here.

## 14.5 Sizing

Canonical's sandbox minimum for COS Lite is about 4 CPU, 8 GB RAM and 40 GB disk. The connector adds about 60 MB of
memory (measured: 53 MB RSS) and a few hundred to a few thousand series per SMO, depending on PM.

## 14.6 Exercises

1. Remove the `logging` relation. Which dashboard panels go empty?
2. Why is the connector's scrape target `*:8080` and not a fixed address?
3. Find the Juju topology labels on one connector metric in Grafana Explore.

## 14.7 Sources

- COS components: https://documentation.ubuntu.com/observability/latest/reference/cos-components/
- What is COS: https://documentation.ubuntu.com/observability/latest/explanation/overview/what-is-cos/
