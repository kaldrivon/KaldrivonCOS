# Chapter 25 — Extending the application independently

**Learning objectives.** Connect another vendor's system without code; add a new standard adapter following the
same contract as the existing ones; add a metric, a dashboard panel and an alert rule; and know which documents and
tests have to change with each kind of extension.

**Key terms:** adapter, interface contract, normalized model, capability probe, standard location, mock route,
metric family, label, cardinality, dashboard generator, alert rule, gap analysis.

---

## 25.1 Three levels of extension

| Level | Example | Code? |
|---|---|---|
| 1. Configuration | another vendor's SMO that offers TS 28.532 or TMF642 | no |
| 2. Presentation | a new panel, dashboard or alert on metrics that already exist | dashboards/alerts only |
| 3. New standard | an interface the connector does not read yet | a new adapter |

Always try level 1 first. The connector reads standards, not products, so most "new vendor" work is finding out
which standards the system really offers (see `docs/ADDING-A-SOURCE.md`).

## 25.2 Level 1: another vendor, no code

```yaml
source:
  id: vendor-nms-east
  url: https://nms.example.net:9443           # standard locations are tried below this address
  mns_root: https://nms.example.net:9443/oss/3GPPManagement   # only if theirs is not at /3GPPManagement
  mns_version: v1700
  token_file: /etc/smo-observability/secrets/token
  ca_file: /etc/smo-observability/ca/vendor-ca.pem
```

Then:

```bash
smo-observability check --config vendor.yaml
```

The answer lists every interface with `supported`, `not_offered`, `unauthorized`, `unreachable`, `tls_error` or
`invalid`, the alarm interface chosen, and which filled-in locations were dropped because the system does not
offer them. `invalid` is the interesting one: the system answered, but not in the standard's shape. Capture a
sanitized response and compare it with the OpenAPI definition before deciding who is wrong; the TMF642 `id` case
(GAP-14) shows that the first reading can be the wrong one.

A vendor deviation is reported to the vendor, not patched into the core. The moment the core contains
`if vendor == "X"`, every future change has to be tested against X.

## 25.3 Level 2: a metric, a panel, an alert

**A new metric.** All metrics are declared in `metrics/exporter.py` (`Instruments`). Rules:

- Name: `smo_<what>_<unit>` (`_total` for counters, `_seconds` for durations).
- Labels: only bounded values. `source`, `severity`, `nf` (the ManagedElement DN, bounded by the number of NFs),
  `interface`. **Never** an alarm id, a timestamp, a free text, or a full object DN.
- Missing data is absent, not zero. A PM counter the producer did not report must not become 0 on a graph.

After adding one, regenerate the catalog: `python tools/gen_metrics_catalog.py` (CI fails if `docs/METRICS-CATALOG.md`
is out of date).

**A dashboard panel.** Dashboards are generated, never edited as JSON by hand:

```bash
python dashboards/build_dashboards.py        # writes dashboards/*.json and the charm's copies
python dashboards/check_queries.py           # every query uses an exported metric
python charm/sync_assets.py                  # the charm ships the same files
```

Each dashboard is a function in `build_dashboards.py` that returns panels built by small helpers; queries use the
COS data source variables (`${prometheusds}`, `${lokids}`) so the same JSON works in any COS.

**An alert rule.** `alert-rules/smo-observability.rules` (Prometheus rule format). Write the "for" duration so a
single missed scrape does not page anyone, and put the runbook action in the annotation. `check_queries.py` checks
alert expressions too.

## 25.4 Level 3: a new standard adapter, using TMF642 as the worked example

TMF642 was added after the 3GPP Fault MnS, in one commit (`02a366b` in the repository history), without touching
the alarm store, the metrics or the dashboards. That is the point of the design: a new source of alarms only has to
deliver the same `Alarm` objects. The steps, with the files that commit changed:

### Step 1. Read the standard, not a product

Collect the resources and fields you need from the official specification (for TMF642 v4.0.0: `GET /alarm` with
TMF630 paging, `POST /hub` and `DELETE /hub/{id}` for events, the Alarm resource and the four event types). Write
down the mapping to the normalized model before writing code:

| TMF642 | `Alarm` field | Note |
|---|---|---|
| `id` | `alarm_id` | integer in v4.0.0, string in v5: store as text |
| `alarmedObject.id` | `object_instance` | |
| `perceivedSeverity` (lower case) | `severity` (upper case) | `state: cleared` overrides to CLEARED |
| `ackState` | `ack_state` | |
| `alarmRaisedTime`, `alarmChangedTime`, `alarmClearedTime` | `raised`, `changed`, `cleared` | |

### Step 2. The adapter module

`adapters/tmforum/tmf642.py` follows the same contract as `adapters/threegpp/fault.py`, so `runtime.py` can use
either:

| Member | Purpose |
|---|---|
| `INTERFACE` | name used in metrics labels, capabilities and configuration (`tmf642-alarm-management`) |
| `CALLBACK` | path the notification server routes to this adapter (`/notifications/tmf642`) |
| `write_patterns(settings)` | the only non-GET requests allowed, registered with the HTTP guard; empty unless `fault.subscribe` |
| `alarms()` | full list, paged, mapped to `Alarm`; active ones only |
| `alarm_count()` | standard counts when the interface has them (TMF642 has none: returns `{}`) |
| `subscribe(secret)`, `unsubscribe()`, `owns(url)` | own subscription only; `owns` protects foreign subscriptions during crash cleanup |

Plus pure mapping functions, `to_alarm` and `event_to_notification`, that turn TMF642 events into the TS 28.532
notification form the alarm store already understands. Keeping those pure (no network) makes them trivial to test.

### Step 3. Configuration

New fields in `configuration/settings.py`: `source.tmf642_base` (https only) and the `fault.interface` choice, with a
validator that refuses `tmf642-alarm-management` without a base. Since the `source.url` change, also add the
standard location to `STANDARD_PATHS` so the system's address alone is enough, and decide what `auto` should do
when several alarm interfaces are offered (`discovery/resolve.py`).

### Step 4. Discovery probe

One GET in `discovery/capabilities.py` that proves the interface exists and has the standard's shape
(`GET {base}/alarm?limit=1` must return a JSON list). Errors are classified, never raised.

### Step 5. Runtime and notification server

`runtime.py` picks the adapter from `settings.fault_interface()`; `server/app.py` routes `CALLBACK` to a handler that
converts each event and calls `AlarmStore.notify`. Because the result codes (`accepted`, `duplicate`, `late`,
`out_of_order`, `invalid`) are the same, the metric `smo_notifications_received_total{interface="tmf642-..."}` works
unchanged.

### Step 6. Mock routes and tests

Routes in `tests/mock_producer.py` written from the specification, then `tests/integration/test_tmf642.py`: list
paging, mapping, hub subscribe and delete, event handling, and that the guard refuses everything else.

### Step 7. Live test and evidence

Run against a real system, save `tests/interoperability/evidence/<date>-<system>-<interface>-live.md`, add rows
to `docs/TEST-REPORT.md`.

### Step 8. Charm and documentation

Charm options (`tmf642-base`, `fault-interface`), a state test that the rendered configuration validates, and the
documents: `CONFIGURATION.md`, `STANDARDS-MATRIX.md`, `DATA-SOURCE-MATRIX.md`, `INTEROPERABILITY-GAPS.md`,
`JUJU-DEPLOYMENT.md`, `ADDING-A-SOURCE.md`, `CHANGELOG.md`.

## 25.5 Checklist for any new adapter

- [ ] Specification and version named in the module docstring.
- [ ] Reads through `GuardedClient` only; writes (if any) registered via `write_patterns`, own resources only.
- [ ] Output is the normalized model; no new label with unbounded values.
- [ ] Discovery probe with classified errors.
- [ ] Mock routes from the specification; unit and integration tests; a resilience case (missed event, restart).
- [ ] Configuration validated (https, required combinations); charm option and state test.
- [ ] Documents above updated; `tools/check_docs.py` passes.
- [ ] Live evidence before calling it supported; until then the matrix says "mock only".

## 25.6 Ideas that fit the design

From `docs/ROADMAP.md` and the gap analysis: TS 28.532 heartbeat notifications as a "producer alive" signal
(GAP-07); CM change notifications (`notifyMOICreation`, `notifyMOIAttributeValueChanges`) for an inventory change
log; PM history backfill through Prometheus remote write; an OTLP exporter for events; O-RAN O2ims inventory and
alarms once a system offers them. Each one is an adapter or an exporter with the same contract and checklist.

## 25.7 Exercises

1. Point the connector at a system with only TMF639. What does `check` report, and which loops run?
2. Add a gauge that counts managed elements per source (name it by the rules in 25.3), set after each inventory
   read. Regenerate the
   catalog, add a stat panel to dashboard 06, run the checks.
3. Write the mapping table (step 1) for TS 28.532 heartbeat notifications.

## 25.8 Summary

Configuration first, presentation second, code last. When code is needed, a new adapter delivers the same
normalized objects through the same guarded client, with a probe, mock routes, tests, live evidence and updated
documents; nothing downstream has to change.
