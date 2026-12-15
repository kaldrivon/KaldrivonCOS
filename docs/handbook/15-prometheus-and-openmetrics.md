# Chapter 15 — Prometheus and OpenMetrics

**Learning objectives.** Explain the pull model, metric types and labels; read the connector's `/metrics`;
understand cardinality and why alarm ids are never labels; write PromQL for alarm and PM questions; and read the
connector's alert rules.

**Key terms:** time series, sample, scrape, exposition format, OpenMetrics, counter, gauge, histogram, label,
cardinality, PromQL, instant vector, range vector, `rate`, `increase`, aggregation, recording rule, alert rule,
`for`, staleness.

---

## 15.1 The model in five sentences

Prometheus **pulls**: every scrape interval it fetches `GET /metrics` from each target. The answer is text, one
line per **time series** (a metric name plus a set of **labels**) with its current value. Prometheus stores each
value with the scrape time. Queries in **PromQL** select series by name and labels and compute over time. Alert
rules are PromQL expressions that fire when they return something for long enough.

## 15.2 What the connector exposes

Lines in the exposition format. The three counter values are from the live run against MiniSMO on 2026-12-15;
the first three lines show the format with illustrative values:

```text
smo_interface_up{interface="3gpp-fault-mns",source="minismo-072"} 1.0
smo_alarms_active{severity="CRITICAL",source="minismo-072"} 1.0
smo_alarms_active_by_nf{nf="SubNetwork=Lab,ManagedElement=LAB-DU-1",severity="MAJOR",source="minismo-072"} 2.0
smo_notifications_received_total{interface="3gpp-fault-mns",result="accepted",source="minismo-072"} 81.0
smo_notifications_received_total{interface="3gpp-fault-mns",result="late",source="minismo-072"} 12.0
smo_alarm_reconcile_corrections_total{kind="new",source="minismo-072"} 7.0
```

The full list, with types and labels, is generated from the code into `docs/METRICS-CATALOG.md`. Groups:

| Group | Examples |
|---|---|
| Fault | `smo_alarms_active`, `smo_alarms_active_by_nf`, `smo_alarms_unacknowledged`, `smo_alarm_events_total`, `smo_alarm_time_to_clear_seconds` |
| Notifications | `smo_notifications_received_total{result}`, `smo_subscription_active`, `smo_alarm_reconcile_corrections_total` |
| PM | `smo_pm_measurement`, `smo_pm_files_total`, `smo_pm_series`, `smo_pm_series_dropped`, `smo_pm_values_unavailable` |
| Inventory | `smo_managed_element_info`, `smo_managed_element_operational_state`, `smo_managed_element_location` |
| Intent | `smo_intent_fulfilled`, `smo_intent_target_fulfilled`, `smo_intent_target_achieved_value` |
| Connector health | `smo_interface_up`, `smo_interface_supported`, `smo_collection_failures_total`, `smo_collection_duration_seconds`, `smo_certificate_expiry_timestamp_seconds`, `smo_leader`, `smo_connector_info` |

## 15.3 Metric types

| Type | Behaviour | Ask it |
|---|---|---|
| Counter (`_total`) | only goes up; resets to 0 when the process restarts | "how many per minute?" with `rate()` / `increase()` |
| Gauge | goes up and down | "how many now?" directly |
| Histogram (`_seconds` with `_bucket`, `_sum`, `_count`) | counts observations into buckets | "how long, typically?" with `histogram_quantile()` |
| Info (`_info`, value 1) | carries text as labels | join or filter on its labels |

`rate()` and `increase()` handle counter resets, which is why counters, not gauges, are used for "things that
happened".

## 15.4 Cardinality: the one rule you must not break

Every distinct label combination is a separate series, kept in memory. `smo_alarms_active{severity}` has at most six
series per source. If the connector put `alarmId` in a label, every alarm ever raised would create a series that
stays around until it goes stale, and a busy network would push Prometheus over. So:

- alarm ids, timestamps, free text and full object DNs never become labels (a test checks that `alarmId` never
  appears in the exposition);
- the `nf` label is the ManagedElement DN only (bounded by the number of NFs, see `managed_element()` in chapter 4);
- PM series are capped by `cardinality.max_pm_series`; drops are counted in `smo_pm_series_dropped`;
- measurement names can be restricted with an allowlist; `cardinality.pm_per_object: false` drops the object label.

Individual alarms belong in Loki (chapter 17), where each `alarm.*` event carries the id.

## 15.5 Missing is not zero

If a PM file did not report a counter, the connector exports nothing for it, and Grafana shows "No data". Exporting
0 would claim a measured zero (no traffic, no drops) that nobody measured. Unavailable values in files are counted in
`smo_pm_values_unavailable` instead. Freshness panels show how old each kind of data is.

## 15.6 PromQL you will use

```promql
# active critical alarms per source
sum by (source) (smo_alarms_active{severity="CRITICAL"})

# new alarms in the last 10 minutes, excluding the ones found at start-up
sum by (source) (increase(smo_alarm_events_total{event="new", reason!="initial_sync"}[10m]))

# the 5 NFs with most active alarms
topk(5, sum by (nf) (smo_alarms_active_by_nf))

# share of notifications that the list read had to correct (notification quality of the SMO)
sum(rate(smo_alarm_reconcile_corrections_total[1h])) / sum(rate(smo_notifications_received_total[1h]))

# seconds since alarms were last read
time() - max by (source) (smo_alarm_last_reconcile_timestamp_seconds)

# interfaces down
smo_interface_up == 0
```

Read `sum by (source) (X)` as "add X up, keeping one result per source". `[10m]` turns a series into the last ten
minutes of samples (a range vector), which `increase` needs.

## 15.7 Alert rules

`alert-rules/smo-observability.rules` ships with the charm (via the scrape relation). Two design choices:

1. **No alert per network alarm.** The SMO already alerts on each alarm. These rules alert on aggregates (critical
   alarms present, alarm storms, NFs disabled) and on the observability chain itself (interface down, data stale,
   certificate expiring, subscription lost).
2. **Example thresholds are labelled as examples.** "50 new alarms in 10 minutes" is not a 3GPP number; tune it.

```yaml
- alert: SmoAlarmStorm
  expr: sum by (source) (increase(smo_alarm_events_total{event="new",reason!="initial_sync"}[10m])) > 50
  for: 0m
  labels: {severity: warning, domain: fault}
```

`for` is how long the expression must stay true before the alert fires; it filters out a single bad scrape.

## 15.8 Exercises

1. Write PromQL for "NFs that have at least one MAJOR or CRITICAL alarm".
2. Why is `rate(smo_alarms_active[5m])` meaningless? What would you use instead?
3. A restart reset `smo_notifications_received_total` to 0. What does `increase(...[1h])` show across it, and why?

## 15.9 Summary

The connector exports bounded, typed series; counts things that happen with counters and states with gauges; keeps
missing data missing; and pushes individual alarms to Loki instead of labels. PromQL and alert rules build on that
without surprises.
