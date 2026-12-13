# Implementation progress

Updated: 2026-12-13 (session 3). Legend: DONE · PARTIAL · TODO · BLOCKED (reason).

| Phase | Item | Status | Notes |
|---|---|---|---|
| 1 | MiniSMO 0.7.1 interface analysis, gap documents | DONE | docs/STANDARDS-MATRIX, MINISMO-071-CAPABILITY-MATRIX, INTEROPERABILITY-GAPS, DATA-SOURCE-MATRIX, enhancement proposals |
| 2 | Fault: list, counts, reconciliation, notifications, own subscription, crash cleanup | DONE | live-tested |
| 2 | TMF642 as alternative alarm source (list + own hub) | DONE | live-tested |
| — | OAuth 2.0 client credentials | DONE | mock token server only |
| — | Hashed lock file, CycloneDX SBOM, CI checks | DONE | |
| 3 | PM: file data reporting + TS 32.435; VES receiver | DONE | files live-tested; VES fixtures only |
| 3 | PM history backfill (remote write) | TODO | roadmap 0.2 |
| 4 | Inventory TMF639 + ProvMnS allowlist | DONE | live-tested |
| 4 | CM change notifications | TODO | roadmap 0.2 |
| 5 | Prometheus metrics, cardinality limits, structured events | DONE | |
| 5 | OTLP pipeline | TODO | roadmap 0.2 |
| 6 | Dashboards 01, 02, 03, 04, 06, 08, 15, 19, 20, 21 (optional); alert rules | DONE | not rendered in a real Grafana yet |
| 6 | Dashboards 07, 09, 10, 13, 14, 16, 18 | BLOCKED | no standardized source in MiniSMO 0.7.1 (see DASHBOARDS.md) |
| 7 | Rock, Dockerfile, Kubernetes manifests | DONE (written) | image build NOT EXECUTED (no LXD/Docker in dev environment) |
| 8 | Juju charm, COS relations, secrets, TLS, actions | DONE (written + state tests) | charmcraft pack / deploy NOT EXECUTED |
| 9 | Intent reports | DONE | fixtures only |
| 9 | O2ims direct adapter, MDA, R1, A1 | TODO | roadmap 0.3 / GAP-04, GAP-06 |
| 10 | Lease active-standby, pod leader label, graceful shutdown | DONE | Lease tested against a fake API; not on a real cluster |
| 11 | Live interoperability with MiniSMO 0.7.2 (unreleased branch) | DONE | L20–L31; 3 new MiniSMO findings (P11–P13) |
| 4 | ProvMnS SubNetwork enumeration, TMF639 coordinates, dashboard 08 | DONE | live-tested on 0.7.2 |
| 11 | Live interoperability with MiniSMO 0.7.1 | PARTIAL | backend + lab NETCONF NF; Demo Network NFs BLOCKED (not reachable) |
| 12 | Docs, demo script, test report | DONE | |
| 12 | Engineering handbook | PARTIAL | see DOCUMENTATION_PROGRESS.md |

Outstanding dependencies: a VM or machine with LXD/Docker (image build), Juju + Canonical K8s + COS (deployment,
dashboards, Loki labels), reachable MiniSMO Demo Network, `promtool`.
