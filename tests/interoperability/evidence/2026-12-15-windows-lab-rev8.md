# Lab run: Windows laptop, Multipass VM, charm revision 8 (2026-12-15)

Environment: Windows laptop, Multipass VM `cos-lab` (Ubuntu 24.04, 4 vCPU, 10 GB), Canonical Kubernetes 1.36
(classic/stable), Juju 3.6.31 controller `lab`, COS Lite (Terraform module, edge), connector from Charmhub
latest/edge revision 8, MiniSMO 0.7.2 on the Windows host with its Demo Network (synthetic NFs and values).
Run and reported by the user; outputs below are copied from the terminal and Grafana.

## Install and HTTPS
- `juju status -m smo`: connector active, "5 interface(s) available"; `smo-ca` (self-signed-certificates 1/stable
  rev 727) active; SAAS prometheus-scrape, grafana-dashboards, loki-logging active.
- Traefik: "Serving at https://10.97.0.240"; relation `ca:certificates traefik:certificates`. After importing the COS
  lab CA into the Windows user's Trusted Root store, Grafana opened on https://10.97.0.240/cos-grafana with no
  browser warning.

## Notifications step (`install-lab.sh`, last stage)
- Lab CA for MiniSMO exported (subject CN=self-signed-certificates-operator, SHA-256 B2:E4:47:...:A8:CC), imported in
  MiniSMO as a notification-receiver trust anchor.
- PM jobs created with an OPERATE token: PerfMetricJob=cos-files and PerfMetricJob=cos-stream under SubNetwork=DEMO,
  both HTTP 201.
- Script result: "alarm notifications: on", "notifyFileReady: on"; stream pending (first values after two periods).
- check-connectivity: 3gpp-fault-mns, 3gpp-file-data-reporting-mns, tmf642-alarm-management,
  tmf639-resource-inventory supported; prov-mns pending (checked on first read, later supported); 8 active alarms,
  4 managed elements; alarm interface chosen by `auto`: 3gpp-fault-mns.

## Dashboards (screenshots from the user)
- 04 RAN Performance: newest PM period 3 min, 265 PM series, per-cell time series for the DEMO O-DU and O-CU-CP
  (granularity 300 s), latest values table (PEE.AvgPower, PEE.Energy, DRB.EstabAtt.*).
- 03 Alarm Analysis: new/cleared per hour about 30 each; "New alarms (1 h)" showed 21.4 (non-integer: increase()
  extrapolation; now rounded); reconciliation corrections 214 in 24 h (polling only before notifications were
  turned on); mean/p50/p90 time to clear "No data": only clears announced by notification carry a clear time, and
  notifications had just been turned on.
- 08 Geographic: base map tiles showed "API KEY REQUIRED" (Grafana's default CARTO basemap); now OpenStreetMap.
  0 NFs with coordinates, 4 without: MiniSMO's TMF639 resources for the Demo Network carry no place.
- 02 Fault Management (earlier, revision 5): per-severity bar gauges showed 0 (table-format query; fixed in revision 6).

## Not run in this lab
`install-lab.sh --charm-only` (only the full install was used), HA with two units.
