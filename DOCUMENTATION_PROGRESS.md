# Documentation progress

Updated: 2026-12-13 (session 3). The handbook is not complete until every row is DONE and the HTML/PDF editions
are built and checked.

## Reference documentation (docs/)

| Document | Status |
|---|---|
| ARCHITECTURE, CONFIGURATION, INSTALLATION, LAB-QUICKSTART, JUJU-DEPLOYMENT, CANONICAL-KUBERNETES, COS-INTEGRATION, SECURITY, HIGH-AVAILABILITY, METRICS-CATALOG (generated), DASHBOARDS, TROUBLESHOOTING, DEMONSTRATION, TEST-REPORT, ROADMAP, ADDING-A-SOURCE | DONE (v1) |
| STANDARDS-MATRIX, MINISMO-071-CAPABILITY-MATRIX, INTEROPERABILITY-GAPS, DATA-SOURCE-MATRIX, MINISMO-STANDARDS-ENHANCEMENT-PROPOSALS | DONE (v1) |
| Automated checks (`tools/check_docs.py`, metrics catalog, dashboards) in CI | DONE |

## Handbook (docs/handbook/)

| # | Chapter | Status | Words (approx.) |
|---|---|---|---|
| 1 | The complete solution from the beginning | DRAFT 1 | 1906 |
| 2 | Canonical portfolio | TODO (needs current product status from official docs) | |
| 3 | Linux fundamentals | TODO | |
| 4 | Python from the beginning (using this code) | TODO | |
| 5 | Async Python and concurrency (100-NF example, the connector's loops) | DRAFT 1 (runnable example with real output) | 1739 |
| 6 | APIs and telecom standards (trace a real FaultMnS request) | DRAFT 1 (real MiniSMO 0.7.1 capture) | 2211 |
| 7 | Internal software architecture | DRAFT 1 | 2540 |
| 8 | Containers and OCI images | TODO — needs a real image build first | |
| 9 | Kubernetes from the beginning | TODO | |
| 10 | Canonical Kubernetes | TODO — needs the lab run | |
| 11 | Juju from zero | TODO — needs the lab run for real outputs | |
| 12 | Developing a Juju charm | TODO | |
| 13 | Pebble | TODO | |
| 14 | COS | TODO — needs the deployed COS version | |
| 15 | Prometheus and OpenMetrics (incl. PromQL exercises) | TODO | |
| 16 | Grafana dashboard engineering | TODO | |
| 17 | Loki, events, logs (LogQL) | TODO | |
| 18 | Ceph | TODO (conceptual unless a Ceph lab is built) | |
| 19 | High availability | DRAFT 1 (uses live MiniSMO 0.7.1/0.7.2 evidence) | 2064 |
| 20 | OpenStack and Sunbeam | TODO (conceptual) | |
| 21 | Security and identity | TODO | |
| 22 | Testing and delivery | TODO | |
| 23 | Laboratory installation (4 profiles) | TODO — LAB-QUICKSTART is profile 1's seed | |
| 24 | Day-two operations | TODO — TROUBLESHOOTING is the seed | |
| 25 | Extending the application | TODO — ADDING-A-SOURCE is the seed | |
| 26 | Customer architecture and interviews (100+ Q&A) | TODO | |
| — | Walkthroughs 1–8 | TODO | |
| — | Quick references (14) | TODO | |
| — | Glossary, index | TODO | |
| — | HTML edition (single file, offline, search, dark mode) | TODO | |
| — | PDF edition | TODO | |

Order of work next sessions: 4 (Python, using this code), 21, 22, 25 (code-based), then deploy the lab and write
8–17, 23, 24 with real outputs, then 2, 3, 18, 20, 26, walkthroughs, references, HTML/PDF build.
