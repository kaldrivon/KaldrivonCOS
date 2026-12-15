# Chapter 26 — Customer architecture and technical interviews

**Learning objectives.** Present the connector's architecture to a customer in five minutes; adapt it to typical
operator environments; and answer the technical questions that come up in customer meetings and interviews.

---

## 26.1 The five-minute customer story

1. **Problem.** The NOC watches the SMO's own screens, the platform team watches Grafana, and nobody sees both.
   Every vendor SMO has its own GUI.
2. **Approach.** A small read-only connector reads the SMO through the standards it already publishes (3GPP TS
   28.532 fault, provisioning and file data reporting; TM Forum TMF639 and TMF642; ONAP VES), normalizes the data
   and hands it to the observability stack the operator already runs (COS: Prometheus, Loki, Grafana,
   Alertmanager).
3. **Why it is safe.** It cannot change the network: one guarded HTTP client, GET only, plus its own subscription.
   TLS verification cannot be turned off; secrets never appear in logs.
4. **Why it is cheap to run.** One process, about 50 MB, deployed and related with Juju in minutes; one address
   (`smo-url`) and a token to configure.
5. **Proof.** Live-tested against Kaldrivon MiniSMO 0.7.1 and 0.7.2; the tests found 17 interoperability gaps, and
   most were fixed in MiniSMO within days through standards-based proposals.

## 26.2 Reference architectures

| Customer situation | Shape |
|---|---|
| Lab or single site | one VM: Canonical Kubernetes, Juju, COS Lite, one connector per SMO |
| Operator with existing COS | connector models next to existing models; cross-model relations to the central COS |
| Operator with its own Prometheus/Grafana (no Juju) | connector as a Kubernetes Deployment (manifests) or a plain service; Prometheus scrapes `/metrics`; dashboards imported |
| Several SMOs / vendors | one connector per SMO (`source-id` each); dashboards filter by `source` |
| Strict security zone | connector in the OSS zone, outbound HTTPS to the SMO only; notifications optional (needs inbound HTTPS from the SMO) |
| HA | two units, Lease-based active-standby; polling keeps state correct after failover |

## 26.3 Questions and answers

### Standards and scope

1. **Which standards does it read?** 3GPP TS 28.532 (Fault Supervision, Provisioning reads, file data reporting),
   TS 32.435 PM XML, TS 28.312 intent reports, TM Forum TMF639 and TMF642 v4, ONAP VES 7.x.
2. **Why not the SMO's own REST API?** It differs per vendor and version; standards make the connector reusable
   and turn deviations into findings the vendor can fix.
3. **Does it do full FCAPS?** It observes F, C (inventory/state reads) and P; it does not configure, account or
   administer security. It is an observability connector, not an OSS.
4. **Does it support O-RAN O1 directly?** No; it reads the SMO, which collects O1 from the NFs. Reading NFs directly
   would bypass the SMO's role.
5. **What about A1 and R1?** Not read in 0.1.0; it never creates or changes A1 policies (roadmap: read-only views).
6. **O2ims?** Roadmap (GAP-04): O-Cloud inventory and alarms through O2ims when an SMO offers it.
7. **What if a vendor deviates from the standard?** The capability shows `invalid`; capture a sample, compare with the
   OpenAPI, report to the vendor. No vendor branches in the core.
8. **Which TMF642 version?** v4.0.0; ids are integers there (and strings in v5); both are accepted.
9. **How does it find interfaces?** From `smo-url` it tries the standard locations, keeps what answers, drops what
   says "not offered".
10. **Why both 3GPP and TM Forum?** RAN-oriented SMOs publish 3GPP MnS; IT/OSS-oriented systems publish TM Forum.
    The connector maps both into one alarm model.

### Fault management

11. **How does it stay correct if notifications are lost?** Every poll interval it reads the full alarm list and
    reconciles; differences are applied and counted as corrections.
12. **What does a correction mean?** The list showed something no notification told us; usually timing, sometimes a
    producer bug (GAP-15/16/17 were found this way).
13. **Duplicate notifications?** Detected by type, alarm id, event time and notification id; counted, not applied.
14. **Out-of-order notifications?** Older than the alarm's current state: ignored and counted; a clear always wins.
15. **A raise that arrives after its clear?** Counted `out_of_order` (or `late`); never re-opens a cleared alarm.
16. **A raise that already says CLEARED?** Treated as the clear (connector guard; MiniSMO fixed the cause, P14).
17. **What happens on restart?** One list read rebuilds the state as `initial_sync`; no false "new alarm" storm.
18. **Does it acknowledge or clear alarms?** Never. The HTTP guard refuses those requests.
19. **Can it alert on every alarm?** It could, but should not: the SMO already does. Rules alert on aggregates.
20. **How do I see one alarm's history?** Loki: events with its `alarmId`.
21. **Alarm counts per NF without cardinality problems?** The `nf` label is the ManagedElement DN only.
22. **Time to clear / acknowledge?** Histograms from the lifecycle (`smo_alarm_time_to_clear_seconds`).
23. **Alarm storms?** Rate of `alarm.new` (excluding initial sync) over 10 minutes; example threshold 50.
24. **Polling interval?** Default 60 s; with notifications it can be several minutes.
25. **What if the SMO has no alarmCount?** The exporter counts the list (TMF642 has no count resource).

### Performance management

26. **How does PM arrive?** TS 28.532 file data reporting: the connector lists files (and, with `pm-subscribe`, gets
    notifyFileReady for each new one), fetches the TS 32.435 XML and parses it. With `pm-streaming` it also accepts
    TS 28.532 performance streams (GPB units over a WebSocket). In every case an operator-created PerfMetricJob on the
    SMO decides what is measured; the connector never creates jobs.
27. **Or pushed?** VES 7.x measurement events to the connector's receiver.
28. **Why not export every counter?** Cardinality: series are capped, allowlists and per-object labels are configurable.
29. **A counter is missing in a file?** Nothing exported; "No data", never zero.
30. **Files on another host?** Fetched only from the MnSRoot host or hosts the operator allows (the token would go there).
31. **Gzip bombs, XML attacks?** Size limits before and after decompression; `defusedxml`.
32. **Measurement names?** As the producer sends them; O-RAN or TS 28.552 names give the best dashboards.
33. **PM history backfill?** Not in 0.1.0 (roadmap: remote write).
34. **PRB utilisation alert?** Only for producers using TS 28.552 names and percent units.
35. **Granularity?** Whatever the producer's job uses; the connector keeps the period end time.

### Inventory and intents

36. **Inventory source?** TMF639 resources and/or scoped ProvMnS reads of SubNetworks (TS 28.622 containment).
37. **Which attributes?** An allowlist (states, versions, types); no bulk configuration copy.
38. **Map view?** TMF639 `place` with TMF675 GeographicLocation points (dashboard 08).
39. **Operational state?** Exported as 1/0 per element; alert when disabled for 5 minutes.
40. **Intents?** TS 28.312 IntentReports read over ProvMnS; fulfilment and per-target values exported.

### Security

41. **What credentials does it need?** A read-only token (or OAuth client), plus subscribe rights if notifications are on.
42. **OAuth 2.0?** Client credentials grant; token cached until 30 s before expiry; one refresh after a 401.
43. **mTLS?** Supported (client certificate and key as secrets).
44. **Self-signed SMO certificates?** Trust on first use with fingerprint confirmation (action or CLI); never "accept any".
45. **Where are secrets stored?** Juju secrets or Kubernetes Secrets, mounted as 0600 files; never in config or logs.
46. **How do you prove it is read-only?** Code (guarded client), tests for each forbidden method, a read-only token in
    the SMO, and the SMO's own audit log.
47. **Callback security?** HTTPS, random path secret per subscription, constant-time comparison.
48. **Supply chain?** Hash-pinned dependencies, CycloneDX SBOM, Ubuntu-based rock, non-root.
49. **Network exposure?** Outbound HTTPS to the SMO; inbound only for notifications/VES, optional.
50. **Vulnerability handling?** Private report to the maintainer (`SECURITY.md`).

### Platform: Kubernetes, Juju, COS

51. **Why Juju?** Relations wire scrape jobs, dashboards, logs and certificates without manual configuration; same tool for COS.
52. **Without Juju?** Kubernetes manifests or a plain process; dashboards imported into any Grafana.
53. **What is a charm?** Operations code that reconciles the application with its Juju configuration and relations.
54. **What is Pebble?** The service manager in each charmed container: layers, health checks, restarts, log forwarding.
55. **What is a rock?** An OCI image built from Ubuntu packages with rockcraft, with Pebble as entrypoint.
56. **COS vs COS Lite?** Lite: single Prometheus and Loki, about 8 GB; COS: scalable Mimir/Loki/Tempo with object storage.
57. **How do metrics get to Prometheus?** The `metrics-endpoint` relation tells Prometheus to scrape every unit.
58. **And dashboards?** The `grafana-dashboard` relation ships JSON; Grafana provisions it.
59. **Logs?** The `logging` relation; Pebble forwards stdout to Loki.
60. **Juju topology labels?** COS adds model/application/unit labels to all telemetry.
61. **How do you upgrade?** `juju refresh` to a channel or revision; no state migration.
62. **Channels?** edge (every release), beta (lab-verified), candidate, stable.
63. **Resource?** The OCI image attached to a charm revision (`connector-image`).
64. **What does `--trust` do here?** Lets the charm manage the Lease and pod label for HA.
65. **Single-node lab requirements?** 4 vCPU, 10 GB RAM, 60 GB disk for the VM.
66. **Windows laptop?** Multipass VM (Hyper-V or VirtualBox), then the same script.
67. **Why not WSL?** Possible, but snap/Kubernetes conflicts with Docker Desktop and harder networking.
68. **Canonical Kubernetes features used?** local-storage, load-balancer (L2), plus default network and DNS.
69. **Multiple SMOs in one model?** Yes, one application per SMO with different names and `source-id`s.
70. **Can COS be elsewhere?** Yes, cross-model or cross-controller offers.

### High availability and resilience

71. **HA model?** Active-standby with a Kubernetes Lease; the standby exports only uptime.
72. **Failover time?** About one lease duration plus one poll; polling re-establishes the alarm state.
73. **Split brain?** Optimistic concurrency on the Lease prevents two leaders writing; it is not fencing (a frozen leader
    may act until its lease expires; duplicates are idempotent).
74. **Notifications during failover?** The callbacks Service follows the leader label; the new leader re-subscribes;
    anything missed is reconciled.
75. **Crash with a subscription open?** The URL is kept in `state_dir`; the next start deletes the orphan (own subscriptions only).
76. **SMO restart?** Interfaces go `unreachable`, back-off with jitter, recovery on the next success; `notifyAlarmListRebuilt` triggers a full read.
77. **Slow SMO?** Timeouts per request, bounded concurrency; one slow call never blocks the others.
78. **Back-off strategy?** Exponential with jitter, capped.
79. **Where is state?** In the SMO; the connector is rebuildable from one list read.
80. **Data loss on connector loss?** None in the SMO; a gap in Prometheus samples for the outage.

### Testing and delivery

81. **How was it tested?** Unit, mock-producer integration, resilience, charm state tests, live runs (L1-L42).
82. **Why live tests if you have mocks?** Mocks share the author's misreadings; live runs found every real bug.
83. **CI?** One GitHub Actions job: tests, generated-file drift checks, docs references, SBOM.
84. **Release?** Tag or manual run: pack rock and charm, upload, attach image, release to a channel.
85. **What is not verified yet?** End-to-end deployment with COS on a real cluster; Grafana rendering; HA on real nodes.
86. **How do you report results?** Every PASS has evidence; NOT EXECUTED is a valid result with a reason.
87. **Which bugs did live tests find?** Missing dnPrefix, callback trust, id reuse, unordered/late notifications, wrong
    content in a raise; all fixed or mitigated.
88. **How do you avoid regressions?** A test per bug before the fix.
89. **How long does CI take?** About two minutes.
90. **Can a customer re-run the tests?** Yes: `pytest` and the evidence procedure against their own SMO.

### Design and extension

91. **Why Python?** Fast to integrate, the same language as charms, strong HTTP/async libraries.
92. **Why asyncio?** Hundreds of concurrent requests in one process without threads; one hung SMO call never blocks others.
93. **Why Pydantic?** Strict validation of every configuration key; typos fail at start-up.
94. **How do I add a vendor?** Configuration only, if it offers the standards.
95. **How do I add a standard?** New adapter with the same contract, probe, mock routes, tests, evidence (chapter 25).
96. **Why not store alarms in a database?** The SMO is the system of record; Loki keeps the history of changes.
97. **OpenTelemetry?** Roadmap: OTLP export of events; metrics stay Prometheus.
98. **Why no alarm ids in labels?** Unbounded cardinality would overload Prometheus.
99. **Why does missing PM not show as zero?** A false zero hides outages.
100. **What would you do first at a new customer?** `smo-observability check` against their SMO, read the capability
     list, compare with their standards claims, then plan.
101. **What is the biggest risk in production?** A token with write rights; ask the SMO for a read-only scope.
102. **What is the next feature you would build?** O2ims inventory/alarms and heartbeat supervision of the SMO itself.

## 26.4 Interview drill

Pick ten questions at random, answer each in under a minute without notes, then check against the chapters cited.
Repeat until every answer names a mechanism (a file, a metric, a standard clause), not just a claim.
