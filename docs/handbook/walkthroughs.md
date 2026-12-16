# End-to-end walkthroughs

Eleven short, complete exercises that cross several chapters. Each lists what you need, the steps, and what you
should see. Walkthroughs 1, 2, 4, 5 and 7 were carried out in development against MiniSMO; 3, 8, 9, 10 and 11 in
the user's Windows lab (December 2026), 6 included.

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

## W3. From zero to dashboards in a VM — run in the lab

Needs: a Windows or Linux laptop with 16 GB RAM, Multipass, MiniSMO reachable from the VM, a READ token.

1. Create the VM and copy the script in (`docs/LAB-QUICKSTART-WINDOWS.md`, sections 4-6).
2. `bash install-lab.sh`; answer the address, the token and the fingerprint question.
3. Open Grafana at the printed address; log in with the printed password.

Expect (lab, 30-45 minutes): `juju status -m smo` shows the connector `active`, "5 interface(s) available", and three
SAAS entries `active`; dashboard 02 shows MiniSMO's active alarms per severity; dashboard 03 shows new and cleared
alarms per hour; dashboard 20 lists which standards MiniSMO offers. PM stays empty until W9.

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

## W6. Failover — run in the lab

Needs: the lab from W3 (with W9 for the callback Service). Everything below is automated in `tests/lab/ha-test.sh`,
which also restores the lab afterwards; by hand:

1. `juju config kaldrivon-smo-observability-k8s ha-mode=kubernetes-lease`;
   `juju scale-application kaldrivon-smo-observability-k8s 2`.
2. `sudo k8s kubectl -n smo get pods -L smo-observability/role`: one `leader`, one `standby`.
3. `show-collection-statistics` on each unit: `smo_leader 1` on the leader only.
4. If `smo-callbacks` exists, its selector must include `smo-observability/role: leader` (the installer adds it when
   HA is on at install time; otherwise patch it, see `docs/HIGH-AVAILABILITY.md`).
5. Delete the leader pod and watch the roles.

Expect (lab, 2026-12-16, revision 17): the standby becomes leader within seconds (3 s measured), collects at once,
the callback Service follows it, and the deleted pod returns as standby. The first run (revision 15) found that a
pod starting as standby was never labelled `standby`; that was fixed before the re-run.

## W7. Switch alarm standard — run live

Point the connector at the same SMO with `fault.interface: tmf642-alarm-management` (or `auto` against a TM
Forum-only system). Expect: same alarms, same metrics, `interface="tmf642-alarm-management"` on notification
counters; severity changes as `AlarmAttributeValueChangeEvent`.

## W8. Rotate a token and a certificate — run in the lab

**Token.** Needs a new MiniSMO token with the same rights as the old one (READ, plus SUBSCRIBE when notifications
are on).

1. Store it through a file, checked before use; the hidden prompt shows nothing while you paste:
   ```bash
   read -rsp "New token: " T; echo; printf '%s' "$T" > ~/newtoken && chmod 600 ~/newtoken && unset T
   [ -s ~/newtoken ] && echo "length: $(wc -c < ~/newtoken)" || echo "EMPTY - paste again"
   juju update-secret smo-credentials token#file=$HOME/newtoken && rm ~/newtoken
   ```
2. Expect a `secret-changed` hook in `juju debug-log`, status `active`, all `smo_interface_up` 1 in
   `show-collection-statistics`.
3. Only then revoke the old token in MiniSMO, and check `show-collection-statistics` once more.

Seen in the lab (2026-12-16): the first attempt stored an empty value (the paste had not landed in the hidden
prompt). The charm went to `blocked` ("credentials-secret has no `token` value") and left the running connector on
the old token, so nothing stopped; the length check in step 1 was added because of it. The second attempt passed:
`active`, four interfaces up, still up after the old token was revoked (TEST-REPORT L63). The stream counters read 0
for a few minutes after, because applying the token restarts the connector and MiniSMO reconnects for the next period.

**Certificate.** MiniSMO issues a new northbound certificate (same key, new fingerprint) when the address it
advertises changes.

1. MiniSMO: SYSTEM > Settings > General, section "Platform and northbound", field "Address given to other
   systems": set it to a name, for example `minismo.lab`.
2. Expect `check-connectivity` to show `tls_error` on every interface, and the status "certificate changed or no
   longer trusted" (revision 14 and later; earlier revisions kept showing `active` until the next rediscovery).
3. `trust-producer-certificate`, compare the fingerprint with MiniSMO's Northbound > API & Webhooks page (not the
   Access tab: that is the web UI's certificate, a different one), confirm with
   `fingerprint=...`; expect `active`.
4. Clear the advertised host again (the certificate keeps its names and does not change a second time). While it is
   set, PM file downloads to `minismo.lab` fail if the VM cannot resolve that name; the stream and alarms are not
   affected.

Seen in the lab (2026-12-16, TEST-REPORT L64): `check-connectivity` showed `tls_error` on every interface at once;
the new fingerprint was confirmed against MiniSMO's Northbound > API & Webhooks page and everything came back. The
status kept saying `active` in revision 13, which led to the clearer status of revision 14. A wrong turn worth
remembering: MiniSMO's Settings > Access tab shows a fingerprint too, but of the web UI's certificate, not the API's.

## W9. Turn on notifications and PM streaming — run in the lab

Needs: W3 done; a SUBSCRIBE token; for PM, an OPERATE token (only to create the jobs).

1. `bash install-lab.sh --notifications` (or answer "Y" at the end of W3).
2. Make MiniSMO trust the connector: import `~/smo-lab-ca.pem` (FCAPS > NF Security > Certificates > IMPORT CA...,
   notification receivers), or confirm the receiver by its fingerprint on newer builds.
3. Give the OPERATE token when asked; the script creates the stream job (and the file job unless `demo-default`
   exists).
4. Wait two PM periods (about 10 minutes), then `juju run kaldrivon-smo-observability-k8s/0 show-collection-statistics`.

Expect (lab, revision 10): `smo_notifications_received_total` for the fault, file and streaming interfaces;
`smo_pm_files_total{result="parsed"}` growing; `smo_stream_connections 1`; `smo_stream_units_total` for `info` and
`data` growing; `smo_pm_series` unchanged when the stream starts (stream and files fill the same series). In MiniSMO's
PerfMetricJobs table, `cos-stream` shows "Sent <time> on <stream address>".

## W10. Repair logs after turning on HTTPS for COS — run in the lab

Symptom: Prometheus panels have data, Loki panels ("Alarm log", "Most frequent problems") say "No data".

1. `sudo k8s kubectl -n smo logs kaldrivon-smo-observability-k8s-0 -c connector --tail=3000 | grep -i flush | tail -3`
   shows `certificate signed by unknown authority`.
2. `juju refresh kaldrivon-smo-observability-k8s --channel latest/edge` (revision 12 or later).
3. `juju offer cos.ca:send-ca-cert cos-ca`, then
   `juju integrate kaldrivon-smo-observability-k8s:receive-ca-cert admin/cos.cos-ca`.
4. Grafana Explore, Loki, code mode: `{juju_application="kaldrivon-smo-observability-k8s"}`, last 15 minutes.

Expect (lab, 2026-12-16): debug log "1 CA certificate(s) written for log forwarding"; the pod shows one restart; no
new "Cannot flush" lines; 38 log lines in Explore within three minutes. The alarm panels fill with the next alarm
events.

## W11. Test a revision and promote it — run in the lab

1. `juju refresh kaldrivon-smo-observability-k8s --channel latest/edge`; wait for active/idle.
2. Right away: `show-collection-statistics` (interfaces up). After two PM periods: again (files, stream).
3. If both are right: GitHub > Actions > `promote`, with the charm revision, its resource revision and
   `latest/beta`.

Expect: `juju info kaldrivon-smo-observability-k8s` (or the workflow log) lists the revision under `beta`. Revisions
10 and 12 went to `latest/beta` this way on 2026-12-16.
