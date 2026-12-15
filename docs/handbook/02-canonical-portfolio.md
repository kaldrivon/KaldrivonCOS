# Chapter 2 — Understanding Canonical and its technology portfolio

**Learning objectives.** Place each Canonical product this project touches on one map; explain what each one does
for a telecom operator; and know which parts the connector depends on and which are only context.

**Key terms:** Ubuntu, LTS, snap, rock, charm, Juju, Charmhub, Canonical Kubernetes, MicroK8s, COS, COS Lite,
Canonical OpenStack (Sunbeam), Ceph / MicroCeph, MAAS, LXD, Multipass, Landscape, Ubuntu Pro.

Product facts in this chapter were checked against Canonical's documentation in December 2026 (sources at the end).
Products change; check the linked pages before you quote a version to a customer.

---

## 2.1 One picture

```text
            operators, NOC, engineers
                      |
   Grafana dashboards, alerts (COS)  <--- telemetry ---  workloads (this connector, network functions, ...)
                      |                                         |
        Juju (models, charms, relations)  -- operates -->  applications on
                      |                                         |
   Canonical Kubernetes / MicroK8s     Canonical OpenStack (Sunbeam)     bare metal / VMs
                      |                         |                              |
          Ceph / MicroCeph (storage)      MAAS (bare metal provisioning)   LXD / Multipass (VMs, labs)
                      |
                    Ubuntu (LTS, Ubuntu Pro for long security maintenance)
```

## 2.2 The products, in the order this project meets them

| Product | What it is | Role here |
|---|---|---|
| **Ubuntu LTS** | the operating system; a long-term-support release every two years | base of the rock (24.04), the charm, the lab VM |
| **snap** | packaged application with its dependencies, auto-updating | how k8s, Juju, charmcraft, rockcraft, Multipass are installed |
| **Multipass** | one command to start an Ubuntu VM on Linux, Windows, macOS | the lab VM (`LAB-QUICKSTART*.md`) |
| **LXD** | system containers and VMs | build environment for charmcraft/rockcraft on a workstation |
| **rock** | an OCI image built with `rockcraft` from Ubuntu packages, with Pebble | the connector's image (chapter 8) |
| **Canonical Kubernetes** | Kubernetes distribution as the `k8s` snap (and charms) with built-in networking, DNS, storage, load balancer | the cluster (chapter 10) |
| **MicroK8s** | Canonical's older lightweight Kubernetes snap, still common at the edge and in labs | an alternative cluster |
| **Juju** | operations engine: deploys and relates **charms**, which run the operations logic | deploys COS and the connector (chapters 11, 12) |
| **Charmhub** | store for charms (and bundles) | where `kaldrivon-smo-observability-k8s` is published |
| **COS / COS Lite** | the Canonical Observability Stack: Prometheus (or Mimir), Loki, Grafana, Alertmanager, Traefik, Catalogue, as charms | receives the connector's metrics, logs, dashboards (chapter 14) |
| **Canonical OpenStack (Sunbeam)** | OpenStack delivered as charms on Kubernetes, installed by the `openstack` snap | context: where VNFs and some SMOs run (chapter 20) |
| **Ceph / MicroCeph** | distributed block, file and object storage | context: storage under OpenStack and Kubernetes (chapter 18) |
| **MAAS** | bare metal provisioning | context: how large clusters get their machines |
| **Ubuntu Pro** | extended security maintenance and support subscription | context: why LTS bases matter to operators |

## 2.3 COS and COS Lite

COS comes in two flavours. **COS Lite** runs a single Prometheus and a single Loki, without tracing, and is meant
for single-node and near-edge use with about 8 GB of memory. **COS** (sometimes called COS HA) scales out: Mimir
for metrics, Loki and Tempo split into coordinator and worker charms, object storage behind them. Both share
Grafana, Alertmanager, Traefik and Catalogue. The connector works with both, because it only speaks the standard
relations (`prometheus_scrape`, `grafana_dashboard`, `loki_push_api`).

## 2.4 Canonical OpenStack

Canonical OpenStack is now based on Sunbeam. OpenStack releases twice a year; 2026.1 (Gazpacho) is an LTS release,
and Canonical documents up to 12 years of support for LTS versions under Ubuntu Pro. For this project it is
context: a telecom cloud running network functions or an SMO is often OpenStack underneath, and the questions in
chapter 26 assume you can explain where OpenStack ends and Kubernetes begins.

## 2.5 Why this stack for an SMO connector

- **One way to operate everything.** The same `juju deploy`, `juju integrate`, `juju status` works for COS, the
  connector and (with Sunbeam) the cloud under it.
- **Relations instead of glue.** Scrape targets, dashboards, log forwarding and certificates are set up by relating
  applications, not by editing Prometheus and Grafana configuration by hand.
- **Long support windows.** Operators keep platforms for years; LTS bases and Ubuntu Pro match that.
- **Open source end to end.** No licence step between a lab and production.

## 2.6 What the connector does not need

It does not need OpenStack, Ceph or MAAS. A single Ubuntu VM with Canonical Kubernetes, Juju and COS Lite is a
complete installation (chapter 23); the connector can also run as a plain process with no Kubernetes at all.

## 2.7 Exercises

1. Which products from the table appear in `deployment/lab/install-lab.sh`, and in which step?
2. Explain to a colleague, in three sentences, the difference between a snap, a rock and a charm.
3. A customer runs COS (not Lite) with Mimir. What changes for the connector? (Answer: nothing in the connector;
   the scrape relation goes to the COS metrics endpoint instead of Prometheus.)

## 2.8 Sources

- COS components and flavours: https://documentation.ubuntu.com/observability/latest/reference/cos-components/ ,
  https://documentation.ubuntu.com/observability/latest/explanation/overview/what-is-cos/
- Canonical OpenStack release cycle: https://canonical.com/openstack/docs/latest/reference/release-cycle-and-supported-versions/
- Canonical Kubernetes: https://documentation.ubuntu.com/canonical-kubernetes/
- Juju and charms: https://canonical.com/juju/docs
