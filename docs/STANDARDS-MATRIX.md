# Standards matrix

What each interface rests on, what kind of document that is, and what the connector does with it.

**Categories:** (1) formal standard (3GPP, IETF RFC), (2) published industry specification (O-RAN ALLIANCE,
TM Forum), (3) open-source interoperability specification (ONAP VES, OpenMetrics/Prometheus exposition, OTLP),
(4) product-specific integration mechanism.

**Capability classifications:** VERIFIED_SUPPORTED (exercised against a running producer, evidence in
`TEST-REPORT.md`) · DOCUMENTED_NOT_VERIFIED (producer documents it; connector not tested live) ·
PARTIALLY_SUPPORTED · UNSUPPORTED · NOT_APPLICABLE · REQUIRES_STANDARD_IMPLEMENTATION (producer would have to
implement a standard first) · REQUIRES_EXTERNAL_DATA_SOURCE.

**Versions.** The version column states what the *producer* (MiniSMO 0.7.1) claims in its code and documentation.
I did not have the specification texts open while writing this; clause numbers below come from MiniSMO's own source
comments and are marked "per producer" where I could not cross-check them. Treat them as pointers to verify, not as
verified citations.

## Source-side interfaces (connector as consumer)

| Feature | Interface | Category | Spec / version | Clause or schema (per producer) | Connector module | Status in connector 0.1.0 |
|---|---|---|---|---|---|---|
| Active alarm list | Fault Supervision MnS `GET /alarms` | 1 | 3GPP TS 28.532 Rel-18 (MnS version string `v1800`) | TS 28.532 A.2, `TS28532_FaultMnS.yaml`; AlarmRecord per TS 28.532 | `adapters/threegpp/fault.py` | Implemented, live-tested |
| Alarm counts | `GET /alarms/alarmCount` | 1 | TS 28.532 Rel-18 | FaultMnS `alarmCount` | `adapters/threegpp/fault.py` | Implemented, live-tested |
| Alarm notifications | `POST /subscriptions` + consumerReference callback | 1 | TS 28.532 Rel-18; NotificationHeader per TS 28.623 | notifyNewAlarm / notifyChangedAlarm / notifyClearedAlarm / notifyAckStateChanged / notifyComments | `adapters/threegpp/fault.py`, `server/app.py` | Implemented, opt-in (`subscriptions.enabled`); live-tested |
| MO attribute reads | Provisioning MnS `GET <DN>` | 1 | TS 28.532 ProvMnS, TS 32.158 (REST SS design rules), NRM TS 28.622 / TS 28.541 | scopeType / scopeLevel / attributes query | `adapters/threegpp/provisioning.py` | Implemented (BASE_ONLY + allowlist) |
| PM file list | file data reporting MnS `GET /files` | 1 | TS 28.532 Rel-18 | listAvailableFiles, FileInfo | `adapters/threegpp/filedata.py` | Implemented, live-tested (list) |
| PM file notifications | file data reporting MnS `POST/DELETE /subscriptions` + consumerReference callback | 1 | TS 28.532 Rel-18 | notifyFileReady, fileInfoList | `adapters/threegpp/filedata.py`, `server/app.py` | Implemented, opt-in (`pm_files.subscribe`); live-tested (MiniSMO 0.7.2 0241fc0) |
| PM streaming | streaming data reporting MnS: `POST …/connections`, WebSocket (RFC 6455) | 1 | TS 28.532 Rel-18 clause 12.5.1; GPB units TS 28.550 Annex I (Rel-19 correction S5-255654); job TS 28.622 ReportingCtrl CHOICE_4 | connectionRequest (producer/streams or producerId/streamInfoList), PDSUs info and data units | `adapters/threegpp/streaming.py`, `server/app.py` | Implemented, opt-in (`streaming.enabled`); live-tested (MiniSMO 0.7.2 0241fc0). PERFORMANCE streams with GPB only |
| PM file content | TS 32.435 measCollecFile XML | 1 | TS 32.435 (XML schema `measCollec`), file naming TS 32.432 | `measCollecFile/measData/measInfo/measValue` | `collection/pm_xml.py` | Implemented, fixture-tested + live |
| PM push | VES `measurement` domain events | 3 | ONAP VES Event Listener 7.2.1, CommonEventFormat 30.x | `measurementFields.additionalMeasurements` | `adapters/ves/receiver.py` | Implemented, fixture-tested |
| NF list | TMF639 Resource Inventory `GET /resource` | 2 | TM Forum TMF639 v4 (producer) | LogicalResource, `resourceCharacteristic` | `adapters/tmforum/tmf639.py` | Implemented, live-tested |
| Intent fulfilment | ProvMnS `GET …/IntentReport=<id>` | 1 | 3GPP TS 28.312 V18.7.0 (producer) | IntentReport, intentFulfilmentInfo.fulfilmentStatus | `adapters/threegpp/intent.py` | Implemented (configured DNs), fixture-tested |
| Alarms (TM Forum) | TMF642 `GET /alarm`, own `POST/DELETE /hub` | 2 | TM Forum TMF642 v4 (producer: v4.0.0) | Alarm resource, TMF630 hub pattern, AlarmCreateEvent / AlarmStateChangeEvent / AlarmAttributeValueChangeEvent | `adapters/tmforum/tmf642.py` | Implemented (`fault.interface`), live-tested |
| PM (TM Forum) | TMF628 v5.0.0 | 2 | TM Forum TMF628 v5.0.0 | — | — | Not implemented (needs connector-owned job) |
| Data store access | RESTCONF | 1 | RFC 8040, RFC 7951, RFC 8528; topology module is the OpenDaylight-style `network-topology` draft model, not RFC 8345 | — | — | Not implemented |
| MDA reports | ProvMnS MDAReport, Analytics files | 1 | 3GPP TS 28.104 V18.3.0 (producer) | — | — | Not implemented |
| R1 services | CAPIF / R1AP | 2 + 1 | O-RAN R1AP, 3GPP TS 29.222 | — | — | Not implemented (GAP-06) |
| O-Cloud | O2ims | 2 | O-RAN O2ims Interface | — | — | Not exposed by MiniSMO (GAP-04) |
| Audit syslog | RFC 5424 over RFC 5425 | 1 (transport) + 4 (content) | RFC 5424, RFC 5425 | — | — | Deployment guidance only (GAP-08) |
| Authentication | Bearer token; OAuth 2.0 client credentials | 1 | RFC 6750; RFC 6749 §4.4 (client auth §2.3.1). Static token issuance is product-specific (MiniSMO API token) | — | `security/http.py`, `security/oauth.py` | Implemented (OAuth tested against a mock token server only) |
| Transport security | TLS with CA validation, optional client cert | 1 | RFC 8446 (TLS 1.3) / TLS 1.2 | — | `security/tls.py` | Implemented; verification cannot be switched off |

## Monitoring-side interfaces (connector as producer)

| Feature | Interface | Category | Version | Notes |
|---|---|---|---|---|
| Metrics | Prometheus text exposition (OpenMetrics negotiated by the client library) | 3 | prometheus_client 0.26 | `/metrics` on the connector |
| Events / logs | Structured JSON lines on stdout, picked up by Pebble log forwarding to Loki | 4 | Loki push API via Juju `logging` relation | Not OTLP in 0.1.0 |
| Health | HTTP `/healthz`, `/readyz` | 4 | — | Used by Pebble checks and Kubernetes probes |
| Notification callbacks | HTTPS endpoints for FaultMnS notifications and VES events | 1 / 3 | as above | Served by the connector |
| Coordination | Kubernetes `coordination.k8s.io/v1` Lease | 4 | Kubernetes API | Leader runs subscriptions and polling |

## What I could not verify

- MnS version string semantics (`v1800`) and the exact NotificationHeader member set — taken from the producer.
- TS 32.435 schema details beyond the elements used (`measCollecFile`, `fileHeader`, `measData`, `managedElement`,
  `measInfo`, `granPeriod`, `repPeriod`, `measTypes`/`measType`, `measValue`, `measResults`/`r`, `suspect`). The
  parser accepts both the `measTypes` list form and the per-`p` `measType` form.
- VES 7.2.1 field optionality — the receiver validates the fields it needs and passes the rest through.
