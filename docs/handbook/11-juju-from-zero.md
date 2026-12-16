# Chapter 11 — Juju from zero

**Learning objectives.** Explain Juju's vocabulary in your own words; bootstrap a controller on Kubernetes; deploy,
configure, relate and inspect applications; use secrets, actions, offers and cross-model relations; read
`juju status` and `juju debug-log` like an operator; upgrade and roll back a charm; and recover from the common
failures this project actually ran into.

**Key terms:** controller, cloud, model, application, unit, leader, charm, revision, channel, resource, config,
relation (integration), endpoint, interface, offer, SAAS, cross-model relation, secret, action, hook, status,
debug-log, trust.

**Before you start:** a machine with Canonical Kubernetes running (chapter 10). Every output in this chapter that
is shown as output was copied from a real terminal: either the user's Windows lab (Multipass VM `cos-lab`,
Juju 3.6.31, December 2026) or the development sandbox. Outputs that would depend on your machine are described,
not invented.

---

## 11.1 What Juju is, in one paragraph

Kubernetes knows how to run containers. It does not know what PostgreSQL needs when a replica is added, which port
Grafana must be told about, or how to hand a certificate from one application to another. Juju adds that
knowledge. Each piece of software is packaged as a **charm**: a small program, written by people who know that
software, that reacts to events ("you were installed", "your configuration changed", "a Prometheus appeared on the
other side of a relation") and does the right thing. You describe *what* you want (deploy this, connect that to
that), and the charms work out *how*. The same commands work on Kubernetes, on machines and on clouds; this
project uses Juju on Kubernetes only.

## 11.2 Vocabulary

| Term | Meaning | In this project |
|---|---|---|
| cloud | somewhere Juju can create things | `ck8s`, the Canonical Kubernetes cluster in the VM |
| controller | Juju's own management service, running inside the cloud | `lab` |
| model | a workspace; on Kubernetes it is a namespace | `cos` (COS Lite), `smo` (the connector) |
| charm | the packaged operator code | `kaldrivon-smo-observability-k8s` on Charmhub |
| application | a deployed charm plus its configuration | `kaldrivon-smo-observability-k8s`, `smo-ca` |
| unit | one running instance (one pod) | `kaldrivon-smo-observability-k8s/0` |
| leader | the one unit Juju picks to make application-wide decisions | marked `*` in `juju status` |
| revision | a numbered upload of a charm to Charmhub | 10 (December 2026) |
| channel | a track plus a risk level, pointing at one revision | `latest/edge`, `latest/beta` |
| resource | a file or OCI image that ships with the charm | `connector-image`, revision 9 |
| endpoint | a named connection point a charm declares | `metrics-endpoint`, `logging`, `certificates` |
| interface | the protocol two endpoints speak | `prometheus_scrape`, `loki_push_api`, `tls-certificates` |
| relation (integration) | a live connection between two endpoints | connector `metrics-endpoint` to COS Prometheus |
| offer | an endpoint published so other models can use it | `admin/cos.prometheus-scrape` |
| SAAS | how a consumed offer appears in the consuming model | the `SAAS` block of `juju status -m smo` |
| secret | a credential Juju stores and hands only to applications granted it | the MiniSMO API token |
| action | a named operation you run on a unit, with results | `check-connectivity`, `show-collection-statistics` |
| hook | one event delivered to the charm | `install`, `config-changed`, `update-status` |

A useful picture: the **controller** is the office; **models** are project rooms; in each room there are
**applications** (teams) made of **units** (people); **relations** are the phone lines between teams; **offers**
are phone numbers published so another room can call.

## 11.3 Installing Juju and bootstrapping

Juju is a snap. On Canonical Kubernetes, the cluster is registered as a cloud and the controller is created inside it:

```bash
sudo snap install juju --channel=3.6/stable
sudo k8s kubectl config view --raw | juju add-k8s ck8s --client   # register the cluster under the name ck8s
juju bootstrap ck8s lab                             # create the controller "lab" inside it
```

**Bootstrapping** means "creating the controller". Juju has to exist somewhere before it can manage anything, so the
first command starts Juju's own pods in the cluster (namespace `controller-lab`). It takes a few minutes and is done
once per cluster. The lab script does all three steps and skips them when a controller already exists
(`juju controllers` lists them).

Two facts the lab taught us about the snap:

- **It cannot read `/tmp`.** Snap confinement gives Juju a private `/tmp`. A token written to `/tmp/token` by your
  shell does not exist for Juju, and `juju add-secret ... token#file=/tmp/token` fails with "no such file". Keep files
  you hand to Juju in your home folder. The lab script writes the token to a temporary file in `$HOME` and deletes it
  right after.
- **`juju whoami` tells you the user.** On a fresh controller it is `admin`. The Terraform step for COS needs this
  name (chapter 14).

## 11.4 Models

```bash
juju add-model smo            # creates namespace "smo" and switches to it
juju models                   # lists models; the current one has a *
juju switch cos               # makes "cos" current
juju status -m smo            # any command can name a model with -m
```

Keep COS and the connector in separate models. They have different lifecycles (you might remove and redeploy the
connector ten times while COS stays), one COS can serve many models, and the permissions are cleaner. Cross-model
relations (11.10) connect them.

## 11.5 Deploying a charm

```bash
juju deploy kaldrivon-smo-observability-k8s --channel=latest/edge --trust
```

- **`--channel`** picks the risk level. `edge` gets every build, `beta` builds that passed a lab test, `stable`
  releases. Without it Juju takes `stable`, which this charm does not have yet, so the deploy would fail.
- **`--trust`** lets the charm talk to the Kubernetes API. This charm needs it to read its own Service (for the
  notification address) and for the peer relation in HA mode.
- The charm comes with its **resource**, the OCI image `connector-image`. Juju pulls both; you do not build anything.

Right after the deploy the unit is `waiting` or `blocked`: the charm knows it has no MiniSMO address and no token yet.
That is normal and is the charm telling you what it needs.

## 11.6 Reading `juju status`

This is the real status of the connector in the user's lab, revision 10, after the full install:

```text
Model  Controller  Cloud/Region  Version  SLA          Timestamp
smo    lab         ck8s          3.6.31   unsupported  09:52:33-05:00

SAAS                Status  Store  URL
grafana-dashboards  active  lab    admin/cos.grafana-dashboards
loki-logging        active  lab    admin/cos.loki-logging
prometheus-scrape   active  lab    admin/cos.prometheus-scrape

App                              Version  Status  Scale  Charm                            Channel      Rev  Address         Exposed  Message
kaldrivon-smo-observability-k8s  0.1.0    active      1  kaldrivon-smo-observability-k8s  latest/edge   10  10.152.183.123  no       5 interface(s) available

Unit                                Workload  Agent  Address     Ports  Message
kaldrivon-smo-observability-k8s/0*  active    idle   10.1.0.105         5 interface(s) available
```

Read it top to bottom:

1. **Model line.** Which model, controller and Juju version you are looking at. `SLA unsupported` is a commercial
   support marker and means nothing for a lab.
2. **SAAS.** The three COS offers this model consumes. `active` means the offer exists and the relation is usable.
   The URL `admin/cos.prometheus-scrape` reads "owner admin, model cos, offer prometheus-scrape".
3. **App.** One line per application. **Rev 10** is the charm revision; **Channel** is where future refreshes come
   from. **Address** is the Kubernetes Service IP (inside the cluster only). **Message** is what the charm says about
   itself.
4. **Unit.** One line per pod. The `*` marks the leader. **Workload** is the charm's own verdict (active, blocked,
   waiting, maintenance, error). **Agent** is Juju's: `idle` means no hook is running; `executing` means one is.

The workload states, and what to do about each:

| Workload | Meaning | What you do |
|---|---|---|
| `active` | the charm is satisfied | read the message anyway |
| `blocked` | the charm needs *you* | the message says what; fix it |
| `waiting` | the charm waits for something else (a relation, the workload) | usually just wait |
| `maintenance` | the charm is busy (installing, restarting) | wait |
| `error` | a hook failed | `juju debug-log`, fix, then `juju resolve` (11.13) |
| `unknown` | the charm has not set a status yet | wait; if it stays, read the log |

The connector's own messages:

| Status / message | Meaning | Next step |
|---|---|---|
| blocked, `set smo-url ...` | no address configured | `juju config ... smo-url=https://...` |
| blocked, `set credentials-secret ...` / `not found or not granted` | secret missing | add, grant, configure the secret (11.8) |
| blocked, `... must start with https://` | plain HTTP refused | fix the URL |
| blocked, `fault-subscribe needs ...` / `pm-subscribe` / `pm-streaming` without TLS | notifications need HTTPS | relate a `tls-certificates` provider (chapter 21) |
| waiting, `connector not answering yet` | the workload is starting | wait a minute |
| active, `certificate changed or no longer trusted: ...` | MiniSMO presents a different certificate than the stored one | compare the fingerprint, run the action with it (chapter 24) |
| active, `certificate not trusted: run the trust-producer-certificate action` | TLS to MiniSMO fails, nothing trusted yet | run the action (chapter 21) |
| active, `degraded: <interfaces>` | some interfaces unreachable or unauthorized | `juju run .../0 check-connectivity` |
| active, `N interface(s) available` | working | nothing |
| active, `standby` | another unit is leader (HA mode) | normal |

Useful variations: `juju status --relations` adds the relation table; `juju status --watch 5s` refreshes every five
seconds (Ctrl+C to leave); `juju status --format=yaml` shows everything, including the exact charm and resource
revisions; `juju show-unit kaldrivon-smo-observability-k8s/0` shows one unit's relations and their data.

## 11.7 Configuration

```bash
juju config kaldrivon-smo-observability-k8s                      # every option with description and value
juju config kaldrivon-smo-observability-k8s smo-url              # one value
juju config kaldrivon-smo-observability-k8s smo-url=https://192.168.138.226:8770 source-id=smo
juju config kaldrivon-smo-observability-k8s --reset log-level    # back to the default
```

Each change fires the `config-changed` hook. The charm renders a new configuration file for the connector, checks it,
and restarts the service only if the file changed. The connector has 35 options; the lab sets four
(`smo-url`, `source-id`, `credentials-secret`, and later `callback-base-url` with the notification switches) and
everything else is discovered (chapter 6). `docs/CONFIGURATION.md` lists them all.

A rule of thumb: if you are setting more than five options to get started, something is wrong. The design goal was
"give it an address and a token".

## 11.8 Secrets

The MiniSMO token must never be a plain configuration option: config values show up in `juju config`, in bundles
and in support dumps. Juju secrets are encrypted in the controller and handed only to applications you grant them to.

```bash
juju add-secret smo-credentials token#file=$HOME/token.txt     # prints secret:<id>
juju grant-secret smo-credentials kaldrivon-smo-observability-k8s
juju config kaldrivon-smo-observability-k8s credentials-secret=secret:<id>
rm $HOME/token.txt
```

Three details caught us in the lab:

- The value of `credentials-secret` must be the **full URI with the `secret:` prefix**. A bare ID is rejected with
  "option credentials-secret expected secret".
- `token#file=...` reads the value from a file, which keeps it out of your shell history. The file must be in your
  home folder (11.3).
- Granting is separate from creating. A secret that exists but is not granted gives
  `blocked: ... not found or not granted`.

Rotation: `juju update-secret smo-credentials token#file=$HOME/new.txt`. The charm receives `secret-changed`,
re-renders and restarts. `juju secrets` lists them; `juju show-secret smo-credentials --reveal` shows the content
(only for the owner, and do not do it on a shared screen).

## 11.9 Relations

```bash
juju integrate kaldrivon-smo-observability-k8s:certificates smo-ca:certificates
juju status --relations
juju remove-relation kaldrivon-smo-observability-k8s smo-ca
```

When two endpoints are integrated, both charms get `relation-joined` and `relation-changed` events and exchange data
through the relation. For the connector:

| Endpoint | Direction | What flows |
|---|---|---|
| `metrics-endpoint` (prometheus_scrape) | provides | the scrape address and the alert rules, to Prometheus |
| `grafana-dashboard` (grafana_dashboard) | provides | the dashboard JSON, to Grafana |
| `logging` (loki_push_api) | requires | Loki's push address, so Pebble can forward the logs |
| `certificates` (tls-certificates) | requires, optional | a certificate for the HTTPS notification endpoint |
| `receive-ca-cert` (certificate_transfer) | requires, optional | the CA behind COS's HTTPS addresses, so logs can be pushed to Loki |
| `smo-peers` (peer) | between units | the shared stream secret and leadership data |

You never configure Prometheus to scrape the connector, and you never upload a dashboard. The relation does it.
Remove the Grafana relation and the dashboards disappear from Grafana; add it back and they return (exercise 3).

## 11.10 Offers and cross-model relations

COS lives in model `cos`, the connector in `smo`. A relation across models needs an **offer**:

```bash
juju offer cos.prometheus:metrics-endpoint prometheus-scrape   # done by COS's Terraform module already
juju offers -m cos                                             # what model cos publishes
juju find-offers --interface prometheus_scrape                 # search the whole controller by interface
juju integrate kaldrivon-smo-observability-k8s admin/cos.prometheus-scrape
```

The COS Lite Terraform module creates its offers itself, but their names have changed between COS versions. The lab
script therefore does not guess names: it searches with `juju find-offers --interface` for `prometheus_scrape`,
`grafana_dashboard` and `loki_push_api` and uses what it finds. You can override with the variables
`COS_PROMETHEUS_OFFER`, `COS_GRAFANA_OFFER` and `COS_LOKI_OFFER`.

After integration the offers appear under **SAAS** in `juju status -m smo` (11.6).

## 11.11 Actions

Actions are the operator's tools. They run on a unit and return results:

```bash
juju actions kaldrivon-smo-observability-k8s                   # list with descriptions
juju run kaldrivon-smo-observability-k8s/0 check-connectivity
juju run kaldrivon-smo-observability-k8s/leader show-collection-statistics
```

`/leader` runs on whichever unit is leader, which matters in HA mode. The connector's actions:

| Action | Use it when |
|---|---|
| `check-connectivity` | the status says degraded; it probes every interface and says which fail and why |
| `discover-capabilities` | you changed something on MiniSMO and want the connector to look again now |
| `show-enabled-interfaces`, `show-standards-coverage` | you want to know what is used and which standard is behind it |
| `validate-config` | before a support call: is the rendered configuration valid |
| `show-collection-statistics` | is data flowing: interfaces, alarms, PM files, streams |
| `show-subscription-status` | are notifications subscribed and arriving |
| `show-stream-target` | you are creating a streaming PerfMetricJob and need the address to put in it |
| `reconcile-alarms` | you suspect a missed notification; re-reads the full alarm list (read-only) |
| `trust-producer-certificate`, `forget-producer-certificate` | MiniSMO's certificate is not trusted (chapter 21) |
| `diagnostic-report` | a support request; no secrets in it |

A real result from the lab, revision 10, taken at 09:54 on 2026-12-16 after the stream had connected:

```text
Running operation 31 with 1 task
  - task 32 on unit-kaldrivon-smo-observability-k8s-0

Waiting for task 32...
result: |-
  smo_interface_up{interface="tmf639-resource-inventory",source="smo"} 1.0
  smo_interface_up{interface="3gpp-file-data-reporting-mns",source="smo"} 1.0
  smo_interface_up{interface="3gpp-fault-mns",source="smo"} 1.0
  smo_interface_up{interface="3gpp-prov-mns",source="smo"} 1.0
  smo_notifications_received_total{interface="3gpp-fault-mns",result="accepted",source="smo"} 2.0
  smo_notifications_received_total{interface="3gpp-streaming-data-reporting-mns",result="accepted",source="smo"} 1.0
  smo_notifications_received_total{interface="3gpp-file-data-reporting-mns",result="accepted",source="smo"} 2.0
  smo_pm_files_total{result="parsed",source="smo"} 26.0
  smo_stream_connections{source="smo"} 1.0
  smo_stream_units_total{result="info",source="smo"} 11.0
  smo_stream_units_total{result="data",source="smo"} 11.0
  smo_leader 1.0
  smo_alarms_active{severity="CRITICAL",source="smo"} 3.0
  smo_alarms_active{severity="MAJOR",source="smo"} 3.0
  smo_alarms_active{severity="MINOR",source="smo"} 1.0
  smo_alarms_active{severity="WARNING",source="smo"} 0.0
  smo_alarms_active{severity="INDETERMINATE",source="smo"} 0.0
  smo_pm_series{source="smo"} 265.0
  smo_pm_series_dropped{source="smo"} 0.0
```

How to read it: four interfaces are up; alarm, file and stream notifications have arrived; 26 PM files were parsed;
one stream connection is open and has delivered 11 information and 11 data units; seven alarms are active; 265
PM series are exported and none dropped. A lesson from the same morning: lines with labels only appear after their
first value. Three runs a few minutes earlier, right after a refresh, had no `smo_stream_connections` or `smo_stream_units_total` lines at all, which looked
like a fault but only meant MiniSMO had not connected yet. From revision 11 on, the stream counters show 0 from the start.

## 11.12 Hooks and the debug log

Every change reaches the charm as a hook. The ones you will see for this charm: `install`, `connector-pebble-ready`
(the container is up), `config-changed`, `leader-elected`, `secret-changed`, relation hooks, `upgrade-charm` (after a
refresh) and `update-status` (every five minutes by default).

```bash
juju debug-log --include kaldrivon-smo-observability-k8s/0 --replay | tail -50
juju debug-log --include kaldrivon-smo-observability-k8s/0 --level WARNING
```

`--replay` starts from the beginning instead of from now; `--include` limits it to one unit; `--level` hides the
chatter. The debug log shows the **charm's** log (hooks, decisions). The **connector's** own events (alarm received,
PM file parsed, stream connected) are workload logs: read them in Loki (chapter 17) or with Pebble (chapter 13):

```bash
juju ssh --container connector kaldrivon-smo-observability-k8s/0 /charm/bin/pebble logs -n 500
```

A real line from that command in the lab:

```text
2026-12-15T22:19:31.479Z [smo-observability] {"ts":"2026-12-15T22:19:31.479+00:00","level":"info","logger":"smo_observability.events","event":"streaming.ready","source":"smo","stream_target_path":"/streaming/<secret>/StreamingDataReportingMnS/v1800"}
```

The secret part of the address is replaced by `<secret>` in every log line, on purpose.

Quoting through `juju ssh` deserves a warning. The command after the unit name is handed to a shell inside the
container, so brackets and quotes are interpreted twice. This failed in the lab:

```text
ubuntu@cos-lab:~$ juju ssh --container connector kaldrivon-smo-observability-k8s/0 python3 -c "import urllib.request;print('\n'.join(l for l in urllib.request.urlopen('http://localhost:8080/metrics').read().decode().splitlines() if l.startswith('smo_stream')))"
sh: 1: Syntax error: word unexpected (expecting ")")
ERROR command terminated with exit code 2
```

The fix is to put the whole remote command in one pair of double quotes and do the filtering locally:

```bash
juju ssh --container connector kaldrivon-smo-observability-k8s/0 "python3 -c 'import urllib.request as u;print(u.urlopen(\"http://localhost:8080/metrics\").read().decode())'" | grep ^smo_stream
```

Or, simpler, use the action that exists for it (`show-collection-statistics`).

## 11.13 When a hook fails

A failed hook puts the unit in `error`, and Juju stops sending it further events until you act. The lab hit this with
revision 4: `juju status` showed the unit with workload `error` and the message `hook failed: "install"`. The
debug log said `Permission denied` for `/var/lib/juju/agents/.../charm/src/charm.py`: the charm's entry file had
lost its executable bit when it was committed. The procedure that applies to every hook failure:

1. Read the log: `juju debug-log --include <unit> --replay | grep -B5 -A20 Traceback`.
2. Fix the cause. Here that meant a new charm revision (`chmod +x` in Git, plus a CI check so it cannot come back),
   then `juju refresh ... --force-units`, which refreshes a unit even while it is in error.
3. Tell Juju to try again: `juju resolve kaldrivon-smo-observability-k8s/0`. Without `--no-retry` the failed hook
   runs again.

Do not use `juju resolve --no-retry` to make an error go away without understanding it; the charm then continues from
a state its author did not expect.

## 11.14 Upgrades and rollback

```bash
juju refresh kaldrivon-smo-observability-k8s                         # newest revision in the current channel
juju refresh kaldrivon-smo-observability-k8s --channel=latest/beta   # switch channel
juju refresh kaldrivon-smo-observability-k8s --revision=9            # a specific revision (rollback)
```

The charm code and the `connector-image` resource move together: each charm revision is released with the image
revision it was tested with. A refresh restarts the pod. The connector keeps no state that a new version must
migrate; subscriptions are recreated, and the stream secret lives in a Juju secret so the stream address stays the
same. One visible effect: the management system has to reconnect its stream after the restart. With MiniSMO 0.7.2
from 5dfe896 that happens for the next period with no data lost (chapter 24).

## 11.15 Removing things

```bash
juju remove-relation kaldrivon-smo-observability-k8s admin/cos.loki-logging
juju remove-application kaldrivon-smo-observability-k8s
juju remove-saas loki-logging                                  # the consumed offer, if nothing uses it
juju destroy-model smo --destroy-storage                       # the whole model, asks for confirmation
```

The connector writes nothing to MiniSMO except its own subscriptions, and it deletes those when it stops (chapter 7).
Removing the application therefore leaves MiniSMO as it was, apart from PerfMetricJobs an operator created, which the
connector never touches.

## 11.16 Exercises

1. Deploy the connector into a new model without a secret. Which status do you see? Fix it with 11.8.
2. Configure `smo-url=http://...` (plain HTTP). What does the charm say, and why is that the right decision?
3. Remove and re-add the Grafana relation. What happens to the dashboards in Grafana?
4. Run `show-collection-statistics` twice, five minutes apart. Which counters changed and why?
5. Find in `juju debug-log --replay` the hook that ran after your `juju config` change in exercise 2.
6. Refresh to the previous revision and back. Which lines in `juju status` change?

Answers: 1. `blocked` with "set credentials-secret". 2. `blocked`, "must start with https://": the token would cross
the network in clear text. 3. They disappear and return; dashboards travel with the relation. 4. PM files, alarms and
stream units grow; interfaces stay. 5. `config-changed`. 6. `Rev`, and briefly the workload status during the restart.

## 11.17 Sources

- Juju documentation: https://documentation.ubuntu.com/juju/
- Charmhub: https://charmhub.io/kaldrivon-smo-observability-k8s
- `docs/JUJU-DEPLOYMENT.md`, `deployment/lab/install-lab.sh` in this repository
- Lab evidence: `tests/interoperability/evidence/2026-12-15-windows-lab-rev8.md`
