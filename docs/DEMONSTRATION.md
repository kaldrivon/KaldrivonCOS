# Demonstration (10–15 minutes)

Shows only what is implemented and tested. Two variants: **live** (MiniSMO 0.7.1 + lab) and **fixture-based**
(no MiniSMO; clearly labelled as synthetic).

## Live variant

Preparation (before the audience): LAB-QUICKSTART steps 1–7 done; MiniSMO running with the Demo Network on, or with
one lab NF; Grafana open; a terminal in the VM.

| Min | Step | Command / view | Say |
|---|---|---|---|
| 0 | Cluster | `sudo k8s status`; `sudo k8s kubectl get nodes` | Canonical Kubernetes, one node in the lab |
| 1 | Juju | `juju models`; `juju status -m cos` | COS Lite: Prometheus, Loki, Grafana, Alertmanager as charms |
| 2 | MiniSMO | MiniSMO UI, *NETWORK > Network Functions* | Runs outside Kubernetes, on its own machine |
| 3 | Connector | `juju status -m smo --relations` | One charm, three relations to COS, nothing MiniSMO-specific in it |
| 4 | Discovery | `juju run kaldrivon-smo-observability-k8s/0 discover-capabilities` | Which standards the SMO offers, found at run time |
| 5 | Dashboards | Grafana → 20 Standards and Interface Availability, then 01 Overview | Arrived through the `grafana-dashboard` relation |
| 6 | Inventory | 06 Network Function Inventory | From TM Forum TMF639 + 3GPP ProvMnS |
| 7 | Performance | 04 RAN Performance, pick a measurement | TS 32.435 files via the 3GPP file data reporting MnS |
| 8 | Alarm | MiniSMO Demo Network: **RAISE TEST ALARM…** on DEMO-O-DU | |
| 9 | See it | 02 Fault Management: count + Loki lifecycle line | Polling or notification, both via TS 28.532 |
| 10 | Clear | Clear it in MiniSMO's demo environment | The connector never clears alarms itself |
| 11 | Lifecycle | 02 and 03: `alarm.cleared`, time to clear | |
| 12 | Infra | 21 Cross-Domain (if enabled) | Time correlation, not root cause |
| 13 | Recovery | `sudo k8s kubectl -n smo delete pod kaldrivon-smo-observability-k8s-0`; watch 19 Connector Health | Pod back in seconds, state rebuilt from the SMO, no double counting |
| 14 | Honesty slide | `docs/INTEROPERABILITY-GAPS.md` | What the standards / MiniSMO do not offer yet, and the proposals |

Note: the Demo Network's NFs were not reachable from the development environment, so steps 8–11 with
DEMO-O-DU are not yet verified (TEST-REPORT L15). With a lab NETCONF device the same flow was verified.

## Fixture-based variant (no MiniSMO)

Everything shown is **SYNTHETIC**. Run the mock producer and the connector locally:

```bash
pip install -r requirements.lock && pip install --no-deps . && pip install pytest pytest-asyncio
python3 -m pytest tests/integration -v          # the flows: discovery, alarms, notifications, PM, inventory
```

Show the test names and the metrics they assert; explain that mock results are not interoperability evidence.
