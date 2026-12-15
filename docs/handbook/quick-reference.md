# Quick reference

Fourteen one-screen references. Details are in the chapters named in each heading.

## Q1. Connector CLI (ch. 4, 21)

```bash
smo-observability validate --config c.yaml          # configuration only
smo-observability discover --config c.yaml          # which interfaces the source offers
smo-observability check --config c.yaml             # discover + alarm count + inventory
smo-observability run --config c.yaml               # the service
smo-observability fetch-certificate --url https://smo:8770
smo-observability --version
```

## Q2. Minimal configuration (ch. 4, CONFIGURATION.md)

```yaml
source: {id: smo-a, url: "https://smo:8770", token_file: ./secrets/token, ca_file: ./secrets/smo.pem}
fault: {poll_interval_s: 60, subscribe: false}      # interface: auto (default)
```

## Q3. Charm options you will set (ch. 12)

`smo-url`, `source-id`, `credentials-secret`, `fault-subscribe`, `callback-base-url`, `ha-mode`,
`pm-allowed-file-hosts`, `measurement-allowlist`, `cross-domain-dashboard`. Override locations only if non-standard:
`mns-root`, `tmf639-base`, `tmf642-base`.

## Q4. Charm actions (ch. 12)

`check-connectivity`, `discover-capabilities`, `show-enabled-interfaces`, `validate-config`,
`show-collection-statistics`, `show-subscription-status`, `reconcile-alarms`, `show-standards-coverage`,
`diagnostic-report`, `trust-producer-certificate [fingerprint=...]`, `forget-producer-certificate`, `show-stream-target`.

## Q5. Juju (ch. 11)

```bash
juju deploy kaldrivon-smo-observability-k8s --channel=latest/edge --trust
juju add-secret smo-credentials token=<T>; juju grant-secret smo-credentials kaldrivon-smo-observability-k8s
juju config kaldrivon-smo-observability-k8s smo-url=https://smo:8770 credentials-secret=<URI>
juju integrate kaldrivon-smo-observability-k8s admin/cos.prometheus-scrape   # + grafana-dashboards, loki-logging
juju status --relations; juju debug-log --include kaldrivon-smo-observability-k8s
```

## Q6. Canonical Kubernetes (ch. 10)

```bash
sudo snap install k8s --classic --channel=<N>-classic/stable && sudo k8s bootstrap && sudo k8s status --wait-ready
sudo k8s enable local-storage; sudo k8s set load-balancer.cidrs=<IP>/32 load-balancer.l2-mode=true; sudo k8s enable load-balancer
```

## Q7. kubectl (ch. 9)

```bash
kubectl -n smo get pods -L smo-observability/role
kubectl -n smo logs <pod> -c connector | jq -c .
kubectl -n smo get lease
```

## Q8. Pebble (ch. 13)

`pebble plan`, `pebble services`, `pebble checks`, `pebble logs -n 50`, `pebble restart smo-observability`.

## Q9. Interface statuses (ch. 4, 21)

`supported` ok · `not_offered` 404/405/501 · `unauthorized` 401/403 · `unreachable` TCP/DNS/timeout ·
`tls_error` certificate or host name · `invalid` answered in the wrong shape · `pending` ProvMnS, checked on first read ·
`listening` VES receiver on.

## Q10. Notification results (ch. 7, 24)

`accepted` applied · `duplicate` seen before · `late` the list read already applied it · `out_of_order` older than
the alarm's state · `invalid` not usable · `rejected` wrong callback secret.

## Q11. Key metrics (ch. 15)

`smo_alarms_active{severity}` · `smo_alarms_active_by_nf{nf,severity}` · `smo_interface_up{interface}` ·
`smo_notifications_received_total{result}` · `smo_alarm_reconcile_corrections_total{kind}` · `smo_pm_measurement` ·
`smo_managed_element_operational_state` · `smo_leader` · `smo_certificate_expiry_timestamp_seconds`.

## Q12. PromQL (ch. 15)

```promql
sum by (source) (smo_alarms_active{severity="CRITICAL"})
topk(5, sum by (nf) (smo_alarms_active_by_nf))
sum by (result) (rate(smo_notifications_received_total[1h]))
time() - max by (source) (smo_alarm_last_reconcile_timestamp_seconds)
```

## Q13. LogQL (ch. 17)

```logql
{juju_application="kaldrivon-smo-observability-k8s"} | json | event=~"alarm\\..*"
{juju_application="kaldrivon-smo-observability-k8s"} | json | alarmId="73"
{juju_application="kaldrivon-smo-observability-k8s"} | json | reason="reconciled"
```

## Q14. Standards map (ch. 6)

| Need | Standard | Resource |
|---|---|---|
| Alarms | 3GPP TS 28.532 Fault Supervision MnS | `{MnSRoot}/FaultSupervisionMnS/v1800/alarms`, `/alarmCount`, `/subscriptions` |
| Alarms (alt.) | TM Forum TMF642 v4 | `/tmf-api/alarm/v4/alarm`, `/hub` |
| Inventory | TM Forum TMF639 v4; 3GPP ProvMnS | `/resource`; `{MnSRoot}/ProvMnS/v1800/<DN>?scope...` |
| PM files | TS 28.532 file data reporting + TS 32.435 | `/fileDataReportingMnS/v1800/files?fileDataType=Performance` |
| PM file ready | TS 28.532 file data reporting | `/fileDataReportingMnS/v1800/subscriptions` → notifyFileReady |
| PM streaming | TS 28.532 streaming data reporting, GPB units TS 28.550 Annex I | producer POSTs `…/connections`, then WebSocket (receiver) |
| PM push | ONAP VES 7.x | `/eventListener/v7` (receiver) |
| Intents | TS 28.312 | IntentReport via ProvMnS |
