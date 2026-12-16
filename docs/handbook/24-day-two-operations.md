# Chapter 24 — Day-two operations and troubleshooting

**Learning objectives.** Run the connector in production: routine tasks, upgrades, certificate and token rotation,
capacity, and a fault-finding method that works along the chain from SMO to Grafana.

**Key terms:** runbook, rotation, refresh, rollback, staleness, cardinality, alert fatigue, chain of custody.

The alert-by-alert runbook is `docs/TROUBLESHOOTING.md` (every alert is described there under its name; the rules
themselves carry a short hint in their description and no links, because they are shown to operators who may not
have access to this repository). This chapter adds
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
| Turn on notifications | lab: `bash install-lab.sh --notifications`; by hand: TLS relation, a reachable port, `callback-base-url`, `fault-subscribe=true` (`docs/JUJU-DEPLOYMENT.md`) | `smo_subscription_active == 1`, `result="accepted"` growing |
| COS ingress switched to HTTPS | give the connector COS's CA: `receive-ca-cert` relation (chapter 17) | Loki panels keep data; no `Cannot flush` lines in the container log |
| Promote a tested revision | GitHub Actions > `promote` (revision, resource revision, channel) | `juju info kaldrivon-smo-observability-k8s` shows it in the channel |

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

## 24.7 Upgrades in practice

A refresh restarts the connector's pod. What that means for each data path, as observed in the lab with revisions
9 to 12:

| Path | During the restart | After |
|---|---|---|
| Alarm polling | one or two polls missed | the first poll reconciles everything; nothing is lost, because the alarm list is state |
| Alarm notifications | the subscription is deleted on stop and created again on start | notifications in the gap are covered by the first poll |
| PM files | none fetched for a minute | the next file listing picks up anything announced meanwhile |
| PM stream | the producer sees the connection close (code 1012) | MiniSMO from 5dfe896 reconnects for the next period, nothing lost; older builds lost two periods |
| Logs | lines written while the container restarts are not forwarded | normal |
| Counters | all counters start at 0 again (Prometheus `rate()` and `increase()` handle the reset) | labelled counters appear when their first value arrives; the stream counters show 0 from revision 11 |

Practical order for an upgrade: refresh in a quiet minute, watch `juju status --watch 5s` until active/idle, run
`show-collection-statistics` once right away (interfaces up), and once more after one PM period (files, stream).
Promote the revision to the next channel only after that second check: that is how revisions 10 and 12 reached
`latest/beta`.

## 24.8 Cases from the lab

These happened while this project was built. Each is written as symptom, first look, cause, fix and lesson,
because the same shapes recur in production.

**Case 1: "The PM dashboard is empty."** First look: `show-collection-statistics` showed `smo_pm_files_total` absent
and `curl .../files` on MiniSMO returned `[]`. Cause: MiniSMO produces PM files only for a PerfMetricJob, and none
existed. Fix: create a job with an OPERATE token (the lab script's last stage), or use MiniSMO's default
`demo-default` job in newer builds. Lesson: walk the chain to layer 3 before suspecting the connector; "the SMO has no
data" is a valid answer.

**Case 2: "Dashboards show 0 active alarms, MiniSMO shows several."** First look: Grafana Explore with
`smo_alarms_active` returned the right numbers. Cause: the panel used table-format instant queries, which a bar gauge
renders as one value. Fix: time-series format (revision 6). Lesson: if Explore and the panel disagree, the panel is
wrong.

**Case 3: "No stream data."** First look: `show-collection-statistics` had no `smo_stream_*` lines, and
`pebble logs -n 500 | grep stream` found nothing. Cause: nothing was wrong. The connector had been refreshed minutes
earlier, the producer had not yet reconnected, labelled counters only appear after their first value, and 500 log
lines covered only a few minutes. Ten minutes later: one connection, 11 info and 11 data units. Fixes anyway: stream
counters start at 0 (revision 11), and the advice to search 20,000 lines. Lesson: before calling something broken,
check when the component last restarted (the `streaming.ready` timestamp told us).

**Case 4: "The alarm log and most frequent problems are empty."** First look: every Prometheus panel had data, only
Loki panels were empty. The container log showed Pebble failing to push with "certificate signed by unknown
authority". Cause: HTTPS for Grafana (revision 8) also put Loki's push address behind the COS lab CA. Fix:
`receive-ca-cert` relation (revision 12). Lesson: pull paths (Prometheus) and push paths (logs, notifications) fail
differently; when only one kind breaks, look at what changed in TLS.

**Case 5: "SSH to the VM times out after COS is installed."** First look: port 22 closed, port 80 open on the VM
address. Cause: the load balancer had been given the VM's own address. Fix: a separate address, checked by the
script. Lesson: never let a Kubernetes service own the address you use to manage the node.

**Case 6: "The stream closes after 40 seconds."** (development, MiniSMO 0241fc0.) First look: the producer's log
showed the WebSocket closed by the consumer. Cause: the web server's keep-alive pings went unanswered by that MiniSMO
build. Fix: pings off in the connector; MiniSMO answers pings from 5dfe896. Lesson: interoperability faults often sit
in the protocol details both sides consider "obviously standard".

## 24.9 What is not monitored yet

Two things in this chain have no alert today. The log push from Pebble to Loki can fail silently: Case 4 was found by
looking at a dashboard, not by an alert. And a PerfMetricJob deleted on the SMO shows only as
`SmoPerformanceDataMissing` after the staleness window. A Loki-side rule on "no lines from the connector for 15
minutes" would cover the first; it belongs in COS's own alerting, not in the connector.

## 24.10 Exercises

1. The SMO's token is revoked. List, in order, what changes in metrics, status and alerts.
2. Notifications show 30 % `late`. Is that a problem? What would you check?
3. Write the Alertmanager route that sends `domain="fault"` alerts to the NOC and the rest to the platform team.
4. You refresh the connector at 10:02. When is the first moment `show-collection-statistics` can show stream data
   units, with a 5-minute PerfMetricJob?
5. Explain Case 4 to a colleague who knows Prometheus but not Loki, in three sentences.

Answers: 3. One way, in the Alertmanager configuration COS manages:

```yaml
route:
  receiver: platform
  routes:
    - matchers: ['domain="fault"']
      receiver: noc
receivers:
  - name: platform
  - name: noc
```

(add the notification settings, e-mail or webhook, to each receiver). 4. MiniSMO sends the 10:05 period at about
10:06; the connector holds the first data units until it has seen a second period end, so data units count from about
10:11. 5. Prometheus fetches metrics from the connector, so a certificate on the Loki side cannot stop it. Logs are
pushed by the connector to Loki, and the connector refused Loki's new certificate. Metrics kept flowing while logs
stopped.
