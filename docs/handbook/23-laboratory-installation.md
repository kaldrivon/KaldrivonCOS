# Chapter 23 — Complete laboratory installation

**Learning objectives.** Choose a lab profile; install it end to end; verify each layer; and know what each profile
can and cannot demonstrate.

**Key terms:** profile, VM, Multipass, single-node cluster, standalone mode, verification checklist.

Status: profiles 3 and 4 were run in the development environment (connector against MiniSMO, live). Profiles 1 and 2
are scripted (`deployment/lab/install-lab.sh`) and documented step by step, but have **not yet been run end to end**;
their outputs will be added after the first run.

---

## 23.1 Four profiles

| # | Profile | Needs | Shows | Guide |
|---|---|---|---|---|
| 1 | One Ubuntu VM on a Linux laptop (Mint/Ubuntu): Canonical Kubernetes + Juju + COS Lite + connector | 16 GB RAM laptop | everything: charm, relations, dashboards, alerts, logs | `docs/LAB-QUICKSTART.md` |
| 2 | Same, on a Windows laptop with Multipass | 16 GB RAM, Hyper-V (Pro) or VirtualBox (Home) | same as 1 | `docs/LAB-QUICKSTART-WINDOWS.md` |
| 3 | Connector as a plain process, no Kubernetes | Python 3.10+ | interfaces, discovery, metrics endpoint, events; no Grafana | `README.md` quick start |
| 4 | Connector + a local Prometheus/Grafana (Docker), no Juju | Docker | dashboards without COS | section 23.5 |

## 23.2 Profile 1 and 2 in one page

```bash
# in a fresh Ubuntu 24.04 VM (4+ vCPU, 10+ GB RAM, 60 GB disk)
git clone https://github.com/kaldrivon/KaldrivonCOS.git
bash KaldrivonCOS/deployment/lab/install-lab.sh
```

The script installs and checks, in order: Canonical Kubernetes (local storage, load balancer on the VM address),
Juju 3.6 and a controller, COS Lite (Terraform module) with three offers, the connector from Charmhub
(`latest/edge`), the credentials secret, `smo-url`, the three relations, then shows the SMO certificate and asks for
fingerprint confirmation. Steps already done are skipped on a second run.

## 23.3 Verification checklist

| Layer | Command | Expected |
|---|---|---|
| Kubernetes | `sudo k8s status` | ready, features enabled |
| Juju | `juju status -m cos` | all units active/idle |
| Connector | `juju status -m smo` | active, "N interface(s) available" |
| SMO interfaces | `juju run kaldrivon-smo-observability-k8s/0 check-connectivity` | `supported` for each offered interface, active alarm count |
| Metrics | Grafana Explore: `smo_interface_up` | 1 per interface |
| Dashboards | Grafana > Dashboards > smo folder | 01..20 present, data in 01, 02, 06, 19, 20 |
| Logs | Grafana Explore Loki: `{juju_application="kaldrivon-smo-observability-k8s"} \| json` | `source.resolved`, `alarm.*` events |
| Alerts | raise a CRITICAL alarm in MiniSMO, wait 2 minutes | `SmoCriticalAlarmsActive` firing in Alertmanager |
| PM | after creating a PerfMetricJob in MiniSMO (see `LAB-QUICKSTART.md`), wait 10 minutes | dashboard 04 shows measurements; `smo_pm_series` > 0 |

First lab run (Windows, 2026-12-15): Kubernetes, Juju, COS Lite and the connector (Charmhub revision 5) came up;
alarms reached dashboards 01 and 02 and Loki. Found and fixed on the way: Kubernetes track with no stable release,
Juju Terraform provider needing the model owner, load balancer on the VM's own address (cut off SSH), token file in
`/tmp` (invisible to the juju snap), secret URI prefix, `charm.py` not executable, table-format queries in bar gauges
and the pie chart. PM stayed empty because MiniSMO lists files only for a PerfMetricJob (row above).

Second run (revision 8, same day): HTTPS for Grafana with the COS lab CA trusted on Windows, the notification step
(lab CA imported in MiniSMO, alarm and file-ready subscriptions active, PM jobs created with an OPERATE token) and
PM on dashboard 04 (265 series) all worked; the geographic dashboard's default base map needed an API key and now
uses OpenStreetMap. Evidence: `tests/interoperability/evidence/2026-12-15-windows-lab-rev8.md`.

## 23.4 Profile 3: the connector alone (run live in this project)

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
`3gpp-fault-mns`, 4 active alarms, 1 managed element, ProvMnS `supported`.

## 23.5 Profile 4: local Prometheus and Grafana without COS

Point a Prometheus at `localhost:8080/metrics` (scrape interval 30 s), add it as a Grafana data source, and import the
JSON files from `dashboards/`. The dashboards use the variables `${prometheusds}` and `${lokids}`; when importing,
choose your data sources for them. Logs: run the connector's output into a file or Promtail/Loki if you want the
event panels. (Not run in this project.)

## 23.6 What each profile cannot show

| Profile | Not demonstrated |
|---|---|
| 1, 2 | multi-node HA (one VM); Ceph |
| 3 | dashboards, alerts, Juju operations |
| 4 | charm, relations, Juju secrets, COS topology labels |

HA failover (two units, Lease) can be shown in profiles 1 and 2 with `juju add-unit` and `ha-mode=kubernetes-lease`,
even on one node, but node failure cannot.

## 23.7 Tearing down

```bash
juju destroy-model smo --no-prompt --destroy-storage
juju destroy-model cos --no-prompt --destroy-storage
multipass delete cos-lab --purge          # on the laptop
```
