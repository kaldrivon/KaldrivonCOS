# Documentation progress

Updated: 2026-12-16 (session 5). The handbook is not complete until every row is DONE and the HTML/PDF editions
are built and checked.

## Reference documentation (docs/)

| Document | Status |
|---|---|
| ARCHITECTURE, CONFIGURATION, INSTALLATION, LAB-QUICKSTART, JUJU-DEPLOYMENT, CANONICAL-KUBERNETES, COS-INTEGRATION, SECURITY, HIGH-AVAILABILITY, METRICS-CATALOG (generated), DASHBOARDS, TROUBLESHOOTING, DEMONSTRATION, TEST-REPORT, ROADMAP, ADDING-A-SOURCE | DONE (v1) |
| STANDARDS-MATRIX, MINISMO-071-CAPABILITY-MATRIX, INTEROPERABILITY-GAPS, DATA-SOURCE-MATRIX, MINISMO-STANDARDS-ENHANCEMENT-PROPOSALS | DONE (v1) |
| Automated checks (`tools/check_docs.py`, metrics catalog, dashboards) in CI | DONE |

## Handbook (docs/handbook/)

| # | Chapter | Status | Basis | Words |
|---|---|---|---|---|
| 1 | The complete solution from the beginning | DRAFT 1 | code + live | 1894 |
| 2 | Understanding Canonical and its technology portfolio | DRAFT 1 | conceptual, cited | 843 |
| 3 | Linux fundamentals required for this project | DRAFT 2 | commands; lab lessons | 1703 |
| 4 | Python programming from the beginning | DRAFT 1 | code, real outputs | 2139 |
| 5 | Asynchronous Python and concurrent applications | DRAFT 1 | code, real outputs | 1782 |
| 6 | Understanding APIs and telecom standards | DRAFT 1 | live capture | 2268 |
| 7 | The connector's internal software architecture | DRAFT 1 | code | 2745 |
| 8 | Containers and OCI images | DRAFT 2 | code; release facts | 1126 |
| 9 | Kubernetes from the beginning | DRAFT 2 | manifests; lab output | 1750 |
| 10 | Canonical Kubernetes | DRAFT 2 | lab output (LB incident, NodePort) | 1833 |
| 11 | Juju from zero | DRAFT 2 | lab output (status, actions, hook failure) | 3371 |
| 12 | Developing a Juju charm | DRAFT 1 | code, state tests | 1266 |
| 13 | Understanding Pebble | DRAFT 2 | code; lab output | 1075 |
| 14 | Canonical Observability Stack | DRAFT 2 | lab output; HTTPS and CA | 1190 |
| 15 | Prometheus and OpenMetrics | DRAFT 2 | code; lab counters | 1401 |
| 16 | Grafana dashboard engineering | DRAFT 2 | code; rendered in the lab | 1035 |
| 17 | Loki, events and logs | DRAFT 2 | lab: labels, Explore, TLS fault | 1087 |
| 18 | Ceph and distributed storage | DRAFT 1 | conceptual, cited | 530 |
| 19 | High availability and redundancy | DRAFT 1 | code + live | 2035 |
| 20 | Canonical OpenStack and Sunbeam | DRAFT 1 | conceptual, cited | 529 |
| 21 | Security and identity | DRAFT 1 | code + live | 1797 |
| 22 | Testing and software delivery | DRAFT 1 | code + CI | 1624 |
| 23 | Complete laboratory installation | DRAFT 2 | profile 2 run end to end; profile 3 live | 2424 |
| 24 | Day-two operations and troubleshooting | DRAFT 2 | lab cases | 1733 |
| 25 | Extending the application independently | DRAFT 1 | code + git history | 1384 |
| 26 | Customer architecture and technical interviews | DRAFT 1 | synthesis | 2176 |
| — | Walkthroughs W1-W11 | DRAFT 2 (W1, W2, W4, W5, W7 run in development; W3, W8, W9, W10, W11 in the lab; W6 not yet) | | 933 |
| — | Quick references Q1-Q14 | DRAFT 1 | | 567 |
| — | Glossary | DRAFT 1 | | 480 |
| — | HTML edition (single file, offline, search, dark mode) | BUILT | `python tools/build_handbook.py` | |
| — | PDF edition | BUILT (A4, about 90 pages) | wkhtmltopdf from the print HTML | |

Total: about 45k words. This is a complete first draft, **not** the 250-400 page target of the original plan:
the target needs roughly three times the text. Planned expansion, in order:

1. Run the lab (Windows or Mint profile) and replace every "not yet captured" / "(verify)" with real output and
   screenshots (chapters 8-11, 13, 14, 16, 17, 23, walkthroughs W3, W6, W8).
2. Deepen chapters 3, 9, 10, 11 with step-by-step exercises and their real output.
3. Add worked examples per standard to chapter 6 (ProvMnS scoped read, TMF639 page, PM file) from the evidence files.
4. Expand chapter 26 with architecture diagrams per customer type.
5. Render Mermaid diagrams to SVG for the HTML/PDF editions (needs a Mermaid renderer in the build).
