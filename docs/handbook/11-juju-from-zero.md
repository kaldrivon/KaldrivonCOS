# Chapter 11 — Juju from zero

**Learning objectives.** Explain Juju's vocabulary; deploy, configure, relate and inspect applications; use offers
across models, secrets and actions; and read `juju status` like an operator.

**Key terms:** controller, cloud, model, application, unit, leader, charm, revision, channel, config, relation
(integration), endpoint, offer, cross-model relation, secret, action, status, debug-log.

---

## 11.1 Vocabulary

| Term | Meaning | Here |
|---|---|---|
| cloud | where Juju can create things | `ck8s` (the Kubernetes cluster) |
| controller | Juju's own management service | `lab` |
| model | a workspace (a Kubernetes namespace on K8s) | `cos`, `smo` |
| application | a deployed charm with its configuration | `kaldrivon-smo-observability-k8s` |
| unit | one instance (one pod) | `kaldrivon-smo-observability-k8s/0` |
| relation | a connection between two application endpoints | connector `metrics-endpoint` to COS Prometheus |
| offer | an endpoint published for other models | `admin/cos.prometheus-scrape` |

## 11.2 The ten commands you will use daily

```bash
juju add-model smo
juju deploy kaldrivon-smo-observability-k8s --channel=latest/edge --trust
juju config kaldrivon-smo-observability-k8s smo-url=https://smo.example:8770 source-id=minismo-lab
juju add-secret smo-credentials token=<TOKEN>
juju grant-secret smo-credentials kaldrivon-smo-observability-k8s
juju integrate kaldrivon-smo-observability-k8s admin/cos.prometheus-scrape
juju status --relations --watch 5s
juju run kaldrivon-smo-observability-k8s/leader trust-producer-certificate
juju debug-log --include kaldrivon-smo-observability-k8s --replay | tail -50
juju refresh kaldrivon-smo-observability-k8s --channel=latest/edge
```

## 11.3 Reading `juju status`

The columns that matter: application **Status** and **Message**, unit **Workload** and **Agent** state. The
connector's messages:

| Status / message | Meaning | Next step |
|---|---|---|
| blocked, `set smo-url ...` | no address configured | `juju config ... smo-url=` |
| blocked, `set credentials-secret ...` / `not found or not granted` | secret missing | add, grant, configure the secret |
| blocked, `... must start with https://` | plain HTTP refused | fix the URL |
| waiting, `connector not answering yet` | starting | wait a minute |
| active, `certificate not trusted: run the trust-producer-certificate action` | TLS fails, nothing trusted yet | run the action (chapter 21) |
| active, `degraded: <interfaces>` | some interfaces unreachable or unauthorized | `juju run .../0 check-connectivity` |
| active, `N interface(s) available` | working | |
| active, `standby` | another unit is leader (HA mode) | normal |

## 11.4 Configuration, secrets, actions

`juju config <app>` lists every option with its description. Secrets are created once, granted to the application,
then referenced by URI in a config option; rotation is `juju update-secret`. Actions run on a unit and return
results; `<app>/leader` targets whichever unit is leader.

## 11.5 Models and offers

Keep COS and the connector in different models: they have different lifecycles, and one COS can serve many models.
An offer publishes an endpoint; `juju integrate <app> <owner>/<model>.<offer>` consumes it. `juju offers -m cos`
lists them, `juju remove-relation` undoes a relation.

## 11.6 Upgrades and rollback

```bash
juju refresh kaldrivon-smo-observability-k8s --channel=latest/edge     # newest revision in the channel
juju refresh kaldrivon-smo-observability-k8s --revision=3              # back to a known revision
```

The charm refreshes its code and the image resource together. The connector keeps no state a new version must
migrate.

**Not yet captured:** real `juju status` output from the lab, to be added after the first run.

## 11.7 Exercises

1. Deploy the connector without a secret. Which status do you see? Then fix it.
2. Find in `juju debug-log` the line where the charm restarted the service after a config change.
3. Remove and re-add the Grafana relation. What happens to the dashboards?

## 11.8 Sources

- Juju documentation: https://canonical.com/juju/docs
