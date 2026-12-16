# Chapter 12 — Developing a Juju charm

**Learning objectives.** Explain what a Kubernetes charm is and how it differs from a Helm chart; read
`charmcraft.yaml`; follow the charm's event handling and reconcile pattern; use relations with COS libraries,
Juju secrets, actions and the peer relation; test a charm with `ops.testing`; and pack and publish it.

**Key terms:** charm, sidecar, workload container, charm container, `ops` framework, event, observer, reconcile,
config option, action, relation, interface, charm library, peer relation, application data bag, Juju secret,
status (active, blocked, waiting, maintenance), resource, revision, channel.

---

## 12.1 What a charm is

A Helm chart describes what to install. A **charm** is a program that keeps running next to the application and
*operates* it: it reacts to configuration changes, to other applications joining or leaving, to certificates being
renewed, to an operator running an action. On Kubernetes, Juju runs each unit of an application as one pod with at
least two containers:

| Container | Runs | In this project |
|---|---|---|
| charm container | the charm's Python code (`charm/src/charm.py`) | renders configuration, manages files and the service |
| workload container | the application, under Pebble (chapter 13) | the connector, from the `connector-image` resource (the rock) |

The charm never runs inside the workload; it talks to Pebble in the workload container over a socket.

## 12.2 The project file

`charm/charmcraft.yaml` describes everything Juju and Charmhub need:

| Section | Here |
|---|---|
| `name`, `summary`, `description`, `links` | `kaldrivon-smo-observability-k8s` |
| `base`, `platforms` | `ubuntu@24.04`, `amd64` (see chapter 22 on why not 26.04 yet) |
| `parts` | charm plugin; compiled packages from wheels |
| `containers`, `resources` | workload `connector` from OCI image resource `connector-image` |
| `provides` | `metrics-endpoint` (prometheus_scrape), `grafana-dashboard` |
| `requires` | `logging` (loki_push_api), `certificates` (tls-certificates, optional), `receive-ca-cert` (certificate_transfer, optional) |
| `peers` | `smo-peers` (shared application data, leader coordination) |
| `config.options` | `smo-url`, `source-id`, `credentials-secret`, intervals, ... |
| `actions` | `check-connectivity`, `trust-producer-certificate`, ... |
| `assumes` | `k8s-api`, `juju >= 3.4` |

## 12.3 Events and the reconcile pattern

Juju tells a charm that something happened by emitting an **event** (`config-changed`, `pebble-ready`,
`secret-changed`, `relation-changed`, `leader-elected`, `update-status`, ...). A beginner charm handles each event
differently, and ends up with a different state depending on the order events came in. This charm uses one
handler for all of them:

```python
for ev in (self.on.connector_pebble_ready, self.on.config_changed, self.on.upgrade_charm,
           self.on.secret_changed, self.on.leader_elected, self.on.update_status,
           self.on.smo_peers_relation_changed, self.on.certificates_relation_broken,
           self.tls.on.certificate_available):
    self.framework.observe(ev, self._reconcile)
```

`_reconcile` looks at the whole current situation and makes the workload match it: check configuration, read the
secret, get the TLS certificate if related, write the token, CA bundle, certificate and configuration files (only
when they changed), set the Pebble layer, restart the service if a file changed, open ports. Running it twice in a
row changes nothing the second time. This **idempotence** is what makes a charm predictable.

Status is computed separately, in `collect-unit-status`, from the same facts plus the connector's own health:
blocked with the exact problem ("set smo-url ...", "credentials-secret not found or not granted ..."), waiting,
maintenance, or active with "N interface(s) available", "degraded: ...", "certificate not trusted: run the
trust-producer-certificate action", or "standby".

## 12.4 Configuration to file

The charm turns Juju options into the connector's YAML (`render()`), so the connector has one configuration format
whether it runs under Juju, Kubernetes or a plain shell. A state test validates the rendered file with the
connector's own Pydantic model, so the two can never disagree.

## 12.5 Secrets

```bash
juju add-secret smo-credentials token=<TOKEN>
juju grant-secret smo-credentials kaldrivon-smo-observability-k8s
juju config kaldrivon-smo-observability-k8s credentials-secret=<secret URI>
```

The option has `type: secret`. The charm reads the content with `self.model.get_secret(id=...)
.get_content(refresh=True)`, writes each key to a 0600 file owned by the workload user, and restarts the service on
`secret-changed`. The value never reaches `juju config`, the rendered YAML or logs.

## 12.6 Relations through charm libraries

A **relation** connects two applications over a named **interface**; each side writes data into the relation's
data bags. Writing that protocol by hand is error-prone, so Canonical publishes **charm libraries**, copied into
`charm/lib/` (sources and versions in `lib/SOURCES.txt`):

| Library | What the charm does with it |
|---|---|
| `prometheus_scrape` | `MetricsEndpointProvider`: tells Prometheus to scrape `*:8080/metrics`, ships the alert rules |
| `grafana_dashboard` | `GrafanaDashboardProvider`: ships the dashboards (and optional dashboard 21) |
| `loki_push_api` v1 | `LogForwarder`: Pebble forwards the workload's output to Loki |
| `tls_certificates` v4 | `TLSCertificatesRequiresV4`: requests a certificate for the notification port |

COS adds Juju topology labels (`juju_model`, `juju_application`, `juju_unit`) to everything it receives, so several
connectors in several models never mix.

## 12.7 Actions

An action is a command an operator runs on a unit: `juju run <app>/<unit> <action> [params]`. The charm observes
`<name>_action` events and returns results with `event.set_results(...)` or `event.fail(...)`. Most actions here
run the connector's CLI inside the workload container (`self.container.exec([...])`) and return its output. All
are read-only toward the SMO. Two change the connector's own trust store: `trust-producer-certificate` and
`forget-producer-certificate`.

## 12.8 The peer relation and the leader

Every application has exactly one **leader** unit. Only the leader may write the application data bag. The trust
action stores the confirmed certificate there:

```python
rel = self.model.get_relation(PEER)
if not self.unit.is_leader() or rel is None:
    event.fail(f"run this on the leader unit: juju run {self.app.name}/leader trust-producer-certificate ...")
    return
rel.data[self.app][PIN_KEY] = json.dumps({"url": url, "sha256": ..., "pem": ...})
```

Every unit reads it in `_reconcile`, so with `ha-mode=kubernetes-lease` all units trust the same certificate. A
certificate is public, so a data bag (readable by the application's units) is an acceptable place; a token would go
into a Juju secret instead.

## 12.9 Testing a charm

`ops.testing` (formerly Scenario) runs the charm against a simulated model. A test describes the state before, fires
one event and checks the state after; files the charm pushes land in a temporary folder through a container mount,
and commands it runs in the workload are answered by `testing.Exec` entries. See chapter 22, section 22.7, for a
full example. Eleven charm tests cover blocked states, rendering, TLS, OAuth, TMF642, `smo-url` and the trust
action.

## 12.10 Pack and publish

```bash
cd charm
charmcraft pack                          # LXD or Multipass builder; CI uses --destructive-mode on Ubuntu 24.04
charmcraft upload kaldrivon-smo-observability-k8s_amd64.charm
charmcraft upload-resource kaldrivon-smo-observability-k8s connector-image --image=<local image id>
charmcraft release kaldrivon-smo-observability-k8s --revision=<N> --channel=latest/edge --resource=connector-image:<M>
```

In this repository the release workflow does all of it (chapter 22). Deploy:
`juju deploy kaldrivon-smo-observability-k8s --channel=latest/edge --trust` (`--trust` lets the charm manage the
Lease used for active-standby).

## 12.11 Exercises

1. Run `juju config kaldrivon-smo-observability-k8s fault-interface=bogus` in the lab. Which status appears, and
   which line in `_problems()` produces it?
2. Add an action `show-trusted-certificate` that returns the stored fingerprint and URL. Write its state test.
3. Explain why `_reconcile` returns early, without changing anything, when `_problems()` is not empty.

## 12.12 Summary

The charm is a small, idempotent reconcile loop: Juju state in, connector files and a Pebble layer out, status
computed from the same facts. Libraries handle the COS relations, secrets keep credentials out of sight, actions
give operators safe tools, and state tests prove it all without a cluster.
