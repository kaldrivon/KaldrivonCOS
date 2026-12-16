# Test report — connector 0.1.0

Date: 2026-12-13 (updated same day: TMF642, OAuth 2.0, hashes, SBOM, MiniSMO 0.7.2). Environment: Linux x86_64 cloud workspace, Python 3.13. No Kubernetes, Juju, COS, Docker
daemon or Prometheus/Grafana/Loki was available in the development environment.

Result vocabulary: PASS · FAIL · SKIPPED · UNSUPPORTED · NOT EXECUTED · BLOCKED.
"Mock" = against the standards-derived mock producer (`tests/mock_producer.py`, synthetic data). "Live" = against a
running Kaldrivon MiniSMO 0.7.1 backend. Mock results are never counted as interoperability evidence.

## 1. Automated tests (`python3 -m pytest`, `cd charm && python3 -m pytest tests/unit`)

| Suite | Tests | Result |
|---|---|---|
| Unit — TS 32.435 parser (both encodings, missing values, suspect flag, XXE refused, durations) | 10 | PASS |
| Unit — alarm store (initial sync, reconcile, duplicates, out-of-order, clear wins, tombstones) | 7 | PASS |
| Unit — security (write guard, no writes without subscription, bearer token, config validation, redaction, vendor paths) | 6 | PASS |
| Unit — PM store, VES, intent reports (series cap, allowlist, missing ≠ 0, older period, VES faults, both TS 28.312 spellings) | 8 | PASS |
| Integration (mock) — discovery, alarm sync, unauthorized, inventory TMF639 + ProvMnS allowlist, PM files, foreign file host, host rewrite, subscription + notifications through the HTTP server, VES Basic auth, other-vendor paths, standby exports nothing | 10 | PASS |
| Resilience (mock) — missed clear, restart rebuild, transient 500s with backoff, unreachable producer, Lease single leader / takeover / stale write refused, leadership switch, orphan subscription cleanup | 7 | PASS |
| Unit — OAuth 2.0 client credentials (Basic / POST client auth, scope, cache, refresh before expiry, 401 → one refresh + retry, non-bearer and error answers refused, config rules) | 6 | PASS |
| Integration (mock) — TMF642: mapping, events, cleared history skipped, hub + events end-to-end, guard allows only hub lifecycle, config rule | 6 | PASS |
| Integration (mock) — 0.7.2 features: SubNetwork enumeration, coordinates, point parsing, late vs duplicate, notifyAlarmListRebuilt, subscription fallback | 7 | PASS |
| Charm unit (ops.testing) — blocked states, https check, rendered config accepted by the connector schema, token file not in config, Pebble layer and checks, ports, TLS requirement for subscriptions, action, OAuth2 + TMF642 rendering, TMF642 needs base | 8 | PASS |
| **Total** | **75** | **75 PASS, 0 FAIL** |

Supply chain: `pip install --require-hashes -r requirements.lock` in a clean venv + `pip check`: PASS;
`tools/gen_sbom.py --check` (CycloneDX 1.5, 18 components): PASS.

Static checks: `dashboards/check_queries.py` — 94 expressions, every `smo_*` metric exists, brackets balanced: PASS.
`charm/sync_assets.py --check`: PASS. Clean venv install from `requirements.lock` + `pip check`: PASS.

## 2. Live interoperability with MiniSMO 0.7.1

Setup: MiniSMO 0.7.1 backend from source (commit `a68d4d4`, functionally 0.7.1) on the same Linux host, northbound
listener on HTTPS 8770 (self-signed certificate, trusted by the connector through `ca_file`), API tokens created
as an operator would (one READ, one OPERATE for the subscription test). One external NF: MiniSMO's own NETCONF test
server (`app.netconf.testserver --all-features --demo-events`, SYNTHETIC alarms and PM). Evidence excerpts:
`tests/interoperability/evidence/2026-12-13-minismo-0.7.1-live.md`.

| # | Test | Result | Evidence / note |
|---|---|---|---|
| L1 | Capability discovery over verified TLS (FaultMnS, file data reporting, TMF639) | PASS | all three `supported` |
| L2 | Wrong-scope / missing token reported as `unauthorized` | PASS live (2026-12-16, MiniSMO b7f8005) | invalid token: `unauthorized` (HTTP 401) on all four interfaces. READ token with `fault.subscribe`: found that the refused subscription (403) marked the fault interface down and counted 7 authentication failures in 40 s although polling worked; fixed: `subscription.refused` event, `smo_subscription_active` 0, interface up, no authentication failures, retry after 15 min (re-run live: as described) |
| L3 | Alarm list read (FaultMnS `GET /alarms`, `alarmCount`) and metrics by severity / NF | PASS | `smo_alarms_active` matched MiniSMO's list |
| L4 | Reconciliation detects clears and changes without notifications (READ token, polling only) | PASS | `alarm.cleared reason=reconciled` |
| L5 | Own FaultMnS subscription created with OPERATE token | PASS | `subscription.created …/subscriptions/1` |
| L6 | Notifications delivered to the connector's HTTPS callback | PASS after trust set-up | MiniSMO first refused the connector's self-signed certificate (correct). After adding the connector CA to MiniSMO's trust store: 4 accepted, 1 duplicate dropped |
| L7 | Time-to-clear measured from notifications | PASS | `smo_alarm_time_to_clear_seconds_count 2` |
| L8 | Graceful stop deletes own subscription | PASS | 0 subscriptions left at MiniSMO |
| L9 | Hard kill (SIGKILL) then restart, with `state_dir` | PASS | orphan deleted, new subscription created |
| L9b | Hard kill without `state_dir` | Known limitation | orphan subscription remains (MiniSMO answers 404 failures); fixed by `state_dir` |
| L10 | MiniSMO restart while connector runs | PASS | interface down + `ConnectError` counted, backoff, recovered, notifications resumed (MiniSMO keeps subscriptions) |
| L11 | Inventory from TMF639 + ProvMnS attribute read | PASS | `smo_managed_element_info` for LAB-DU-1, ProvMnS `supported` |
| L12 | PM: list files (file data reporting), fetch, parse real TS 32.435 file | PASS with configuration | 604 values, 314 non-empty accepted. Needed `rewrite_file_hosts`: MiniSMO's `fileLocation` named an address its certificate does not cover (GAP-11). Without it the connector refused the file (by design) |
| L13 | VES re-emit from MiniSMO to the connector | PASS live (2026-12-16, MiniSMO b7f8005) | MiniSMO VES re-emit (HTTPS, Basic authentication, 5-minute interval) to `/eventListener/v7`: 7 sent, 0 failed; the connector accepted 7, 552 PM series from the measurement events. Found that VES values used the NF name (`sourceName`, e.g. `DEMO-O-DU`) while file and stream values used the DN, so one NF showed under two `nf` labels; fixed: VES values take the inventory DN when exactly one element has that name (re-run live: one `nf` per NF) |
| L14 | Intent reports | PASS live (2026-12-16, MiniSMO b7f8005) | intent `I1` created under `SubNetwork=Lab,IntentHandlingFunction=1` (ProvMnS PUT, 201, test set-up only); the connector read `IntentReport=I1` over ProvMnS: `intent.status` NOT_FULFILLED, `smo_intent_fulfilled` 0, `smo_intent_target_fulfilled{target="AveDLPrbLoad"}` 0, matching MiniSMO |
| L15 | Demo Network NFs (DEMO-O-CU-CP, -O-CU-UP, -O-DU, -O-RU, DEMO-OCLOUD) | PASS live for the four RAN NFs (2026-12-16, MiniSMO b7f8005); also in the lab (map, L54) | inventory: `smo_managed_element_info` for DEMO-O-CU-CP, -O-CU-UP, -O-DU, -O-RU (vendor SYNTHETIC, i.e. MiniSMO's synthetic demo data) and LAB-DU-1; PM values for all five (130 / 24 / 106 / 10 / 18 series). DEMO-OCLOUD is not a managed element in the inventory, so it has no row (earlier: BLOCKED, the demo NFs were not reachable from the development environment) |
| L17 | TMF642 as alarm source: discovery, paged list, alarms by severity / NF | PASS | `tmf642-alarm-management: supported`, 6 active alarms read |
| L18 | Own TMF642 hub subscription; events through the HTTPS callback; hub deleted on stop | PASS | 1 AlarmStateChangeEvent (clear) accepted; 0 hubs left after stop |
| L19 | Missed raise events corrected by reconciliation | PASS (connector) / MiniSMO bug | 4 raises never sent by MiniSMO after NF delete + re-add (id reuse below its high-water mark); all 4 corrected by the next list read |
| L16 | Read-only toward the producer | PASS (by construction) | the HTTP guard refuses everything but GET and the own-subscription POST/DELETE (unit-tested); MiniSMO's alarm list was unchanged by the connector during all runs |

## 2b. Live interoperability with MiniSMO 0.7.2 (feature/0.7.2, commit 0ea55eb, unreleased)

Same host and lab NF; database migrated in place from the 0.7.1 data folder. Evidence:
`tests/interoperability/evidence/2026-12-13-minismo-0.7.2-live.md`.

| # | Test | Result | Evidence / note |
|---|---|---|---|
| L20 | Old trust (0.7.1 certificate) refused, reported as `tls_error` | PASS | new northbound certificate; connector now names TLS failures instead of `ConnectError` |
| L21 | SUBSCRIBE token: discovery, list reads, own FaultMnS subscription | PASS | `subscription.created` |
| L22 | Notifications carry objectInstance (P2) | PASS | `alarm.new` from notifications with `nf` set, no extra list read |
| L23 | Raise events after NF delete + re-add (bug fix) | PASS | 4 raises delivered as notifications; ids continue (AUTOINCREMENT, pre-migration backup made) |
| L24 | ManagedElements from one scoped ProvMnS read of SubNetwork=Lab (P6) | PASS | `GET …/SubNetwork=Lab?scopeType=BASE_NTH_LEVEL` |
| L25 | Coordinates from TMF639 place → `smo_managed_element_location` (P7) | PASS | lab coordinates are synthetic |
| L26 | PM file fetched from the advertised address with full TLS verification (P1) | PASS with `allowed_file_hosts` | the connector does not send its token to another host unless the operator lists it (by design). In this sandbox the address also needed `NO_PROXY` because of an outbound proxy |
| L27 | O-RAN measurement identifiers and object RDNs in files (P4) | PASS | `RX_ON_TIME`, `RX_POWER.max`, `object=transceiver=0`; interface counters remain IETF YANG paths |
| L28 | SUBSCRIBE token may delete its own subscription, may not acknowledge | PASS | 0 subscriptions left; `PATCH /alarms/18` → 403 |
| L29 | Severity change notified | FAIL (MiniSMO, GAP-15) | corrected by reconciliation |
| L30 | NF deletion notified / notifyAlarmListRebuilt accepted | FAIL (MiniSMO, GAP-16) | subscription with notifyAlarmListRebuilt refused with 400; connector falls back to the core types (PASS) |
| L31 | Late clear counted as `late` | PASS | `result="late"` |

## 2c. Retest of MiniSMO feature/0.7.2 commit e1246f8 (2026-12-15, unreleased)

Evidence: `tests/interoperability/evidence/2026-12-15-minismo-0.7.2-e1246f8-live.md`. L29 and L30 now pass.

| # | Test | Result | Evidence / note |
|---|---|---|---|
| L32 | Severity change notified (P12) | PASS | 2 notifyChangedAlarm (MAJOR → MINOR → MAJOR), `alarm.changed` reason `notification`, no reconcile correction |
| L33 | NF deletion notified (P13) | PASS | 7 notifyClearedAlarm, active 7 → 0, no reconcile correction |
| L34 | Subscription with notifyAlarmListRebuilt | PASS | accepted (201), no fallback needed |
| L35 | Alarm ids after NF delete + re-add | PASS | new ids continue above the deleted ones (29, 30, …); raises delivered |
| L36 | Raise and clear within one cycle | FAIL (MiniSMO, GAP-17); PASS after connector fix | clear arrived before the raise and the raise said CLEARED; alarm showed active until the next list read. Connector now treats it as the clear (unit test added) |

## 2d. Retest of MiniSMO feature/0.7.2 commit 0241fc0 (2026-12-15, unreleased)

Evidence: `tests/interoperability/evidence/2026-12-15-minismo-0.7.2-0241fc0-live.md`.

| # | Test | Result | Evidence / note |
|---|---|---|---|
| L37 | Raise and clear within one cycle, 3GPP (P14) | PASS | notifyNewAlarm (MINOR, no alarmClearedTime) then notifyClearedAlarm; `alarm.new` then `alarm.cleared`, both from notifications, no correction |
| L38 | Raise and clear within one cycle, TMF642 (P14) | PASS | AlarmCreateEvent (state raised, major) then AlarmStateChangeEvent (cleared) |
| L39 | Severity change on TMF642 (P12) | PASS | AlarmAttributeValueChangeEvent, `alarm.changed` reason `notification` |
| L40 | Database update 62 on the existing lab data | PASS | ran at start-up, backup written first |
| L41 | Delivery order and completeness | PASS | all 3GPP and TMF642 deliveries `DELIVERED`; raise always before its clear |
| L42 | Change notification after the list read already applied it | PASS after connector fix | was counted as a second `alarm.changed`; now `late`. Notifications reach the receiver about 5 s after MiniSMO queues them, so a 30 s list read sometimes sees a change first |
| — | Webhook with minimum severity MAJOR; slow or unreachable receiver | NOT EXECUTED | covered by MiniSMO's own N90 tests; the connector has no such webhook |

## 2e. PM file notifications and PM streaming, MiniSMO 0.7.2 (0241fc0), 2026-12-15

Evidence: `tests/interoperability/evidence/2026-12-15-minismo-0.7.2-pm-push-live.md`.

| # | Test | Result | Evidence / note |
|---|---|---|---|
| L43 | notifyFileReady subscription, file fetched on announcement | PASS | `via: notification`, no double processing, subscription deleted on shutdown |
| L44 | Streaming connection request and WebSocket upgrade from MiniSMO | PASS | 201 + Location, `stream.connected`, info and data units decoded |
| L45 | Stream values exported with their granularity | PASS | `granularity_seconds="300"` after the second period; names differed from the files (MiniSMO P15, fixed in 5dfe896, L55) |
| L46 | Stream survives across periods | FAIL, then PASS after connector fix | server pings closed the stream after 40 s (MiniSMO did not answer pings, P17, fixed in 5dfe896, L57); without pings one connection carried both periods |
| L47 | Stream after a connector restart | PASS with loss | MiniSMO reconnects two periods later; those two periods are lost (MiniSMO P16, fixed in 5dfe896, L56) |

## 2f. Lab on a Windows laptop (Multipass, Canonical Kubernetes, Juju, COS Lite), charm revision 8, 2026-12-15

Evidence: `tests/interoperability/evidence/2026-12-15-windows-lab-rev8.md` (run by the user).

| # | Test | Result | Evidence / note |
|---|---|---|---|
| L48 | `install-lab.sh` full install from a fresh VM | PASS after 7 fixes | fixes listed in handbook chapter 23 |
| L49 | Charm from Charmhub related to COS (metrics, dashboards, logs) | PASS | dashboards 01-04, 06, 08 with data; Loki alarm events |
| L50 | Grafana over HTTPS with the COS lab CA trusted on Windows | PASS | no browser warning |
| L51 | Notification step: lab CA, NodePort, subscriptions, PM jobs | PASS | alarm notifications and notifyFileReady on; jobs HTTP 201 |
| L52 | PM from MiniSMO PerfMetricJob files on dashboard 04 | PASS | 265 series, newest period 3 min |
| L53 | Geographic dashboard base map | FAIL, fixed in dashboards | default basemap needs an API key; OpenStreetMap now |
| L54 | Stream values in the lab | PASS | revision 10, MiniSMO 5dfe896: `smo_stream_connections` 1, 11 info and 11 data units, still 265 PM series (stream names equal file names, no duplicates) |
| — | `install-lab.sh --charm-only` | EXECUTED (L66) | HA: see L65 |

## 2g. MiniSMO 0.7.2 at 5dfe896: stream fixes and receivers trusted on first use, 2026-12-15

Evidence: `tests/interoperability/evidence/2026-12-15-minismo-0.7.2-5dfe896-live.md`.

| # | Test | Result | Evidence / note |
|---|---|---|---|
| L55 | Stream names equal file names (MiniSMO P15) | PASS | same 9 series from files and stream, e.g. `RX_POWER.latest` on `transceiver=0` |
| L56 | Stream after a connector restart (P16) | PASS | next period on a new connection, none lost |
| L57 | Stream with consumer pings every 20 s (P17) | PASS | one connection across periods; the connector still keeps pings off by default |
| L58 | Untrusted connector certificate held for confirmation (N93) | PASS | nothing sent; listed with subject, names, issuer, expiry, SHA-256 fingerprint |
| L59 | TRUST with the right fingerprint releases what was held | PASS | refused without confirmation or with another fingerprint; held file announcement and stream delivered |
| L60 | Leaf certificate trusted on first use on Python 3.12 | PASS | partial-chain flag needed and set; host name still checked |
| L61 | Default Demo Network job `demo-default` (N91) | PASS in the user's lab | MiniSMO lists it with cos-files; the install script now skips cos-files when it exists |
| L62 | Logs to Loki over HTTPS with the COS lab CA (`receive-ca-cert`, revision 12) | PASS | user's lab 2026-12-16: before, Pebble `Cannot flush logs to target "loki-logging/0" ... x509: certificate signed by unknown authority` and empty Loki panels; after refresh and `juju integrate ...:receive-ca-cert admin/cos.cos-ca`: "1 CA certificate(s) written", one container restart (RESTARTS 1), no flush errors, 38 lines in Grafana Explore within 3 minutes |
| L63 | Token rotation through the Juju secret (W8, part 1) | PASS | user's lab 2026-12-16, revision 13: first `update-secret` stored an empty value (paste not landed) -> `blocked`, running connector untouched; second with a non-empty token -> `secret-changed`, restart, `active` "5 interface(s) available", all `smo_interface_up` 1; still 1 after the old token was revoked in MiniSMO |
| L64 | Producer certificate rotation (W8, part 2) | PASS (detection status: see note) | user's lab 2026-12-16, revision 13: MiniSMO's advertised host set to `minismo.lab`, new northbound certificate (same key, fingerprint 6B:84:...:2E:5B, issued 11:24); `check-connectivity`: `tls_error` on all four interfaces; `trust-producer-certificate` showed the new certificate, fingerprint equal to MiniSMO's Northbound > API & Webhooks; confirmed: "trusted; the connector restarts with it", all four `supported`, 6 alarms, 4 managed elements. Found: the charm status stayed `active` until rediscovery and said nothing about the certificate when one was already stored; fixed in revision 14 (status from the latest collection, message "certificate changed or no longer trusted"), not yet checked in the lab |
| L65 | Active-standby with two units under Juju (W6) | PASS with one defect, fixed | user's lab 2026-12-16, revision 15, `tests/lab/ha-test.sh`: 7 checks passed (two units active; only the leader collects; callback Service to the leader only; leader pod deleted -> standby took over in 6 s, collected at once, Service followed); 2 failed, same cause: the standby pod never got its `standby` label (labels were only written on a change of leadership). Fixed in the connector (label from the first round, retried until written), unit test added; re-run passed (L65b) |
| L65b | Active-standby re-run after the label fix | PASS | user's lab 2026-12-16, revision 17, `tests/lab/ha-test.sh`: 9 of 9 passed; leader and standby labelled from the start, takeover 3 s after the leader pod was deleted, callback Service followed, old pod back as standby, lab restored to one unit |
| L66 | `install-lab.sh --charm-only` on the existing controller (second connector, model `smo2`) | PASS after two fixes | user's lab 2026-12-16: existing controller found, model `smo2` created beside `smo`, revision 17 deployed and related to the COS offers (incl. the CA), certificate confirmed. Found: (1) an unresolvable address was only noticed at the certificate step -> the installer now checks name and port first; (2) on a re-run the token is not asked again, and a token pasted anyway was echoed -> the installer now says so; (3) HTTP 429 from MiniSMO at start-up left every interface unused for an hour -> 429/5xx are temporary, rediscovery every minute (revision 18); (4) the new connector was missing from the Source selector -> built from the discovery result (revision 19). On revision 19: all four interfaces `supported`, 5 alarms, 4 managed elements |

## 3. Not executed in this environment

| Area | Status | Reason |
|---|---|---|
| OCI image build | rock: EXECUTED in the release workflow (GitHub Actions, Ubuntu 24.04, `--destructive-mode`), published as Charmhub resource `connector-image`; `docker build` of `containers/Dockerfile`: EXECUTED in CI (job `image`: build, runs as UID 584792, `/healthz` answers) | Docker Hub is not reachable from the development workspace |
| `charmcraft pack` and Charmhub upload/release | EXECUTED in the release workflow (up to charm revision 13 on latest/edge, 2026-12-16; revisions 10 and 12 promoted to latest/beta after lab checks) | |
| Juju deploy, relations with COS, `install-lab.sh` | EXECUTED in the user's Windows lab (sections 2c-2g, L54, L62); `--charm-only` EXECUTED (L66) | |
| Prometheus scraping, `promtool check rules`, Grafana rendering, Loki queries | EXECUTED: COS Prometheus, Grafana and Loki in the user's lab (dashboards rendered, Loki via Explore, L62); in development, Prometheus 2.45 (Ubuntu package) scraping a live connector ran all 65 dashboard PromQL queries without error (2026-12-16); `promtool check rules` (15 rules) and `promtool test rules` (3 tests) run in CI | Loki queries of the dashboards were checked in Grafana only, not one by one |
| Multi-replica failover on Kubernetes | EXECUTED in the lab, two units on one machine (L65) | node failure not shown (one machine) |
| Ceph-backed state, OpenStack/Sunbeam scenarios | NOT EXECUTED | not available |

## 4. Resource consumption (measured)

Connector process, live run against MiniSMO with 1 NF, subscription on, polling every 30 s:
**RSS 53 MB (peak 54 MB), 3 threads, average CPU 0.32 % of one core over 60 s.** Scrape size 21.7 kB.
Larger networks are not measured; series count is bounded by `cardinality.max_pm_series`.

## 5. Findings about MiniSMO 0.7.1 (for its backlog, see `MINISMO-STANDARDS-ENHANCEMENT-PROPOSALS.md`)

1. `fileLocation` host does not match the northbound certificate (GAP-11).
2. TS 32.435 `measType` names are display labels / YANG paths (for example `Rx power (RX_POWER) latest`), and
   `measObjLdn` values are not DNs (`interface eth0`) (GAP-12).
3. Fault notifications carry no `objectInstance`; the connector re-reads the list to learn the object (GAP-13).
4. Subscribing needs an OPERATE token, which also allows acknowledging and clearing (GAP-02).
5. ~~TMF642 `id` is a number instead of a string (GAP-14).~~ Withdrawn: TMF642 v4.0.0 defines it as an integer.
6. Bug: raise events are not published after the newest alarm rows are deleted (see L19). Reported.
