# Kaldrivon SMO Observability for COS 0.1.0 — Release Notes

First release, 16 December 2026. Charm `smo-observability-k8s` on Charmhub, channel `latest/stable`, revision 3
(image resource revision 1). Revisions up to 20 were published under the earlier name
`kaldrivon-smo-observability-k8s` (same charm; see the user guide to switch). License: Apache 2.0.

## In this release

- **Alarms** from the management system in COS: active alarms by severity and network function, alarm history and
  trends, alert rules for critical alarms and alarm storms. Read through 3GPP TS 28.532 Fault Supervision MnS or
  TM Forum TMF642, chosen automatically.
- **Live alarm notifications** (optional): the connector subscribes to alarm changes; a full alarm list read every
  minute catches anything a notification missed.
- **Performance measurements** from 3GPP measurement files, fetched as soon as they are announced, and from 3GPP
  measurement streams over WebSocket. Both fill the same series.
- **Inventory**: network functions with type, vendor, software version and state; site coordinates on a map.
- **Nine Grafana dashboards** and **fifteen Prometheus alert rules**, delivered through the COS relations; the
  connector's own events and logs in Loki.
- **Read-only by design**: no acknowledging, clearing or configuration changes; certificates always checked; the API
  token kept in a Juju secret.
- **One-command installation** (`install.sh`): a complete evaluation lab on a fresh Ubuntu 24.04 VM, only the
  connector on an existing Juju controller (`--charm-only`), or only the live notifications (`--notifications`).
  Grafana is served over HTTPS.

## Tested

- With Kaldrivon MiniSMO 0.7.2 and its Demo Network, on a Windows laptop with a Multipass VM (Canonical Kubernetes,
  Juju 3.6, COS Lite): installation, alarms, notifications, measurement files and streams, dashboards, logs, token
  change and certificate change; two connector units in active-standby on one machine.
- Live with MiniSMO: VES measurement re-emit and intent reports.

## Not tested yet

- `install.sh --charm-only` on a production cluster (tested on the lab's existing controller with a second
  connector).
- A full machine failure with two connector units in active-standby (tested on one machine: the standby takes
  over within seconds when the active unit's pod goes away).
- Windows Home with VirtualBox.

## Other management systems

Nothing vendor-specific is built in: another vendor's SMO or network management system works if it offers the same
standard interfaces over HTTPS. Paths, OAuth 2.0 login, a company CA, inventory without TMF639 and file download
hosts can all be set (User Guide, section 15). Only MiniSMO has been tested so far.

## Known limits

- MiniSMO produces measurements only for a measurement job (PerfMetricJob). The installer can create one with an
  OPERATE token; the connector never creates jobs itself.
- The first streamed measurements appear about 10 minutes after the job is created.
- When COS serves its pages over HTTPS with its own CA, the connector needs that CA (`receive-ca-cert` relation) to
  send its logs to Loki. The installer sets this up; existing environments need two commands (User Guide, section 5).
