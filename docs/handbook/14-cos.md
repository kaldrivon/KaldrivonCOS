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

**Terraform in plain English.** Terraform (from HashiCorp) is an *infrastructure as code* tool. You write down
what should exist, in files ending in `.tf`, and Terraform makes it so. The words you meet:

- **Provider**: the plug-in that lets Terraform talk to one system. Here it is the Juju provider (`juju/juju`), so
  "create an application" becomes the same Juju calls you would make by hand.
- **Module**: a ready-made, reusable description. Canonical publishes COS Lite as a module in its
  `observability-stack` repository: one module call deploys Prometheus, Grafana, Loki, Alertmanager, Traefik and
  Catalogue and relates them.
- **Variables**: the inputs, here the model name and its owner.
- **`terraform init`** downloads the provider and the module; **`terraform plan`** shows what would change;
  **`terraform apply`** makes the changes; **`terraform destroy`** removes what Terraform created.
- **State**: Terraform keeps a record of what it created (`terraform.tfstate` next to the `.tf` file). On the next
  run it compares the description, the state and what really exists, and changes only the difference. That is why
  running the lab script twice is safe, and why the state file must not be deleted.

Why not just `juju deploy` everything? A bundle or a list of commands describes *how* to build COS once; a Terraform
description says *what* COS should look like and can be re-applied to repair or upgrade it. Juju still runs
everything; Terraform only decides which Juju calls to make. The connector itself is a single charm, so the lab
script deploys it with plain `juju deploy`.

The lab script writes this file to `~/cos/main.tf`:

```hcl
terraform {
  required_providers { juju = { source = "juju/juju" } }
}
variable "model" { type = string }
variable "owner" { type = string }
data "juju_model" "model" {          # the existing model, looked up by name and owner
  name  = var.model
  owner = var.owner                  # the Juju provider 2.x needs both
}
module "cos-lite" {
  source       = "git::https://github.com/canonical/observability-stack//terraform/cos-lite"
  model        = { uuid = data.juju_model.model.uuid }
  risk         = "edge"
  internal_tls = true
}
```

and runs it like this (the model exists first; Terraform deploys into it):

```bash
juju add-model cos
cd ~/cos && terraform init && terraform apply -var="model=cos" -var="owner=admin"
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
