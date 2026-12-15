# End-to-end walkthroughs

Eight short, complete exercises that cross several chapters. Each lists what you need, the steps, and what you
should see. Walkthroughs 1, 2, 4, 5 and 7 were carried out live in this project against MiniSMO; 3, 6 and 8 need
the lab cluster and their expected results are written from the design (not yet captured).

---

## W1. First contact with an SMO (no Kubernetes) — run live

Needs: Python 3.10+, the SMO's address, a read-only token.

1. `smo-observability fetch-certificate --url https://<smo>:<port>`; compare `sha256_fingerprint` with the SMO's.
2. Save the `pem` value as `smo.pem`; write `config.yaml` with `source.url`, `token_file`, `ca_file` (chapter 23.4).
3. `smo-observability check --config config.yaml`.

Expect: a status per interface, the alarm interface chosen, active alarm count, managed element count. Against
MiniSMO 0.7.2: four interfaces `supported`, 4 alarms, 1 managed element.

## W2. Follow one alarm end to end — run live

1. Run the connector with `fault.subscribe: true` and a reachable `callback_base_url`.
2. Raise an alarm on an NF in the SMO, change its severity, clear it.
3. Watch the events: `... | jq -c 'select(.alarmId=="<id>")'`.

Expect: `alarm.new` (reason `notification`), `alarm.changed` per severity change, `alarm.cleared`; counters
`smo_notifications_received_total{result="accepted"}` up by 3 or more; no reconcile corrections for that alarm.
(Live: alarm 35, MAJOR to MINOR to MAJOR, two `notifyChangedAlarm`; alarm 73 raised and cleared in one cycle.)

## W3. From zero to dashboards in a VM — lab

`deployment/lab/install-lab.sh` in a fresh Ubuntu 24.04 VM (chapter 23). Expect: `juju status -m smo` active with
"N interface(s) available"; dashboards 01 and 02 show the SMO's alarms; dashboard 20 shows which standards are
offered.

## W4. Lose notifications on purpose — run live

1. With subscriptions on, stop delivery (for example block the callback port, or stop the connector with SIGKILL and
   start it again).
2. Change alarms in the SMO meanwhile.
3. Restore.

Expect: the next list read applies every change (`reason="reconciled"`, `smo_alarm_reconcile_corrections_total`
up); after a SIGKILL the next start deletes the orphan subscription and creates a new one.

## W5. Delete an NF — run live

Delete an NF with active alarms in the SMO. Expect (MiniSMO 0.7.2 e1246f8 and later): one `notifyClearedAlarm` per
alarm, active count to 0, no corrections. With older producers: corrections of kind `cleared` on the next list read.

## W6. Failover — lab

1. `juju config kaldrivon-smo-observability-k8s ha-mode=kubernetes-lease`; `juju add-unit kaldrivon-smo-observability-k8s`.
2. Check exactly one unit reports `smo_leader 1`.
3. Delete the leader pod.

Expect: the other unit becomes leader within about one lease duration, re-subscribes, and a list read restores the
alarm state; the callbacks Service follows the `smo-observability/role=leader` label.

## W7. Switch alarm standard — run live

Point the connector at the same SMO with `fault.interface: tmf642-alarm-management` (or `auto` against a TM
Forum-only system). Expect: same alarms, same metrics, `interface="tmf642-alarm-management"` on notification
counters; severity changes as `AlarmAttributeValueChangeEvent`.

## W8. Rotate a token and a certificate — lab

1. `juju update-secret smo-credentials token=<new>`; expect a service restart and no authentication failures.
2. Make the SMO create a new self-signed certificate; expect status "certificate not trusted"; run
   `trust-producer-certificate`, compare, confirm; expect active again.
