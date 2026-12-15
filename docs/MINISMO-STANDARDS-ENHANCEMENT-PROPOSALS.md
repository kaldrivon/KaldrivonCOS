# MiniSMO standards enhancement proposals (from the observability gap analysis)

Recommendations only. Nothing here was changed in MiniSMO. Ordered by interoperability value for OSS / SMO /
observability consumers versus effort. Clause numbers are pointers to verify against the specification text.

| # | Missing information | Use case | Standard (version) | Clause / model to check | Producer → consumer | Recommended standardized implementation | Benefit | Effort | Interop tests | Does a standard cover it? |
|---|---|---|---|---|---|---|---|---|---|---|
| P1 | `fileLocation` reachable with a certificate that matches (GAP-11) | Any consumer verifying TLS can download PM files | TS 28.532 file data reporting (FileInfo.fileLocation) | FileInfo | MiniSMO → OSS | Build `fileLocation` from the name the northbound certificate carries, or add the advertised address to the certificate SANs | PM download works without connector workarounds | Low | list files → GET each location with strict TLS | Yes (the URI is free; consistency is an implementation matter) |
| P2 | `objectInstance` in alarm notifications (GAP-13) | Consumers place a new alarm on its MO at once | TS 28.532 FaultMnS notifications (`TS28532_FaultMnS.yaml`) | notifyNewAlarm body; NotificationHeader `href` semantics | MiniSMO → OSS | Include objectInstance (and set href to the MO's URI if the header definition says so) | No extra list read per notification | Low | subscribe, raise alarm, compare body with AlarmRecord | Yes |
| P3 | A subscribe-only authorization scope (GAP-02) | Read-only monitoring with live notifications, no ack/clear rights | Product authorization (TS 28.532 does not define scopes); OAuth 2.0 scopes (RFC 6749) | — | — | Allow `POST/DELETE /subscriptions` for READ tokens limited to their own subscriptions, or add a SUBSCRIBE scope | Least privilege for observers | Low | READ token subscribes; PATCH /alarms refused | No standard scope set; product decision |
| P4 | Standard measurement names in TS 32.435 output (GAP-12) | Vendor-neutral KPI dashboards and alerts | TS 28.552 (5G measurements), O-RAN WG4 M-Plane PM, TS 32.435 | measType / measObjLdn | MiniSMO → OSS | Emit the NF's standardized measurement names; put the measured object's DN in measObjLdn; keep display labels for the UI only | Same dashboards work for any vendor | Medium | file contains TS 28.552 names for 3GPP NFs; measObjLdn starts with the ME DN | Yes |
| P5 | Scheduled file-based PM without a product-specific trigger (GAP-03) | Continuous PM to OSS | TS 28.550 / TS 28.532 performance assurance; TS 28.622 PerfMetricJob with file reporting | PerfMetricJob `reportingCtrl` (file) | OSS → MiniSMO (job), MiniSMO → OSS (files, notifyFileReady) | Let an OSS create a PerfMetricJob on MiniSMO's own MnS (not on an NF) with periodic file reporting | Standard PM pipeline, no UI step | Medium | create job via ProvMnS, receive notifyFileReady each period | Yes |
| P6 | Enumerate managed elements over ProvMnS (GAP-01) | Discovery without TMF639 | TS 28.532 ProvMnS, TS 28.622 SubNetwork containment | getMOIAttributes with scope on SubNetwork | MiniSMO → OSS | Answer `GET <SubNetwork DN>?scopeType=BASE_NTH_LEVEL&scopeLevel=1` with contained ManagedElements | 3GPP-only consumers can discover | Medium | GET subnetwork scope returns all external NFs | Yes |
| P7 | Site coordinates in a standard read (GAP-05) | Geographic dashboards | TM Forum TMF673 Geographic Address / TMF675 Geographic Location, referenced from TMF639 `place` | `place` RelatedPlaceRefOrValue | MiniSMO → OSS | Expose the NF site as a GeographicSite/GeographicLocation reference in TMF639 | Geomap dashboards for any TMF consumer | Medium | TMF639 resource has place with coordinates | Yes (TM Forum) |
| P8 | Heartbeat for read-only consumers (GAP-07) | Interface supervision without writes | TS 28.622 HeartbeatControl, TS 28.532 notifyHeartbeat | NtfSubscriptionControl / HeartbeatControl | MiniSMO → OSS | Allow READ-scope consumers to own an NtfSubscriptionControl with HeartbeatControl (same as P3) | Standard liveness of the MnS producer | Low | heartbeat every N s; missing heartbeat raises consumer alarm | Yes |
| P9 | O-Cloud inventory and alarms for third parties (GAP-04) | Infrastructure correlation | O-RAN O2ims (O-Cloud IMS → SMO only) | — | — | None at SMO level: consumers should read O2ims from the O-Cloud directly. Optionally include O-Cloud resources in TMF639 as PhysicalResource / LogicalResource | Infra in the same inventory | Medium | TMF639 lists O-Cloud resources | No standard for SMO re-exposure of O2 |
| P10 | Audit events in a standard content format (GAP-08) | SIEM / Loki ingestion without a product parser | RFC 5424 STRUCTURED-DATA (registered SD-IDs or enterprise SD-IDs) | RFC 5424 §6.3 | MiniSMO → SIEM | Put key audit fields in RFC 5424 structured data with a documented SD-ID; keep JSON MSG for humans | Parsers rely on a documented transport-level structure | Low | parse SD with a generic RFC 5424 parser | Partly (transport yes, audit vocabulary no) |

## Status after MiniSMO 0.7.2 (feature/0.7.2, 0ea55eb)

P1, P2, P3/P8, P4, P6, P7 implemented and verified live by the connector (TEST-REPORT L20–L28); P5 documented (an
OSS can create a PerfMetricJob on MiniSMO's own DN); P9 help text; P10 implemented, off until a Private Enterprise
Number is set. The `.min` / `.max` / `.latest` statistic suffixes in P4 are MiniSMO's own convention.

## New proposals (from 0.7.2 live testing)

| # | Missing | Standard | Recommended | Effort | Test |
|---|---|---|---|---|---|
| P11 | ~~TMF642 `id` as a string (GAP-14)~~ | Withdrawn: TMF642 v4.0.0 defines `Alarm.id` as an integer | No change; MiniSMO added a `?id=` filter (N87) | — | — |
| P12 | **Implemented e1246f8, verified (L32).** notifyChangedAlarm on perceivedSeverity changes (GAP-15) | TS 28.532 notifyChangedAlarm | Publish an alarm-changed event when severity (or other notified attributes) change, mapped to notifyChangedAlarm / TMF642 AlarmAttributeValueChangeEvent | Low | raise MAJOR, change to MINOR, expect one notifyChangedAlarm |
| P13 | **Implemented e1246f8, verified (L33, L34).** Notify consumers when alarms are removed with an NF (GAP-16) | TS 28.532 notifyAlarmListRebuilt (or notifyClearedAlarm per alarm) | Send notifyClearedAlarm per removed alarm or one notifyAlarmListRebuilt; accept notifyAlarmListRebuilt in subscription filters | Low | subscribe, delete NF, expect clears or a rebuilt notification |

| P14 | Build each notification from the event, not from the current alarm row (GAP-17) | TS 28.532 notifications report the change in the order it happened | Carry the alarm record in the event (as N89 already does for removals) and send notifications in event order | Low | raise and clear within one cycle; expect notifyNewAlarm (with the raised severity) before notifyClearedAlarm |

Explicitly not recommended: any MiniSMO-specific observability REST API (`/api/v1/observability/…` or similar).
