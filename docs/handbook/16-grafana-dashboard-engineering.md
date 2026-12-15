# Chapter 16 — Grafana dashboard engineering

**Learning objectives.** Explain why the dashboards are generated from Python; read a dashboard definition; use
variables and COS data source variables; choose panel types for NOC use; make "no data" visible; and add a panel
the right way.

**Key terms:** dashboard, panel, data source, variable, template, stat, time series, table, geomap, thresholds,
overrides, provisioning, dashboard as code.

---

## 16.1 Dashboards as code

The JSON a Grafana dashboard is stored as is long, repetitive and hard to review. Edited by hand, ten dashboards
drift apart: a colour here, a threshold there, a query that still uses a renamed metric. So the repository keeps
one Python file, `dashboards/build_dashboards.py`, that generates every dashboard. CI regenerates them and fails if
the committed JSON differs, and `check_queries.py` fails if any query uses a metric the connector does not export.

| Dashboard | Purpose |
|---|---|
| 01 Network operations overview | alarm counts by severity, managed elements, disabled NFs, intents, data freshness, trends |
| 02 Fault management | active alarms by NF and severity, lifecycle events from Loki |
| 03 Alarm analysis and trends | rates, time to clear and acknowledge, top talkers |
| 04 RAN performance | PM measurements from TS 32.435 files |
| 06 Network function inventory | TMF639 / ProvMnS elements, states, versions |
| 08 Geographic network overview | elements on a map from TMF639 coordinates |
| 15 Intent-based service assurance | TS 28.312 intent reports |
| 19 Connector health | collection durations, failures, leader, certificates |
| 20 Standards and interface availability | which standard is offered, reachable, authorized |
| 21 Cross-domain service assurance (optional) | network alarms next to node and Kubernetes metrics |

Missing numbers (05, 07, 09, ...) are dashboards from the original plan that need a standardized source MiniSMO
does not offer yet; `docs/DASHBOARDS.md` lists them and why.

## 16.2 Anatomy of a generated panel

```python
d.panel("stat", f"{s.title()} alarms", [q(f'sum(smo_alarms_active{{source=~"$source",severity="{s}"}})')],
        w=6, h=4, thresholds=[{"color": "green", "value": None}, {"color": c, "value": 1}],
        options={"colorMode": "background", "graphMode": "area", "reduceOptions": {"calcs": ["lastNotNull"]}},
        description=f"Active alarms with perceivedSeverity {s}.")
```

- `"stat"`: one big number; right for "how many critical alarms now".
- `q(...)`: a Prometheus query; `$source` is the dashboard variable.
- `w=6, h=4`: grid size (24 columns wide).
- thresholds: green at 0, the severity colour from 1.
- `description`: shown as the panel's (i) tooltip; every panel says what it shows and from which standard.

## 16.3 Variables

| Variable | Defined as | Use |
|---|---|---|
| `prometheusds`, `lokids` | data source variables | COS provisions its own data sources; dashboards refer to them by variable, so the same JSON works in any COS |
| `source` | `label_values(smo_interface_up, source)` | several SMOs side by side |
| `nf`, `nf_type` | `label_values(smo_managed_element_info{source=~"$source"}, nf)` | filter by network function |
| `severity` | custom list | filter fault panels |

## 16.4 Rules for NOC dashboards

1. **No data is not green.** A stat with no data shows "No data", never a green 0. Freshness panels show seconds since
   each data type last arrived, orange after 10 minutes, red after 30 (example values).
2. **Colours mean severity, consistently.** The same colour per severity everywhere (`sev_overrides`).
3. **Every panel says where its data comes from.** Descriptions name the standard (TS 28.532, TMF639, TS 32.435).
4. **Reachability is not health.** "Interface up" means the connector's last request worked, not that the SMO is
   healthy inside. The panel description says so.
5. **Details in Loki.** Tables of individual alarm events come from Loki queries, not from labels.

## 16.5 Adding a panel

```bash
$EDITOR dashboards/build_dashboards.py          # add d.panel(...) in the right dashboard function
python dashboards/build_dashboards.py
python dashboards/check_queries.py
python charm/sync_assets.py                     # charm/src/grafana_dashboards/ gets the same JSON
python -m pytest -q && git commit
```

Never edit the JSON in Grafana and export it back: the next generation would overwrite it. Use Grafana's editor to
try a query, then copy the query into the Python.

## 16.6 How dashboards reach Grafana

The charm's `GrafanaDashboardProvider` sends the JSON over the `grafana-dashboard` relation; COS's Grafana
provisions them into a folder for the model. Optional dashboard 21 is added only when `cross-domain-dashboard=true`,
because it needs node-exporter and kube-state-metrics in the same Prometheus.

**Not yet verified:** the dashboards have not been rendered in a running COS Grafana. The lab run will check
layout, units and empty states and add screenshots here.

## 16.7 Exercises

1. Add a stat "Late notifications (1 h)" to dashboard 19 using `smo_notifications_received_total{result="late"}`.
2. Why does the overview use `or vector(0)` for "Operationally disabled" but not for the alarm counts?
3. Change the freshness thresholds to match a 5-minute PM interval. Where is that value defined?

## 16.8 Summary

Dashboards are code: generated, checked against the exported metrics, delivered by the charm. They name their
sources, keep severity colours consistent, and never show missing data as healthy.
