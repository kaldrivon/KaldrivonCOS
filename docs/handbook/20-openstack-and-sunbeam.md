# Chapter 20 — Canonical OpenStack and Sunbeam

**Learning objectives.** Explain what OpenStack provides; describe Canonical OpenStack based on Sunbeam; place
OpenStack and Kubernetes relative to each other in a telco cloud; and know how an SMO and this connector relate to
an OpenStack cloud.

**Key terms:** IaaS, Nova, Neutron, Cinder, Glance, Keystone, Horizon, Octavia, project (tenant), flavor, VNF, CNF,
NFVI, VIM, Sunbeam, `openstack` snap, LTS, SLURP.

This chapter is conceptual; no OpenStack was deployed for this project.

---

## 20.1 What OpenStack is

OpenStack turns a rack of servers into a self-service cloud of virtual machines, networks and disks:

| Service | Provides |
|---|---|
| Keystone | identity, projects, tokens |
| Nova | virtual machines |
| Neutron | virtual networks, routers, security groups |
| Cinder | block volumes |
| Glance | VM images |
| Octavia | load balancers |
| Horizon | web UI |

In ETSI NFV terms, OpenStack is the classic **VIM** for virtualized network functions (VNFs) on an **NFVI**.

## 20.2 Canonical OpenStack (Sunbeam)

Canonical OpenStack is now built on Sunbeam: the OpenStack control plane runs as charms on Kubernetes, and the
`openstack` snap drives the installation from a single node to many. Releases follow upstream OpenStack, twice a
year; 2024.1 was the first Sunbeam-based LTS, 2026.1 (Gazpacho) is the current LTS, and Canonical documents up to
12 years of support for LTS versions under Ubuntu Pro, with skip-level upgrades (SLURP) between them.

Installation follows the official "Get started with OpenStack" tutorial (snap install, node preparation, cluster
bootstrap); the exact commands change between releases, so take them from the tutorial for your track rather than
from this book.

## 20.3 OpenStack and Kubernetes in a telco cloud

| | OpenStack | Kubernetes |
|---|---|---|
| Unit of work | virtual machine | container (pod) |
| Typical workload | VNFs, legacy OSS, SMO components that ship as VMs | CNFs, cloud-native SMO and RIC components, this connector |
| Network model | tenant networks, SR-IOV, provider networks | pod network, Services, Multus for extra interfaces |

Many operators run both: Kubernetes clusters inside OpenStack VMs, or side by side on bare metal. In O-RAN terms,
the O-Cloud can be either, and its management interface toward the SMO is O2 (O2ims for infrastructure inventory and
alarms, O2dms for deployments).

## 20.4 Where this connector fits

The connector does not talk to OpenStack. It watches the SMO through 3GPP and TM Forum interfaces. Two links matter:

- An SMO that exposes O-Cloud alarms and inventory through O2ims could be read by a future adapter (roadmap, GAP-04);
  the connector would then show infrastructure alarms next to network alarms (dashboard 21 is the place).
- OpenStack itself can be observed by COS through its own charms' relations; dashboard 21 (cross-domain) is designed to
  put network-function alarms next to infrastructure metrics from the same Prometheus.

## 20.5 Exercises

1. A VNF on OpenStack raises "Loss of Signal" through the SMO, and its compute host shows high CPU steal in COS. On
   which dashboards would you see each, and how would you correlate them?
2. Explain to a customer why the connector is not an OpenStack monitoring tool, and what is.

## 20.6 Sources

- Canonical OpenStack release cycle: https://canonical.com/openstack/docs/latest/reference/release-cycle-and-supported-versions/
- Canonical OpenStack documentation: https://canonical.com/openstack/docs/latest/
