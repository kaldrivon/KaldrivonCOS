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

COS lives in its own model; the connector in another. A **cross-model relation** needs an **offer** on the COS side.
The lab script creates these offers if they are missing and then finds them by interface
(`juju find-offers --interface prometheus_scrape`, and so on), because offer names differ between COS versions:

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

In the user's lab (2026-12-16) the connector's model showed the three consumed offers as active:

```text
SAAS                Status  Store  URL
grafana-dashboards  active  lab    admin/cos.grafana-dashboards
loki-logging        active  lab    admin/cos.loki-logging
prometheus-scrape   active  lab    admin/cos.prometheus-scrape
```

`active` here only says the offer is usable. It does not prove data flows: the Loki offer was `active` the whole
morning while no log line arrived (14.5). Check each row of the table above, not only `juju status`.

## 14.5 HTTPS for the COS web pages, and what it changes

COS Lite's Terraform module with `internal_tls = true` encrypts traffic *between* the COS charms. The addresses your
browser uses go through Traefik, which needs its own certificate. The lab gives it one from COS's own CA charm
(`ca`, a `self-signed-certificates` application):

```bash
juju integrate -m cos traefik:certificates ca:certificates
juju run -m cos ca/0 get-ca-certificate        # the CA to trust on your laptop
```

On Windows the lab script's hint imports that CA into the current user's trusted roots
(`Import-Certificate ... -CertStoreLocation Cert:\CurrentUser\Root`); after that Grafana opened at
`https://10.97.0.240/cos-grafana` with no browser warning (lab, revision 8).

The side effect: COS hands out the *same* Traefik addresses to charms over relations. Loki's push address became
`https://10.97.0.240/cos-loki-0/loki/api/v1/push`, signed by that private CA, and every client pushing logs must trust
it too. The connector's Pebble did not, so logs stopped (chapter 17). Charms receive a CA through the
`certificate_transfer` interface:

```bash
juju offer cos.ca:send-ca-cert cos-ca
juju integrate kaldrivon-smo-observability-k8s:receive-ca-cert admin/cos.cos-ca
```

Rule of thumb: whenever you turn on TLS for COS's ingress, give every log-pushing charm the CA in the same change.
Prometheus scraping is unaffected because Prometheus pulls; Grafana reading dashboards is unaffected because the
dashboards travel as relation data.

## 14.6 Sizing

Canonical's sandbox minimum for COS Lite is about 4 CPU, 8 GB RAM and 40 GB disk. The connector adds about 60 MB of
memory (measured: 53 MB RSS) and a few hundred to a few thousand series per SMO, depending on PM.

## 14.7 Exercises

1. Remove the `logging` relation. Which dashboard panels go empty?
2. Why is the connector's scrape target `*:8080` and not a fixed address?
3. Find the Juju topology labels on one connector metric in Grafana Explore.

## 14.8 Sources

- COS components: https://documentation.ubuntu.com/observability/latest/reference/cos-components/
- What is COS: https://documentation.ubuntu.com/observability/latest/explanation/overview/what-is-cos/
