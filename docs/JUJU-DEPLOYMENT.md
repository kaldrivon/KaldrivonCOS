# Juju deployment

Step-by-step lab: `LAB-QUICKSTART.md`. Operator page of the charm (also its Charmhub documentation link):
`charm/README.md`. Relation data for charm authors: `CHARM-INTEGRATION.md`. This page is the reference.

## Charm

| Item | Value |
|---|---|
| Name | `smo-observability-k8s` |
| Base | ubuntu@24.04, amd64 |
| Workload container | `connector`, resource `connector-image` (OCI image from `containers/`) |
| Juju | ≥ 3.4 (Pebble log forwarding); 3.6 LTS recommended |
| Libraries (pinned commits in `charm/lib/SOURCES.txt`) | `prometheus_k8s.v0.prometheus_scrape` (LIBPATCH 67), `grafana_k8s.v0.grafana_dashboard` (54), `loki_k8s.v1.loki_push_api` (35), `tls_certificates_interface.v4.tls_certificates` (30) |

Install from Charmhub: `juju deploy smo-observability-k8s --channel=latest/stable --trust` (`latest/edge`: newest build)
(the image comes with it as the `connector-image` resource).

Build locally: `python3 charm/sync_assets.py && cd charm && charmcraft pack` (Charmcraft `uv` plugin; dependencies
locked in `charm/uv.lock`; development commands `tox -e format|lint|unit|integration`, see `charm/CONTRIBUTING.md`).

Releases: pushing a tag `vX.Y.Z` (matching `pyproject.toml` and `containers/rockcraft.yaml`) runs
`.github/workflows/release.yaml`, which packs the rock and the charm on an Ubuntu 24.04 runner, uploads both to
Charmhub and releases them to `latest/edge`. Move an existing revision to another channel (beta, candidate, stable) with the `promote` workflow
(GitHub Actions, run by hand: charm revision, resource revision, channel), or by hand with
`charmcraft release … --channel=latest/stable`.

## Relations

All endpoints are declared `optional: true`: the charm reaches `active` without any of them.

| Endpoint | Interface | Typical provider | What happens |
|---|---|---|---|
| `metrics-endpoint` (provides, optional) | `prometheus_scrape` | `prometheus` (COS) | Prometheus scrapes `*:8080/metrics` on every unit; alert rules from `charm/src/prometheus_alert_rules` are forwarded |
| `grafana-dashboard` (provides, optional) | `grafana_dashboard` | `grafana` (COS) | Dashboards 01–20 (and 21 when enabled) appear in Grafana |
| `logging` (requires, optional) | `loki_push_api` | `loki` (COS) | Pebble forwards the connector's stdout (events, logs) to Loki |
| `certificates` (requires, optional) | `tls-certificates` | `self-signed-certificates`, Vault, … | Certificate for the HTTPS callback port |
| `receive-ca-cert` (requires, optional) | `certificate_transfer` | COS's `ca` (`send-ca-cert`) | CA to trust when pushing logs to an HTTPS Loki address |
| `smo-peers` (peer) | — | — | Reserved for coordination data |

Cross-model with COS (COS in model `cos`):

```bash
juju offer cos.prometheus:metrics-endpoint prometheus-scrape
juju offer cos.grafana:grafana-dashboard grafana-dashboards
juju offer cos.loki:logging loki-logging
juju integrate smo-observability-k8s admin/cos.prometheus-scrape
juju integrate smo-observability-k8s admin/cos.grafana-dashboards
juju integrate smo-observability-k8s admin/cos.loki-logging
```

When COS serves its addresses over HTTPS with a private CA (for example Traefik related to COS's `ca`), the
connector's logs reach Loki only if the connector trusts that CA. Give it the CA through `receive-ca-cert`, before the
Loki relation if you can:

```bash
juju offer cos.ca:send-ca-cert cos-ca
juju integrate smo-observability-k8s:receive-ca-cert admin/cos.cos-ca
```

Without it, Pebble reports `Cannot flush logs to target ... x509: certificate signed by unknown authority` in the
container log and the Loki panels stay empty. If the CA arrives while log forwarding is already running, the charm
restarts the workload container once, because Pebble reads its trusted certificates only at its first connection.

## Secrets

```bash
SECRET=$(juju add-secret smo-credentials token=<TOKEN> ves-password=<OPTIONAL>)
juju grant-secret smo-credentials smo-observability-k8s
juju config smo-observability-k8s credentials-secret=$SECRET
# rotation: juju update-secret smo-credentials token=<NEW>   (charm restarts the service)
```

OAuth 2.0 instead of a static token: put the client secret under the key `client-secret` and set
`juju config smo-observability-k8s oauth2-token-url=https://<IDP>/oauth2/token oauth2-client-id=<ID> oauth2-scope="<SCOPES>"`.

The address: `juju config smo-observability-k8s smo-url=https://<HOST>:<PORT>`. The connector finds
the 3GPP and TM Forum interfaces at their standard locations and reads alarms from the 3GPP Fault MnS when the
system offers it, else from TMF642 (`fault-interface=auto`). Set `mns-root`, `tmf639-base` or `tmf642-base` only
when the system publishes an interface somewhere else, and `fault-interface` to force one alarm standard.

## Trusting the system's certificate

```bash
juju run smo-observability-k8s/leader trust-producer-certificate
# shows subject, validity and sha256-fingerprint; compare the fingerprint with the one the system shows
juju run smo-observability-k8s/leader trust-producer-certificate fingerprint=<sha256-fingerprint>
```

The first run reads only the certificate (no request, no token) and trusts nothing. The second run reads it
again and stores it only if the fingerprint matches. When the server sends its CA, the CA is stored (survives
server certificate renewal); otherwise the server certificate itself is pinned and must be confirmed again after
renewal. All connections keep full verification, including the host name. `forget-producer-certificate` removes
it. A CA from your own PKI can still be given with `trusted-ca`.

The charm writes the token to `/etc/smo-observability/secrets/token` (mode 0600, workload user) inside the
workload container; it never appears in `juju config`, the rendered configuration or logs.

## PM: files as soon as they are ready, and streams

Both need the notification setup (`tls-certificates` relation, `callback-base-url` reachable by the management
system over HTTPS, a token the system lets subscribe).

```bash
juju config smo-observability-k8s pm-subscribe=true      # notifyFileReady: fetch each file when announced
juju config smo-observability-k8s pm-streaming=true      # accept TS 28.532 performance streams
juju run smo-observability-k8s/leader show-stream-target # value for reportingCtrl.streamTarget
```

The connector never creates measurement jobs. Files and streams come from PerfMetricJobs that the operator creates on
the management system (3GPP TS 28.622), for example with MiniSMO (an OPERATE token is needed):

```bash
# files every 5 minutes
curl -X PUT -H "Authorization: Bearer <OPERATE_TOKEN>" -H "Content-Type: application/json" \
  "https://<SMO>:8770/3GPPManagement/ProvMnS/v1800/SubNetwork=DEMO/PerfMetricJob=cos-files" \
  -d '{"attributes":{"administrativeState":"UNLOCKED","jobId":"cos-files","performanceMetrics":["*"],"granularityPeriod":300,"reportingCtrl":{"fileReportingPeriod":5}}}'
# a stream to the connector
curl -X PUT -H "Authorization: Bearer <OPERATE_TOKEN>" -H "Content-Type: application/json" \
  "https://<SMO>:8770/3GPPManagement/ProvMnS/v1800/SubNetwork=DEMO/PerfMetricJob=cos-stream" \
  -d '{"attributes":{"administrativeState":"UNLOCKED","jobId":"cos-stream","performanceMetrics":["*"],"granularityPeriod":300,"reportingCtrl":{"streamTarget":"<stream-target>"}}}'
```

MiniSMO builds from 2026-12-15 already make a file job for the Demo Network, `SubNetwork=DEMO/PerfMetricJob=demo-default`;
with it, `cos-files` is not needed (it would make the same files twice). Leave `objectInstances` out of a job: in
TS 28.622 it lists the exact objects to measure, so `["SubNetwork=DEMO"]` measures nothing. To limit a job to part of the
network use `rootObjectInstances`.

The management system must trust the connector's certificate before it sends notifications or streams. Either import the
CA that issued it as a trust anchor for notification receivers, or, where the management system offers it, confirm the
connector's certificate on first use by its SHA-256 fingerprint (MiniSMO: *INTEGRATION > Northbound > API & Webhooks*,
*Receivers waiting for your confirmation*). A certificate confirmed that way must be confirmed again after it is renewed;
an imported CA keeps working.

The stream target contains a random path segment and is the only credential of the stream (TS 28.532 streaming has
none): treat it like a password. The first values of a stream appear after two periods, because the connector learns
the granularity from the distance between two period end times.

## Configuration

`juju config smo-observability-k8s` lists every option; mapping to the connector keys in `CONFIGURATION.md`.

## Actions (all read-only toward the producer)

`check-connectivity`, `discover-capabilities`, `show-enabled-interfaces`, `validate-config`,
`show-collection-statistics`, `show-subscription-status`, `reconcile-alarms`, `show-standards-coverage`,
`diagnostic-report`, `trust-producer-certificate`, `forget-producer-certificate` (these two change only the
connector's own trust store). Example: `juju run smo-observability-k8s/0 diagnostic-report`.

## Status

| Status | Meaning |
|---|---|
| blocked | configuration or secret problem (message says which) |
| waiting | container not reachable / connector not answering yet |
| maintenance | service starting |
| active "N interface(s) available" | leader, collecting |
| active "degraded: …" | some interfaces unreachable / unauthorized |
| active "certificate not trusted: …" | TLS fails and no certificate is trusted yet: run `trust-producer-certificate` |
| active "certificate changed or no longer trusted: …" | the management system now presents a different certificate than the one stored (renewed, or a new address): compare its fingerprint, then `trust-producer-certificate` with it |
| active "standby" | another unit is leader (`ha-mode=kubernetes-lease`) |

## Upgrade and rollback

#### Installations from before the rename

Until 2026-12-16 the charm was published as `kaldrivon-smo-observability-k8s`. It is the same charm under a new name
(Charmhub charm names may not contain the publisher). Move an existing application to it in place, without
redeploying or losing relations, secrets or the trusted certificate:

```bash
juju refresh kaldrivon-smo-observability-k8s --switch smo-observability-k8s --channel=latest/stable
```

The application keeps its name (`kaldrivon-smo-observability-k8s`), so use that name in `juju config`, `juju run`
and `juju integrate`. The lab installer (`install-lab.sh`) does this switch by itself when it finds the old charm.


```bash
juju refresh smo-observability-k8s --path ./smo-observability-k8s_amd64.charm --resource connector-image=<NEW_IMAGE>
juju refresh smo-observability-k8s --path ./<PREVIOUS>.charm --resource connector-image=<PREVIOUS_IMAGE>   # rollback
```

The connector keeps no state that a new version must migrate (only the optional subscription record).

## Tests

Unit tests (`ops.testing`): `cd charm && tox -e unit`. Integration tests on a real Juju model with the COS and
certificate charms, every relation, relation removal, configuration recovery and a workload restart:
`charm/tests/integration/README.md`, run in CI by `.github/workflows/integration.yaml`. Lab results with a real
management system: `TEST-REPORT.md`.
