# Building a Telecom Observability Platform with Python, Canonical Kubernetes, Juju and COS

*A practical engineering guide using the Kaldrivon SMO Observability Connector*

Janos Korognai / Kaldrivon

This handbook explains the connector in this repository, from first principles to operating it. It is written for
telecom engineers who know OSS, FCAPS and SMO well and are new to Python services, Kubernetes, Juju and
observability tooling. It describes the code as it is; where something is planned rather than built, the text says
so.

Status: **draft 1, all chapters written**. Chapters 1, 4-7, 12, 13, 15-17, 19, 21, 22 and 25 are based on the code
and on live tests against MiniSMO. Chapters 8-11, 14, 23 and 24 give commands and expected results for the lab;
real output from a running cluster is still to be added (marked "not yet captured" where it applies). Chapters 2,
18 and 20 are conceptual and cite Canonical's documentation. Progress: [`DOCUMENTATION_PROGRESS.md`](../../DOCUMENTATION_PROGRESS.md).

Editions: Markdown (this folder), single-file HTML and PDF built with `python tools/build_handbook.py`
(output goes to a dist folder next to the chapters; it is not committed).

| # | Chapter |
|---|---|
| 1 | [The complete solution from the beginning](01-the-complete-solution.md) |
| 2 | [Understanding Canonical and its technology portfolio](02-canonical-portfolio.md) |
| 3 | [Linux fundamentals required for this project](03-linux-fundamentals.md) |
| 4 | [Python programming from the beginning](04-python-from-the-beginning.md) |
| 5 | [Asynchronous Python and concurrent applications](05-async-python-and-concurrency.md) |
| 6 | [Understanding APIs and telecom standards](06-apis-and-telecom-standards.md) |
| 7 | [The connector's internal software architecture](07-internal-architecture.md) |
| 8 | [Containers and OCI images](08-containers-and-oci-images.md) |
| 9 | [Kubernetes from the beginning](09-kubernetes-from-the-beginning.md) |
| 10 | [Canonical Kubernetes](10-canonical-kubernetes.md) |
| 11 | [Juju from zero](11-juju-from-zero.md) |
| 12 | [Developing a Juju charm](12-developing-a-juju-charm.md) |
| 13 | [Understanding Pebble](13-pebble.md) |
| 14 | [Canonical Observability Stack](14-cos.md) |
| 15 | [Prometheus and OpenMetrics](15-prometheus-and-openmetrics.md) |
| 16 | [Grafana dashboard engineering](16-grafana-dashboard-engineering.md) |
| 17 | [Loki, events and logs](17-loki-events-and-logs.md) |
| 18 | [Ceph and distributed storage](18-ceph-and-distributed-storage.md) |
| 19 | [High availability and redundancy](19-high-availability.md) |
| 20 | [Canonical OpenStack and Sunbeam](20-openstack-and-sunbeam.md) |
| 21 | [Security and identity](21-security-and-identity.md) |
| 22 | [Testing and software delivery](22-testing-and-delivery.md) |
| 23 | [Complete laboratory installation](23-laboratory-installation.md) |
| 24 | [Day-two operations and troubleshooting](24-day-two-operations.md) |
| 25 | [Extending the application independently](25-extending-the-application.md) |
| 26 | [Customer architecture and technical interviews](26-customer-architecture-and-interviews.md) |
| — | [End-to-end walkthroughs W1-W11](walkthroughs.md) |
| — | [Quick reference Q1-Q14](quick-reference.md) |
| — | [Glossary](glossary.md) |
