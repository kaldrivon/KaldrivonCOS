# Chapter 24 — Day-two operations and troubleshooting

**Learning objectives.** Run the connector in production: routine tasks, upgrades, certificate and token rotation,
capacity, and a fault-finding method that works along the chain from SMO to Grafana.

**Key terms:** runbook, rotation, refresh, rollback, staleness, cardinality, alert fatigue, chain of custody.

The alert-by-alert runbook is `docs/TROUBLESHOOTING.md` (every alert rule links to its section). This chapter adds
the method and the routine work.

---

## 24.1 The method: walk the chain

```text
SMO data  ->  standard interface  ->  connector  ->  Prometheus / Loki  ->  Grafana / Alertmanager
   (3)              (2)                   (1)               (4)
```

1. **Is the connector up?** `juju status`; `smo_connector_uptime_seconds`; `smo_leader` (a standby collects nothing).
2. **Can it reach the interface?** `smo_interface_up`, `check-connectivity`; statuses `unreachable`, `tls_error`,
   `unauthorized`, `not_offered`, `invalid` tell you which layer.
3. **Does the SMO have the data?** Compare `smo_alarm_count_reported` (the SMO's own count, where the interface has
   one) with `smo_alarms_active`. Look at the SMO's own screen.
4. **Does COS receive it?** `up{juju_application=...}` in Prometheus; the Loki stream; the dashboard folder.

Stop at the first layer that fails. Most problems are at layer 2 (network, certificate, token).

## 24.2 Routine tasks

| Task | How | Watch afterwards |
|---|---|---|
| Rotate the SMO token | `juju update-secret smo-credentials token=<new>` | no `smo_authentication_failures_total` increase |
| SMO certificate renewed (new self-signed) | `trust-producer-certificate`, compare fingerprint, confirm | status leaves "certificate not trusted" |
| SMO certificate from a CA | nothing, if the CA is trusted (`trusted-ca` or the stored CA) | `smo_certificate_expiry_timestamp_seconds` |
| Upgrade the connector | `juju refresh kaldrivon-smo-observability-k8s --channel=<channel>` | `smo_connector_info{version}`, status active |
| Roll back | `juju refresh ... --revision=<previous>` | same |
| SMO upgraded | `check-connectivity`; new certificate? new MnS version in the path (`mns-version`)? | statuses, `source.resolved` event |
| Add a second SMO | deploy a second application with its own `source-id`, secret and `smo-url` | `source` variable in dashboards |
| Turn on HA | `juju config ... ha-mode=kubernetes-lease`; `juju add-unit ...` (deployed with `--trust`) | exactly one `smo_leader == 1` |
| Turn on notifications | TLS relation, NodePort, `fault-subscribe=true`, `callback-base-url` (LAB-QUICKSTART section 8) | `smo_subscription_active == 1`, `result="accepted"` growing |

## 24.3 Reading notification quality

With subscriptions on, three numbers describe how good the SMO's notifications are:

```promql
sum by (result) (rate(smo_notifications_received_total[1h]))          # accepted / late / duplicate / out_of_order / invalid
sum by (kind) (rate(smo_alarm_reconcile_corrections_total[1h]))        # what the list read had to fix
```

Some `late` is normal (the list read sees a change a few seconds before the notification arrives). Corrections of
kind `cleared` or `new` that are *not* followed by a late notification mean the SMO lost an event; collect the
alarm ids from Loki (`reason="reconciled"`) and report them to the SMO vendor with the evidence. This is exactly how
GAP-15, GAP-16 and GAP-17 were found and fixed in MiniSMO.

## 24.4 Capacity

| Item | Measured / rule |
|---|---|
| Connector memory | 53 MB RSS, one SMO, one NF (live run); grows with alarm count and PM series |
| CPU | 0.32 % of one core average at a 30 s poll |
| Series per SMO | grows with severities x NFs for alarms; PM adds `measurements x objects`, capped by `max-pm-series` (count yours with `count({__name__=~"smo_.*"})`) |
| Scrape size | 21.7 kB in the live run |
| Loki volume | two to four events per alarm lifetime |

Large networks: raise `fault-poll-interval` (notifications carry the real-time part), set a measurement allowlist,
and consider `pm-per-object=false` for dashboards that only need NF totals.

## 24.5 Avoiding alert fatigue

The rules alert on aggregates and on the observability chain, not on each network alarm (the SMO already does
that). Tune the example thresholds (storm size, staleness, PRB) to the network, route connector-health alerts to the
platform team and network alerts to the NOC in Alertmanager, and silence during planned SMO maintenance.

## 24.6 Diagnostic bundle for support

```bash
juju status -m smo --relations > status.txt
juju run kaldrivon-smo-observability-k8s/0 diagnostic-report > report.txt     # no secrets: paths only
juju debug-log -m smo --replay --include kaldrivon-smo-observability-k8s > debug.txt
```

The diagnostic report contains the rendered configuration (with secret file paths, never values), capabilities and
counters.

## 24.7 Exercises

1. The SMO's token is revoked. List, in order, what changes in metrics, status and alerts.
2. Notifications show 30 % `late`. Is that a problem? What would you check?
3. Write the Alertmanager route that sends `domain="fault"` alerts to the NOC and the rest to the platform team.
