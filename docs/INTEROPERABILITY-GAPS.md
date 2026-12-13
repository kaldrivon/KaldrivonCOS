# Interoperability gaps (MiniSMO 0.7.1 → standards-based observability)

Each gap: what is missing, why it matters for observability, what the standard offers, and what the connector does
meanwhile. Proposals for MiniSMO are in `MINISMO-STANDARDS-ENHANCEMENT-PROPOSALS.md`.

## Status in MiniSMO 0.7.2 (branch feature/0.7.2, commit 0ea55eb, not released; live-tested 2026-12-13)

| Gap | 0.7.2 | Verified live | Connector side |
|---|---|---|---|
| GAP-01 enumerate MEs over ProvMnS | resolved (scoped SubNetwork / MeContext read) | yes (L24) | `inventory.container_dns` |
| GAP-02 subscribing needs OPERATE | resolved (SUBSCRIBE scope) | yes (L21, L28) | use a SUBSCRIBE token |
| GAP-03 PM files only on demand | documented: an OSS can create a PerfMetricJob on MiniSMO's own DN | no (connector does not create jobs) | unchanged |
| GAP-05 coordinates | resolved (TMF639 `place`, TMF675 point) | yes (L25) | `smo_managed_element_location`, dashboard 08 |
| GAP-07 heartbeat for read-only consumers | SUBSCRIBE scope may own HeartbeatControl | no (connector does not use heartbeats yet) | roadmap |
| GAP-08 audit content | RFC 5424 structured data, off until a PEN is configured | no | unchanged |
| GAP-11 fileLocation vs certificate | resolved (own northbound certificate with that address) | yes (L26) | `allowed_file_hosts` instead of `rewrite_file_hosts` |
| GAP-12 measurement names | mostly resolved: O-RAN identifiers, object RDNs; `.min/.max/.latest` suffixes are MiniSMO's own; interface counters stay IETF YANG paths | yes (L27) | none needed |
| GAP-13 objectInstance in notifications | resolved | yes (L22) | no extra list read |
| GAP-14 TMF642 id is a number | open | yes | converts to string |
| GAP-15, GAP-16 | new, see below | yes | reconciliation covers them |

## GAP-01 — No standard enumeration of managed elements over ProvMnS
ProvMnS reads in 0.7.1 need a DN that already names an NF (`ManagedElement=<MO ID>`). A `GET` of a SubNetwork or
of the system DN does not return the contained ManagedElements.
**Standard offer:** TS 28.532 ProvMnS `getMOIAttributes` with scope on a SubNetwork (TS 28.622 containment
SubNetwork ⊃ ManagedElement).
**Connector meanwhile:** takes the NF list from **TMF639** (`resourceCharacteristic distinguishedName`) and from
configured DNs, then reads each DN over ProvMnS. Classification: PARTIALLY_SUPPORTED.

## GAP-02 — Fault subscriptions need an OPERATE token
`POST /subscriptions` on the FaultMnS requires a token with OPERATE scope, the same scope that allows acknowledging
and clearing alarms. A read-only observer cannot subscribe without also receiving write rights.
**Standard offer:** TS 28.532 does not define token scopes; this is the producer's authorization model.
**Connector meanwhile:** subscriptions are **off by default**; polling + reconciliation works with a READ token.
When enabled, the connector only calls `POST /subscriptions` and `DELETE /subscriptions/{id}` for its own
subscription and never PATCHes alarms (enforced in code: the HTTP client refuses PATCH/PUT on fault paths).

## GAP-03 — PM files are produced only on demand
`fileDataReportingMnS/files` lists files that exist in MiniSMO's export folder. Files are created by an export
request (UI, or the non-standard `/3GPPManagement/pm-exports`). Without an export schedule, the list is empty.
**Standard offer:** TS 28.550 / TS 28.532 performance assurance: a PerfMetricJob on the producer with
`reportingCtrl` file-based reporting, plus notifyFileReady.
**Connector meanwhile:** consumes whatever files are listed (and VES re-emitted PM if configured in MiniSMO).
Classification: PARTIALLY_SUPPORTED.

## GAP-04 — O-Cloud information is not re-exposed northbound
MiniSMO consumes O2ims from its O-Clouds but exposes no O2ims (or equivalent) inventory/alarm/performance service
northbound. O-Cloud alarms do appear in the FaultMnS alarm list as alarms of the O-Cloud entry.
**Standard offer:** O-RAN O2ims is defined between O-Cloud IMS (producer) and SMO (consumer); there is no O-RAN
interface for an SMO to re-publish O2 data to a third party. An external observer should therefore consume O2ims
**directly from the O-Cloud**.
**Connector meanwhile:** REQUIRES_EXTERNAL_DATA_SOURCE. A direct O2ims consumer adapter is designed but not
implemented in 0.1.0. Kubernetes/Ceph infrastructure correlation uses COS's own collectors, not O2.

## GAP-05 — Site location (latitude/longitude) not in a standard read
0.7.1 stores NF site coordinates but I found no standardized northbound resource carrying them.
**Standard offer:** TMF639 `place` (GeographicSite/GeographicLocation via TMF673/TMF675) — MiniSMO's TMF639 sets
`place` to the site *name* only. 3GPP NRM has no generic coordinates attribute on ManagedElement.
**Connector meanwhile:** Geographic dashboard not shipped. UNSUPPORTED.

## GAP-06 — R1/A1 visibility requires CAPIF onboarding
Non-RT RIC data (A1 policies, R1 data jobs) is only reachable as an onboarded R1 API invoker. Onboarding is a write
to MiniSMO and creates an rApp identity; the invoker then sees only what CAPIF authorizes.
**Standard offer:** O-RAN R1 is defined for rApps, not for external observers. There is no standard read-only
"observe all A1 policies" interface for third parties.
**Connector meanwhile:** deferred. Dashboards 13/14 not shipped.

## GAP-07 — No standard interface health / heartbeat consumed yet
TS 28.622 HeartbeatControl exists in 0.7.1 but requires creating an NtfSubscriptionControl (a write).
**Connector meanwhile:** interface availability is derived from the connector's own successful reads
(`smo_interface_up`). This describes reachability, not MiniSMO's internal health.

## GAP-08 — Audit syslog content is product-specific
Transport is RFC 5424/5425; MSG is MiniSMO's audit entry as JSON. Any parser of that JSON depends on MiniSMO's
format, which the project rules forbid as a core dependency.
**Connector meanwhile:** document routing RFC 5425 syslog to an existing collector (for example an OpenTelemetry
Collector `syslog` receiver feeding Loki) without parsing MSG. Not part of the connector.

## GAP-09 — VES re-emit uses product-chosen event names and measurement names
`eventName` is `Measurement_MiniSMO_<nfType>`, `eventType` "MiniSMO re-emitted", and measurement names are whatever
MiniSMO stored for the NF. VES does not standardize measurement names; 3GPP TS 28.552 does.
**Connector meanwhile:** the receiver does not branch on eventName. Names are passed through and only matched
against the configured measurement allowlist; 3GPP names are recognized when the NF reported them that way.

## GAP-10 — MnSRoot and port are deployment-specific
TS 32.158 leaves MnSRoot to the deployment; the northbound port is MiniSMO configuration. The connector takes base
URLs from configuration and probes them; no MiniSMO-specific paths are hardcoded beyond the standard resource names.

## Found during live testing (2026-12-13)

### GAP-11 — fileLocation host not covered by the northbound certificate
MiniSMO builds `fileLocation` from its configured PC address (in the test `https://192.0.2.2:8770/...`), while its
self-signed northbound certificate covers `vm`, `localhost` and `127.0.0.1`. A consumer that verifies TLS cannot
fetch the file at the advertised location.
**Connector meanwhile:** refuses foreign hosts by default; `pm_files.rewrite_file_hosts` fetches the path through the
MnSRoot host (explicit operator opt-in, same TLS verification).

### GAP-12 — TS 32.435 content uses non-standard measurement names and object names
`measType` values are display labels or YANG paths (`Rx power (RX_POWER) latest`,
`interfaces-state/interface/statistics/in-octets`); `measObjLdn` values are labels such as `interface eth0`, not
DNs below the managed element. TS 32.435 carries what the NF measured; TS 28.552 / O-RAN WG4 define the names.
**Connector meanwhile:** passes names through unchanged; dashboards use a measurement variable instead of fixed
TS 28.552 names. Example alert rules keyed on TS 28.552 names (PRB usage) stay silent for such data.

### GAP-13 — Alarm notifications carry no objectInstance
MiniSMO's notifyNewAlarm bodies have alarmId, alarmType, probableCause, perceivedSeverity, specificProblem,
additionalText, but no objectInstance, and `href` points at the alarm resource. A consumer cannot place a new alarm
on its managed object without re-reading the list.
**Connector meanwhile:** an accepted notification without objectInstance triggers an immediate list read.

### GAP-14 — TMF642 `id` is a number
MiniSMO's TMF642 Alarm `id` is a JSON number (`"id": 7`); TMF642 / TMF630 define resource ids as strings.
**Connector meanwhile:** converts to string. Minor; strict consumers generated from the OpenAPI may reject it.

### Note — implementation bug found during live tests (not a standards gap)
Raise events (ALARM_RAISED → notifyNewAlarm / AlarmCreateEvent) stop after the newest alarm rows are deleted
(NF deletion), because new alarm ids are reused below MiniSMO's high-water mark. Reported to the MiniSMO
maintainer on 2026-12-13. Evidence: `tests/interoperability/evidence/2026-12-13-minismo-0.7.1-tmf642-live.md`.
The connector stays correct through reconciliation.

## Found during live testing of 0.7.2 (2026-12-13)

### GAP-15 — Severity changes are not notified
An alarm whose severity changes (MAJOR → MINOR → CRITICAL in the test) produces no notifyChangedAlarm, although the
subscription filter accepts that type. TS 28.532 defines notifyChangedAlarm for changes of perceivedSeverity.
**Connector meanwhile:** the next list read applies the change (`alarm.changed`, reason `reconciled`).

### GAP-16 — Deleting an NF removes its alarms silently
The alarm rows of a deleted NF disappear without notifyClearedAlarm or notifyAlarmListRebuilt, and the subscription
filter rejects notifyAlarmListRebuilt (`BAD_VALUE`). Consumers that rely on notifications keep those alarms
forever. TS 28.532 offers notifyAlarmListRebuilt for exactly this.
**Connector meanwhile:** reconciliation clears them; it asks for notifyAlarmListRebuilt and falls back to the core
types when the producer refuses it.

### Note — notification delay
MiniSMO creates notifications on its engine cycle, about 2 s after the change. A poll that lands in between sees
the change first; the connector then counts the notification as `late` (not `duplicate`) and writes no second
lifecycle event.
