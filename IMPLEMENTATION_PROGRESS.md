# Implementation progress

Updated: 2026-12-16 (0.1.0). Legend: DONE · PARTIAL · TODO · BLOCKED (reason).

| Phase | Item | Status | Notes |
|---|---|---|---|
| 1 | MiniSMO 0.7.1 interface analysis, gap documents | DONE | docs/STANDARDS-MATRIX, MINISMO-071-CAPABILITY-MATRIX, INTEROPERABILITY-GAPS, DATA-SOURCE-MATRIX, enhancement proposals |
| 2 | Fault: list, counts, reconciliation, notifications, own subscription, crash cleanup | DONE | live-tested |
| 2 | TMF642 as alternative alarm source (list + own hub) | DONE | live-tested |
| — | OAuth 2.0 client credentials | DONE | mock token server only |
| — | Hashed lock file, CycloneDX SBOM, CI checks | DONE | |
| 3 | PM: file data reporting + TS 32.435; VES receiver | DONE | files, streams and VES re-emit live-tested (TEST-REPORT L12, L13) |
| 3 | PM history backfill (remote write) | TODO | roadmap 0.2 |
| 4 | Inventory TMF639 + ProvMnS allowlist | DONE | live-tested |
| 4 | CM change notifications | TODO | roadmap 0.2 |
| 5 | Prometheus metrics, cardinality limits, structured events | DONE | |
| 5 | OTLP pipeline | TODO | roadmap 0.2 |
| 6 | Dashboards 01, 02, 03, 04, 06, 08, 15, 19, 20, 21 (optional); alert rules | DONE | rendered in COS Grafana in the lab |
| 6 | Dashboards 07, 09, 10, 13, 14, 16, 18 | BLOCKED | no standardized source in MiniSMO 0.7.1 (see DASHBOARDS.md) |
| 7 | Rock, Dockerfile, Kubernetes manifests | DONE | rock built and published by the release workflow; Dockerfile built and started in CI |
| 8 | Juju charm, COS relations, secrets, TLS, actions | DONE | published on Charmhub as `smo-observability-k8s` (revision 3 on latest/stable, 2026-12-16; earlier revisions as `kaldrivon-smo-observability-k8s`); deployed with COS in the lab |
| 8 | Simple install: `smo-url` with standard-location discovery, `fault.interface: auto`, `trust-producer-certificate`, `install-lab.sh`, Windows lab guide | DONE | live-tested against MiniSMO; `install-lab.sh` run end to end in the lab, `--charm-only` included |
| 9 | Intent reports | DONE | live-tested (TEST-REPORT L14) |
| 9 | O2ims direct adapter, MDA, R1, A1 | TODO | roadmap 0.3 / GAP-04, GAP-06 |
| 10 | Lease active-standby, pod leader label, graceful shutdown | DONE | two-unit failover tested in the lab on one machine (L65) |
| 11 | Live interoperability with MiniSMO 0.7.2 (unreleased branch) | DONE | L20–L42 across commits 0ea55eb, e1246f8, 0241fc0; P1-P14: implemented ones verified, P11 withdrawn |
| 4 | ProvMnS SubNetwork enumeration, TMF639 coordinates, dashboard 08 | DONE | live-tested on 0.7.2 |
| 11 | Live interoperability with MiniSMO 0.7.1 | PARTIAL | backend + lab NETCONF NF; Demo Network NFs BLOCKED (not reachable) |
| 12 | Docs, demo script, test report | DONE | |
| 12 | Engineering handbook | DRAFT 2 IN PROGRESS | 26 chapters, 11 walkthroughs, quick reference, glossary, HTML and PDF build; expanding toward the page target (DOCUMENTATION_PROGRESS.md) |

| 13 | Charmhub public listing readiness (37 criteria) | DONE in the repository | `docs/charmhub-listing-readiness.md`; open: public repository, charm-name decision, stable release |

Outstanding: Charmhub listing (see the readiness document), HA failover with a real node failure (second machine),
image signing. Done since the last update: lab HA failover, `--charm-only`, token and certificate rotation, Dockerfile
build in CI, charm on the uv plugin with lock file and tox commands, integration tests with COS in CI.
