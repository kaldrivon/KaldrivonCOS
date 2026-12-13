# MiniSMO 0.7.1 capability matrix (northbound, as seen by an external consumer)

Scope: what an external observability consumer can read from Kaldrivon MiniSMO 0.7.1 through **published,
standardized** northbound interfaces. Evidence was taken from the MiniSMO source at commit `a68d4d4`
(2026-12-09, functionally 0.7.1: its unreleased-changes file is empty and the commit only changes GitHub links),
the 0.7.1 release notes and the User Guide. Internal knowledge was used to *find* the interfaces; the connector
itself only uses the HTTP resources listed here.

All northbound resources below live on MiniSMO's **northbound listener** (off by default, HTTPS, its own port,
set in *TOOLS > Northbound*). Authentication is an RFC 6750 bearer token: a MiniSMO API token (READ / OPERATE /
CHANGE scope) or, for R1 APIs, a CAPIF OAuth 2.0 access token (client-credentials grant).

Classification legend: see `STANDARDS-MATRIX.md`.

**0.7.2 note:** the unreleased 0.7.2 branch (commit 0ea55eb) closes several gaps below; status per gap and live
results: `INTEROPERABILITY-GAPS.md` (top table) and `TEST-REPORT.md` section 2b. This matrix stays the 0.7.1
baseline.

## Interfaces MiniSMO 0.7.1 exposes northbound

| # | Interface | Base path in 0.7.1 | Spec family | Read ops the connector can use | Push / subscription | Classification |
|---|---|---|---|---|---|---|
| 1 | 3GPP Fault Supervision MnS (REST) | `/3GPPManagement/FaultSupervisionMnS/v1800` | 3GPP TS 28.532 (FaultMnS OpenAPI) | `GET /alarms` (filters `alarmAckState`, `baseObjectInstance`), `GET /alarms/alarmCount` | `POST /subscriptions` (needs **OPERATE** token), notifications POSTed to `consumerReference`: notifyNewAlarm, notifyChangedAlarm, notifyClearedAlarm, notifyAckStateChanged, notifyComments | VERIFIED_SUPPORTED (see TEST-REPORT) |
| 2 | 3GPP Provisioning MnS reads | `/3GPPManagement/ProvMnS/v1800/<DN as path>` | TS 28.532 ProvMnS, TS 32.158, NRM TS 28.622/28.541 | `GET` with `scopeType` BASE_ONLY/BASE_ALL/BASE_NTH_LEVEL/BASE_SUBTREE, `scopeLevel`, `attributes` | `NtfSubscriptionControl` (PUT under a DN) for notifyMOICreation/Deletion/AttributeValueChanges; `HeartbeatControl` (TS 28.622 4.3.21) | PARTIALLY_SUPPORTED — reads need a known DN; there is no standard "list all ManagedElements" root resource in 0.7.1 (see GAP-01) |
| 3 | 3GPP file data reporting MnS | `/3GPPManagement/fileDataReportingMnS/v1800` | TS 28.532 file data reporting | `GET /files?fileDataType=Performance\|Analytics&beginTime&endTime` → FileInfo with `fileLocation` | `POST /subscriptions` → notifyFileReady | PARTIALLY_SUPPORTED — files exist only after an export is produced (see GAP-03) |
| 4 | PM measurement files | URL from `fileLocation` (`/3GPPManagement/files/<name>`) | TS 32.435 XML, names per TS 32.432 | `GET` the file | — | DOCUMENTED_NOT_VERIFIED for live content (parser verified on fixtures) |
| 5 | VES re-emit of PM (MiniSMO → collector) | Collector URL set in MiniSMO | ONAP VES Event Listener 7.2.1 (open-source spec) | — | MiniSMO POSTs one `measurement` event per external NF per period (5/15/30/60 min), HTTPS only, optional HTTP Basic | DOCUMENTED_NOT_VERIFIED (receiver verified on fixtures) |
| 6 | TMF642 Alarm Management v4.0.0 | `/tmf-api/alarm/v4` | TM Forum Open API | `GET /alarm`, `GET /alarm/{id}` | `POST /hub` (AlarmCreateEvent, AlarmStateChangeEvent, AlarmAttributeValueChangeEvent) | VERIFIED_SUPPORTED as alarm source (TEST-REPORT L17–L19); `id` is a JSON number where TMF642 defines a string (GAP-14) |
| 7 | TMF639 Resource Inventory v4 | `/tmf-api/resourceInventoryManagement/v4` | TM Forum Open API | `GET /resource` (NFs as LogicalResource with `distinguishedName`, hardware as PhysicalResource) | `POST /hub` (ResourceStateChangeEvent) | VERIFIED_SUPPORTED as NF list source (see TEST-REPORT) |
| 8 | TMF628 Performance Management v5.0.0 | `/tmf-api/performance/v5` | TM Forum Open API | `GET performanceMeasurement`, `GET measurementCollectionJob` | job creation (`POST measurementCollectionJob`) is a write | DOCUMENTED_NOT_VERIFIED — not used in 0.1.0 (would need the connector to own a job) |
| 9 | RESTCONF | `/restconf`, `/.well-known/host-meta` | RFC 8040, RFC 7951, RFC 8528 mount | `GET …/network-topology:network-topology/topology=topology-netconf[/node=<NF>/yang-ext:mount/…]` | none | DOCUMENTED_NOT_VERIFIED — note the `network-topology` module is the OpenDaylight-style draft model, **not** RFC 8345 `ietf-network`; not used in 0.1.0 |
| 10 | Intent (TS 28.312 V18.7.0) | ProvMnS `…/IntentHandlingFunction=<id>/IntentReport=<id>` | 3GPP TS 28.312 | `GET` IntentReport (fulfilmentStatus per intent, expectation, target) | notifyMOIAttributeValueChanges via NtfSubscriptionControl | PARTIALLY_SUPPORTED — no list operation; the connector reads configured IntentReport DNs |
| 11 | MDA (TS 28.104) | ProvMnS `…/MDAFunction=<id>[/MDARequest=<id>]`, `…/MDAReport=<id>`; files with fileDataType Analytics | 3GPP TS 28.104 | `GET` | notifyFileReady (Analytics) | DOCUMENTED_NOT_VERIFIED — not used in 0.1.0 |
| 12 | Streaming data reporting | MiniSMO connects out to a consumer's StreamingDataReportingMnS | TS 28.532 11.5 / 12.5.1 | — | only for PerfMetricJobs on NFs with `streamTarget` (needs writing a job to an NF) | UNSUPPORTED for this connector (would require network configuration changes) |
| 13 | R1 (CAPIF, DME, A1 policy mgmt, AI/ML registry, RAN OAM) | `/service-apis/`, `/data-*`, `/a1-policy-management/`, … | O-RAN R1AP / R1TP, 3GPP TS 29.222 CAPIF | data jobs, discovery, A1 policy reads for the invoker | R1 data jobs push | DOCUMENTED_NOT_VERIFIED — needs CAPIF onboarding (a write); deferred, see GAP-06 |
| 14 | Audit/security syslog forward | MiniSMO → SIEM | RFC 5424 over RFC 5425 TLS | — | one message per audit entry, JSON in MSG | DOCUMENTED_NOT_VERIFIED; transport standard, message content MiniSMO-specific (see GAP-08) |
| 15 | TMF621 trouble tickets | MiniSMO → ticketing system | TM Forum TMF621 | — | creates tickets from alarm rules | NOT_APPLICABLE (MiniSMO is the consumer) |

## Interfaces deliberately **not** used

| Resource | Why |
|---|---|
| `/api/v1/*` (health, nfs, alarms, kpis, topology, inventory/export, …) | MiniSMO's own product API, no published standard behind it. Forbidden by the project's standards-first rule. |
| `/3GPPManagement/pm-exports`, `/3GPPManagement/pm-exports/subscriptions` | Under the 3GPP root but **not** a 3GPP-defined resource; it is MiniSMO's own export trigger. |
| Web UI, database, application files | Forbidden. |
| O2ims / O2dms | MiniSMO is an O2ims **consumer** of its O-Clouds; it does not re-expose O2 northbound. See GAP-04. |
| A1-P / A1-EI / A1-ML on the northbound listener | These are MiniSMO acting as A1 producer *toward Near-RT RICs* (or RIC callbacks). An observability tool is not a Near-RT RIC. |
| VES collector of MiniSMO | Southbound: NFs send VES to MiniSMO. |

## Per-domain availability (summary)

| Domain | Available standardized source in 0.7.1 | Connector 0.1.0 |
|---|---|---|
| Fault management | FaultSupervisionMnS (poll + notifications), TMF642 | Implemented: either, by configuration |
| Performance | TS 32.435 files via file data reporting (when exported), VES re-emit (push), TMF628 (own job) | Implemented: file data reporting + TS 32.435, VES measurement receiver |
| Inventory | TMF639 (NF list), ProvMnS per DN | Implemented: TMF639 list + ProvMnS BASE_ONLY reads with allowlist |
| Configuration | ProvMnS per DN, RESTCONF mount | Partially: allowlisted ManagedElement attributes |
| Topology | ProvMnS containment, TMF639 `isContainedIn` | Not in 0.1.0 dashboards (no standard relationship data beyond containment) |
| Geography | NF site latitude/longitude exists in MiniSMO but is **not** exposed in any standard northbound read found | Unsupported (GAP-05) |
| O-Cloud / O2 | Not exposed northbound | Optional direct O2ims consumer — design only (GAP-04) |
| Non-RT RIC / R1 | R1 with CAPIF onboarding | Deferred (GAP-06) |
| A1 | Only via R1 a1-policy-management after onboarding | Deferred (GAP-06) |
| Intent | IntentReport by DN | Implemented (configured DNs) |
| MDA | MDAReport by DN, Analytics files | Deferred |
| Audit events | RFC 5425 syslog forward | Deployment guidance only (GAP-08) |
