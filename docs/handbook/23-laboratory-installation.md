# Chapter 23 — Complete laboratory installation

**Learning objectives.** Choose a lab profile; install the full lab with one script and know what each stage does;
verify every layer with a command and an expected result; turn on live notifications and PM streaming; recognise
the problems the real lab runs hit and their fixes; and tear the lab down.

**Key terms:** profile, VM, Multipass, single-node cluster, standalone mode, idempotent script, stage, verification
checklist, NodePort, lab CA, PerfMetricJob.

**Status of this chapter.** Profile 2 (Windows laptop, Multipass VM) was run end to end by the user on 2026-12-15
and 2026-12-16 with charm revisions 5, 8 and 10. Profile 3 runs in every development session. Profile 1 (a Linux
laptop) uses the same script inside the same kind of VM and has not been run separately. Profile 4 has not been run.
Outputs below marked "lab" are copied from the user's terminal; nothing is invented.

---

## 23.1 Four profiles

| # | Profile | Needs | Shows | Guide |
|---|---|---|---|---|
| 1 | One Ubuntu VM on a Linux laptop (Mint/Ubuntu): Canonical Kubernetes + Juju + COS Lite + connector | 16 GB RAM laptop | everything: charm, relations, dashboards, alerts, logs | `docs/LAB-QUICKSTART.md` |
| 2 | Same, on a Windows laptop with Multipass | 16 GB RAM, Hyper-V (Pro) or VirtualBox (Home) | same as 1 | `docs/LAB-QUICKSTART-WINDOWS.md` |
| 3 | Connector as a plain process, no Kubernetes | Python 3.10+ | interfaces, discovery, metrics endpoint, events; no Grafana | `README.md` quick start |
| 4 | Connector + a local Prometheus/Grafana (Docker), no Juju | Docker | dashboards without COS | section 23.9 |

Pick profile 2 or 1 if you want to learn Juju and COS. Pick profile 3 if you only want to see what the connector
reads from a management system, in five minutes.

## 23.2 What the lab looks like

```text
 Windows laptop                                 Multipass VM "cos-lab" (Ubuntu 24.04)
 +---------------------------+                 +-----------------------------------------------------+
 | MiniSMO  :8770 (HTTPS)  <-------- polling ---- connector pod (model smo)                         |
 |  Demo Network (synthetic) ------- notifications, PM stream --> NodePort 30443                     |
 |                           |                 |   |  /metrics       |  logs (Pebble -> Loki)         |
 | Browser  ---------------------- HTTPS -------->  Traefik (LB 10.97.0.240) -> Grafana  (model cos)  |
 +---------------------------+                 |   Prometheus <- scrape,  Loki <- push,  Alertmanager |
                                               |   Canonical Kubernetes 1.36, Juju controller "lab"   |
                                               +-----------------------------------------------------+
```

Three directions of traffic matter: the connector **polls** MiniSMO (always); MiniSMO **pushes** notifications and
PM streams to the connector (optional, the last stage); your browser reads **Grafana** through Traefik.

## 23.3 The script and its three modes

Everything is in `deployment/lab/install-lab.sh`. `bash install-lab.sh --help` prints its header:

| Command | Does |
|---|---|
| `bash install-lab.sh` | full lab in a fresh VM; if a Juju controller already exists it offers to use it and installs only what is missing |
| `bash install-lab.sh --charm-only` | only the connector, on an existing controller with a Kubernetes cloud; connects to COS when the controller offers it. Not yet run on a real cluster |
| `bash install-lab.sh --notifications` | only the live-notification stage, on an installation that exists |

It asks for three things: the management system's `https://` address, a read-only API token (input hidden), and
whether the certificate fingerprint it shows is right. At the end it asks whether to turn on live notifications.
Everything else has a sensible default; the overrides are environment variables (`LB_IP`, `K8S_CHANNEL`,
`SMO_MODEL`, `COS_MODEL`, `JOB_DN`, ...), listed by `--help`.

**Idempotent** means a second run does not break or duplicate anything: every stage first checks whether its work is
already done. That mattered more than expected, because the first runs stopped at a new error each time and were
simply restarted after the fix.

## 23.4 The stages, one by one

Each stage prints a line starting with `==>`.

1. **Installing Canonical Kubernetes / Bootstrapping the Kubernetes node.** Installs the `k8s` snap on the newest
   stable track that has a release, bootstraps, enables local storage and the load balancer on a free address
   (chapter 10). About 5 minutes.
2. **Installing Juju / Bootstrapping the Juju controller.** Juju 3.6, cloud `ck8s`, controller `lab` (chapter 11).
   About 5 minutes.
3. **Deploying COS Lite.** Installs Terraform, writes `~/cos/main.tf`, applies Canonical's COS Lite module into model
   `cos` (chapter 14). Then **Waiting for COS Lite to become active**: 10-20 minutes the first time, mostly image
   downloads. Watch it from a second shell with `juju status -m cos --watch 5s`.
4. **Deploying the connector from Charmhub.** Model `smo`, the credentials secret, `smo-url`, and the relations to the
   three COS offers it finds with `juju find-offers` (chapter 11). The script waits until the connector is `active`
   or `blocked`.
5. **Certificate of https://...** Runs the `trust-producer-certificate` action, prints the subject, issuer, expiry and
   SHA-256 fingerprint of MiniSMO's certificate, and asks you to compare it with MiniSMO's own display (chapter 21).
   Only a "y" stores it.
6. **Live notifications (optional).** Asks "Turn on live alarm notifications and PM streaming? [Y/n]". If yes: an
   optional SUBSCRIBE token, a lab CA (`smo-ca`) that issues the connector a certificate, the NodePort Service on port
   30443, the charm options, and the lab CA exported for MiniSMO. Then the optional PM jobs (23.6).
7. **Checking the connection / Grafana.** Runs `check-connectivity` and prints Grafana's address and admin password
   (only when this run deployed COS).

Total on the user's laptop: 30-45 minutes for the first run, a few minutes for a re-run.

## 23.5 Verification checklist

| Layer | Command | Expected | Lab result (2026-12-15/16) |
|---|---|---|---|
| Kubernetes | `sudo k8s status` | ready, features enabled | ready |
| COS | `juju status -m cos` | all units active/idle | active |
| Connector | `juju status -m smo` | active, "N interface(s) available" | active, "5 interface(s) available", revision 10 |
| SMO interfaces | `juju run kaldrivon-smo-observability-k8s/0 check-connectivity` | `supported` per offered interface | fault, file data reporting, TMF642, TMF639 supported; ProvMnS supported after first read |
| Metrics | Grafana Explore: `smo_interface_up` | 1 per interface | 1 for four interfaces |
| Dashboards | Grafana > Dashboards | the nine SMO dashboards (01, 02, 03, 04, 06, 08, 15, 19, 20; 21 when `cross-domain-dashboard` is on) | present; data in 02, 03, 04; 08 has no places (MiniSMO's inventory carries no coordinates) |
| Logs | Grafana Explore, Loki: `{juju_application="kaldrivon-smo-observability-k8s"} \| json` | `source.resolved`, `alarm.*` events | events present |
| Alarms | dashboard 02 | per-severity counts equal MiniSMO's active list | 3 critical, 3 major, 1 minor (revision 10) |
| PM files | `show-collection-statistics` | `smo_pm_files_total{result="parsed"}` growing | 26 parsed, 265 series |
| PM stream | `show-collection-statistics` | `smo_stream_connections` 1, `smo_stream_units_total` growing | 1 connection, 11 info + 11 data units |
| Alerts | raise a CRITICAL alarm in MiniSMO, wait 2 minutes | `SmoCriticalAlarmsActive` firing in Alertmanager | not yet checked |

The PM stream row is real output from revision 10 (lab, 2026-12-16 09:54):

```text
  smo_pm_files_total{result="parsed",source="smo"} 26.0
  smo_stream_connections{source="smo"} 1.0
  smo_stream_units_total{result="info",source="smo"} 11.0
  smo_stream_units_total{result="data",source="smo"} 11.0
  smo_pm_series{source="smo"} 265.0
  smo_pm_series_dropped{source="smo"} 0.0
```

That the series count stayed at 265 with the stream running is itself a check: stream values land on the same series
as file values, because MiniSMO from 5dfe896 uses the same measurement names in both (chapter 6).

## 23.6 Live notifications and PM jobs

Polling alone gives a working lab: alarms within the poll interval (60 s by default), PM files within the PM
interval (300 s). The
notification stage adds three pushes from MiniSMO: alarm notifications (TS 28.532 fault supervision), `notifyFileReady`
for new PM files, and a PM data stream over WebSocket (TS 28.532 streaming). For that, MiniSMO has to reach the
connector and trust it:

| Needed | How the script does it |
|---|---|
| an address MiniSMO reaches | NodePort Service `smo-callbacks`, `https://<VM_IP>:30443` (chapter 10) |
| a certificate for that address | `self-signed-certificates` charm as `smo-ca`, related to the connector's `certificates` endpoint |
| MiniSMO trusting that certificate | you import `~/smo-lab-ca.pem` in MiniSMO (FCAPS > NF Security > Certificates > IMPORT CA..., trusted for notification receivers), or on newer MiniSMO builds confirm the receiver by its fingerprint (INTEGRATION > Northbound > API & Webhooks, Receivers waiting for your confirmation) |
| a token allowed to subscribe | MiniSMO tokens have READ, SUBSCRIBE and OPERATE rights; a READ token gets 403 on subscribe |
| PerfMetricJobs, so MiniSMO produces PM | created by the script **only** if you give an OPERATE token; the connector never creates jobs itself |

The PM jobs deserve an explanation, because their absence was the first "why is PM empty?" of the lab. MiniSMO only
produces PM files for a PerfMetricJob (3GPP TS 28.622), the standard way an SMO is asked "measure these, every 5
minutes, and report this way". The script creates `cos-stream` (reporting to the connector's stream target) and,
unless MiniSMO already has its default Demo Network job `demo-default`, `cos-files`. Two jobs producing the same
files would only double the work. Both are created under `SubNetwork=DEMO` (override with `JOB_DN`).

The first stream values appear about two periods (10 minutes) after the job: MiniSMO sends each 5-minute period a
minute after it ends, and the connector waits for two period ends before it knows the granularity. After a connector
restart, MiniSMO builds from 5dfe896 reconnect for the next period without losing one.

## 23.7 Problems the real lab hit, and their fixes

The first full run took most of a day because each stage revealed something. Every item below is fixed in the script
or the charm; they are listed because the same symptoms appear in other labs.

| Symptom | Cause | Fix |
|---|---|---|
| `snap install k8s` failed for `1.39-classic/stable` | the newest listed track had no stable release yet (`--`) | the script takes the newest track with a real version (1.36 in December 2026) |
| Terraform: `juju_model` needs name and owner | Juju Terraform provider 2.x changed the model lookup | the script passes `owner` from `juju whoami` |
| "model cos found, waiting" forever on a re-run | the COS stage was skipped when the model existed but was empty | `terraform apply` always runs (it is idempotent) |
| `multipass shell` timed out after COS deployed; port 22 False, port 80 True | the load balancer was given the VM's own address | a separate free address, checked before and after (chapter 10) |
| `ERROR ... reading token from /tmp/...` | the juju snap cannot see `/tmp` | token file in `$HOME`, deleted right after |
| `option credentials-secret expected secret` | secret ID given without the `secret:` prefix | full URI |
| unit in error, `hook failed: "install"`, Permission denied | `charm.py` lost its executable bit in Git | executable again, CI and release check it (revision 5) |
| dashboards showed 0 for active alarms while MiniSMO had some | instant queries in table format in bar gauges | time-series format (revision 6) |
| PM dashboard empty | no PerfMetricJob on MiniSMO | jobs created by the notification stage, with an OPERATE token |
| stream closed after 40 s | the server pinged and MiniSMO (0241fc0) did not answer pings | connector pings off; MiniSMO answers pings from 5dfe896 |
| geographic dashboard: "API KEY REQUIRED" | Grafana's default base map provider needs a key | OpenStreetMap base map (revision 9) |
| alarm log and "most frequent problems" empty; container log: `Cannot flush logs to target ... certificate signed by unknown authority` | after HTTPS for Grafana, Loki's push address went through Traefik with the COS lab CA, which Pebble did not trust | `receive-ca-cert` relation to COS's CA (revision 12) |
| `show-collection-statistics` had no stream lines | labelled counters only appear after the first value; the stream had not connected yet after a refresh | zero values from startup (revision 11) |

Two habits came out of this: run the script again after every fix rather than continuing by hand, and keep each
error message: almost every fix above started from the exact text.

## 23.8 Profile 3: the connector alone (run in every development session)

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.lock && pip install --no-deps .
cat > config.yaml <<'EOF'
source:
  id: minismo-lab
  url: https://<MINISMO_HOST>:8770
  token_file: ./secrets/token
  ca_file: ./secrets/smo.pem
EOF
smo-observability fetch-certificate --url https://<MINISMO_HOST>:8770    # compare fingerprint, save "pem"
smo-observability check --config config.yaml
smo-observability run --config config.yaml       # metrics on :8080/metrics
```

Real result against MiniSMO 0.7.2 (0241fc0) on 2026-12-15: four interfaces `supported`, alarm interface
`3gpp-fault-mns`, 4 active alarms, 1 managed element, ProvMnS `supported`. On 2026-12-15 evening the same profile,
with `pm_files.subscribe` and `streaming.enabled`, verified MiniSMO 5dfe896's stream fixes (evidence file
`2026-12-15-minismo-0.7.2-5dfe896-live.md`).

## 23.9 Profile 4: local Prometheus and Grafana without COS

Point a Prometheus at `localhost:8080/metrics` (scrape interval 30 s), add it as a Grafana data source, and import the
JSON files from `dashboards/`. The dashboards use the variables `${prometheusds}` and `${lokids}`; when importing,
choose your data sources for them. Logs: send the connector's output to a file, or through Promtail to Loki, if you
want the event panels. Not run in this project.

## 23.10 What each profile cannot show

| Profile | Not demonstrated |
|---|---|
| 1, 2 | multi-node HA (one VM); Ceph |
| 3 | dashboards, alerts, Juju operations |
| 4 | charm, relations, Juju secrets, COS topology labels |

HA failover (two units, Lease) can be shown in profiles 1 and 2 with `juju add-unit` and `ha-mode=kubernetes-lease`,
even on one node, but node failure cannot. Not yet run.

## 23.11 Tearing down

```bash
juju destroy-model smo --no-prompt --destroy-storage
juju destroy-model cos --no-prompt --destroy-storage
multipass delete cos-lab --purge          # on the laptop: removes the whole VM
```

The PerfMetricJobs you created stay on MiniSMO until you delete them there; the connector's own subscriptions are
deleted when it stops.

## 23.12 Exercises

1. Run the script a second time on a finished lab. Which stages print "already" or skip, and how long does it take?
2. Turn off notifications (`juju config ... fault-subscribe=false pm-subscribe=false pm-streaming=false`). Which
   counters stop growing, and how much later do alarms reach Grafana?
3. Delete `cos-stream` in MiniSMO. What happens to `smo_stream_connections` within the next 10 minutes?
4. Explain to a colleague why the connector never creates PerfMetricJobs itself (hint: read-only by design, chapter 21).

## 23.13 Sources

- `deployment/lab/install-lab.sh`, `docs/LAB-QUICKSTART-WINDOWS.md`, `docs/LAB-QUICKSTART.md`
- Lab evidence: `tests/interoperability/evidence/2026-12-15-windows-lab-rev8.md`, `docs/TEST-REPORT.md` sections 2c-2g
- Canonical Kubernetes, Juju and COS documentation (chapters 10, 11, 14)
