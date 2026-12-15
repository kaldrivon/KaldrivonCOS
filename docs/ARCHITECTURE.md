# Architecture

## Principles

1. **Standards first.** Every byte read from a management system comes from a published interface: 3GPP MnS
   (TS 28.532), TS 32.435 files, TS 28.312 reports, TM Forum Open APIs, ONAP VES. No product APIs, no UI, no
   database. Where a standard interface is missing the feature is marked unsupported (see the gap analysis).
2. **Read-only.** The HTTP client (`security/http.py`) refuses PATCH and PUT always, and any POST/DELETE except the
   connector's own subscription lifecycle.
3. **Vendor-neutral.** No product names in code; resource names and versions come from configuration
   (`source.paths`), what the source offers comes from discovery.
4. **Honest data.** Missing measurements are absent, never zero. Stale data is visible (freshness metrics and
   panels). Standby replicas export no network state.
5. **Small.** One process, one asyncio loop, no database. Measured: ~53 MB RSS, <1 % CPU in the lab.

## Components (spec letters A–P)

| Spec | Component | Module |
|---|---|---|
| A | Standards-based interface adapters | `adapters/threegpp/{fault,provisioning,filedata,intent}.py`, `adapters/tmforum/tmf639.py`, `adapters/ves/receiver.py` |
| B | Capability discovery; start-up resolution of `source.url` and `fault.interface: auto` | `discovery/capabilities.py`, `discovery/resolve.py` |
| C | Subscription manager | `runtime.py` (`_subscription_loop`, orphan cleanup with `state_dir`) |
| D | Polling and reconciliation | `runtime.py` loops, `reconciliation/alarm_store.py` |
| E | Standardized event processing | `server/app.py` (TS 28.532 notifications, VES) |
| F | Internal normalized model | `models/alarm.py`, `models/state.py` |
| G | Prometheus / OpenMetrics exporter | `metrics/exporter.py` |
| H | OpenTelemetry pipeline | not in 0.1.0 (logs go through Pebble to Loki; see ROADMAP) |
| I | Structured events | `events/sink.py` |
| J | Grafana dashboards | `dashboards/build_dashboards.py` |
| K | Alert rules | `alert-rules/smo-observability.rules` |
| L | Juju charm (incl. certificate bootstrap action, `security/fetchcert.py` in the workload) | `charm/` |
| — | Lab installer | `deployment/lab/install-lab.sh` |
| M | Kubernetes resources | `deployment/kubernetes/`, `containers/` |
| N | Interoperability testing | `tests/`, `tests/mock_producer.py`, `tests/interoperability/evidence/` |
| O | HA coordination | `coordination/lease.py` |
| P | Documentation | `docs/` |

## Runtime view

```mermaid
flowchart LR
  subgraph SMO["SMO / OSS / NMS"]
    FM[Fault Supervision MnS]
    PROV[Provisioning MnS]
    FDR[file data reporting MnS]
    TMF[TMF639]
  end
  subgraph C["connector process (asyncio)"]
    D[discovery] --> L1[fault loop] & L2[inventory loop] & L3[PM loop] & L4[intent loop]
    L1 --> AS[AlarmStore]
    CB[HTTPS callbacks] --> AS
    L3 --> PS[PmStore]
    L2 --> IS[InventoryStore]
    AS & PS & IS --> EXP[StateCollector /metrics]
    AS --> EV[EventSink stdout]
  end
  FM -- GET /alarms --> L1
  FM -- notifications --> CB
  PROV -- GET DN --> L2
  TMF -- GET /resource --> L2
  FDR -- GET /files, file --> L3
  EXP --> P[(Prometheus)]
  EV --> PB[Pebble log forwarding] --> LK[(Loki)]
  P --> G[Grafana]
  LK --> G
```

Each loop runs independently with exponential backoff and full jitter; requests to the producer share one
semaphore (`source.max_concurrency`). A slow interface delays only its own loop.

## Alarm state and delivery semantics

- The full list is the truth for "what is active"; notifications make it timely. Every poll reconciles.
- Notifications are deduplicated by (alarmId, type, eventTime, notificationId); updates older than the stored
  state are ignored; a clear always wins over an older raise.
- Delivery from the producer is at-least-once (producer retries). The connector's view is **eventually
  consistent** within one poll interval. No exactly-once claim.
- Event loss: lifecycle *events* (Loki) for changes that happen and revert between two polls while no
  notification arrives are not seen. Counts and active state are still correct after the next poll.

## Performance data

TS 32.435 values are per granularity period. The exporter shows the newest period per series as a gauge;
Prometheus stamps it at scrape time. Older periods in the same file are not backfilled (scrape model limitation;
remote write with original timestamps is on the roadmap). `smo_pm_period_end_timestamp_seconds` exposes the
original period end so dashboards can show freshness.

## Deployment view

Under Juju: one pod per unit with the charm container and the `connector` workload container (Pebble). The charm
renders `/etc/smo-observability/config.yaml`, pushes the token from a Juju secret, the trusted CA and the TLS
certificate, and manages the Pebble layer. Relations: `metrics-endpoint` (Prometheus scrape + alert rules),
`grafana-dashboard`, `logging` (Pebble → Loki), `certificates` (TLS for callbacks).

Without Juju: `deployment/kubernetes/` (Deployment, Lease RBAC, ConfigMap, Secrets, Services, PDB).

## Interfaces the connector itself offers

`:8080` HTTP — `/metrics`, `/healthz`, `/readyz`, `/capabilities`, `POST /admin/reconcile` (loopback only).
`:8443` HTTPS — `/notifications/3gpp/fault/{secret}`, `/notifications/3gpp/files/{secret}` (notifyFileReady),
`/streaming/{secret}/StreamingDataReportingMnS/v1800/connections` (TS 28.532 streaming: connection request, then a
WebSocket per connection), `/eventListener/v7[/eventBatch]`, `/healthz`.
These are the connector's own operational endpoints, not a query API for dashboards.
