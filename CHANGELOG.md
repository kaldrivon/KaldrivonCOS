# Changelog

## 0.1.0 — 2026-12-16

Charmhub `smo-observability-k8s` revision 3 (image resource r1) on `latest/stable`.


First version.
- The charm is renamed `smo-observability-k8s` (was `kaldrivon-smo-observability-k8s`, revisions up to 20): Charmhub
  charm names may not contain the publisher. Existing applications switch in place with
  `juju refresh <app> --switch smo-observability-k8s`; `install-lab.sh` does it by itself. Dashboard 19 matches both names.
- Certificate trust on Python 3.10-3.12 (the image runs 3.12): `trust-producer-certificate` now offers the CA the
  management system sends, as documented, instead of pinning the server certificate.
- Security: starlette 1.10.0 (was 0.52.1), fixing published advisories PYSEC-2026-161, -248, -249, -2280, -2281.
- New charm option `use-juju-proxy` (default off): the connector uses the model's `juju-https-proxy` and
  `juju-no-proxy`; cluster addresses never go through the proxy.
- Charm prepared for Charmhub public listing: documentation, issues, source, website and contact links; icon;
  `optional` on every endpoint and `additionalProperties` on every action; Charmcraft `uv` plugin with
  `charm/pyproject.toml` and `charm/uv.lock` (compiled packages as wheels only); `tox -e format|lint|unit|integration`;
  integration tests on a real Juju model with the COS charms in CI; Dependabot (monthly);
  pip-audit of both lock files in CI and weekly; optional automatic `latest/edge` release after integration tests pass on `main`; security policy with
  private reporting. Readiness: `docs/charmhub-listing-readiness.md`.
- VES measurement values use the same `nf` as file and stream values (the inventory DN for the NF name), so one NF no
  longer appears twice in the PM dashboards.
- Adapters: 3GPP TS 28.532 Fault Supervision MnS (list, counts, own subscription), Provisioning MnS reads
  (allowlisted attributes, TS 28.312 IntentReports), file data reporting MnS with TS 32.435 parsing, TM Forum
  TMF639 inventory, ONAP VES 7.x receiver.
- Capability discovery, alarm reconciliation with idempotent notification handling, crash-safe subscription
  cleanup, Kubernetes Lease active-standby.
- Prometheus metrics with cardinality limits, structured JSON events for Loki.
- Grafana dashboards 01, 02, 03, 04, 06, 15, 19, 20 (+21 optional); Prometheus alert rules.
- Juju charm `kaldrivon-smo-observability-k8s`, published on Charmhub by the release workflow (prometheus_scrape, grafana_dashboard, loki_push_api, tls-certificates).
- Ubuntu rock and Dockerfile; plain Kubernetes manifests.
- TM Forum TMF642 as an alternative alarm source (list + own hub subscription), live-tested.
- A raise or change notification that already reports CLEARED is applied as the clear, never shown as an active alarm.
- One address is enough: `source.url` / charm option `smo-url` finds the standard interface locations and drops the
  ones the system does not offer; `fault.interface: auto` (now the default) picks the 3GPP Fault MnS, else TMF642.
- Charm actions `trust-producer-certificate` (show, then confirm by fingerprint) and `forget-producer-certificate`;
  CLI `smo-observability fetch-certificate`.
- Handbook draft 1: 26 chapters, walkthroughs, quick reference, glossary; single-file HTML and PDF editions
  (`tools/build_handbook.py`). Windows laptop lab guide.
- The notification server's certificate also names the host of `callback-base-url`, so the management system can
  verify it at that address.
- `install-lab.sh --charm-only`: only the connector on an existing Juju controller, connected to the COS offers it
  finds; without the flag the script offers to reuse an existing controller and installs only what is missing. Tested in
  the lab on an existing controller with a second connector.
- `install-lab.sh` optional last step (or `--notifications`): lab CA, NodePort 30443, subscriptions and PM
  streaming on, optional PM jobs with an OPERATE token. It creates only the stream job when the management system
  already has its Demo Network file job (`demo-default`), and shows the connector certificate's fingerprint for
  management systems that let you confirm a receiver on first use, as an alternative to importing the lab CA.
- `deployment/lab/install-lab.sh`: single-VM lab install (Canonical Kubernetes, Juju, COS Lite, connector).
- PM files fetched as soon as they are announced: optional own notifyFileReady subscription (`pm_files.subscribe`,
  charm `pm-subscribe`).
- PM streaming (TS 28.532 streaming data reporting, consumer side): GPB performance data units over a WebSocket,
  for a PerfMetricJob whose `streamTarget` the operator points at the connector (`streaming.enabled`, charm
  `pm-streaming`, action `show-stream-target`, CLI `stream-target`). `show-collection-statistics` also shows the stream
  counters, as 0 until the first stream arrives; `stream-target` reports a missing stream secret file as an error message.
- Geographic dashboard: NF coordinates are also read when the inventory gives them inside the NF's site
  (TMF639 place as a GeographicSite with a GeographicLocation point), which is how MiniSMO reports NFs that have
  both a site and a location.
- Geographic dashboard: every NF with coordinates gets a dot (NFs without critical or major alarms showed only
  their name), larger markers, and no blurry zoom when all NFs are at one site.
- Logs reach Loki when COS serves HTTPS with a private CA: new optional relation `receive-ca-cert`
  (certificate_transfer) gives the connector the CA; `install-lab.sh` offers COS's CA and relates it. Before, the
  lab's HTTPS step for Grafana left the alarm log and other Loki panels empty.
- A subscription the management system refuses (for example a token without subscription rights) no longer marks
  the interface as down or counts as an authentication failure; polling continues, `smo_subscription_active` is 0, a
  `subscription.refused` event says why, and it is tried again after 15 minutes.
- Discovery treats HTTP 429 (rate limited) and 502/503/504 as temporary: a short Retry-After is waited out once, and
  discovery runs again every minute until such an interface answers (before: only after an hour).
- Dashboards: a connector appears in the Source selector as soon as it has checked its management system, also when
  every interface fails (before: only after its first successful or failed collection).
- `install-lab.sh` says when the token is already stored and is not asked again.
- `install-lab.sh` checks the management system's address (name resolves, port answers) before deploying anything.
- Active-standby: every replica labels its pod `leader` or `standby` from the start (a standby that never changed
  role was left unlabelled); the lab installer points the notification Service at the leader when HA is on.
- Dashboards, alert rules and actions no longer point to project-internal documents: alerts carry their hint in the
  description (no repository links), the standards dashboard and `show-standards-coverage` explain "not offered" in
  plain words.
- When the management system's certificate changes, the status says so at once ("certificate changed or no longer
  trusted"); the connector reports an interface as failing from its latest collection, not only from the last
  discovery.
- Charm status for an empty token now says so ("no `token` value (missing or empty)").
- The `nf` label uses the MeContext DN when an object has no ManagedElement in its DN.
- Dashboards: geographic map on OpenStreetMap tiles (the default base map needs an API key); hourly and daily
  counts rounded; PM series count no longer coloured as an error; inventory table without Juju topology columns.
- A change notification that a list read already applied counts as `late` instead of a second change event.
- OAuth 2.0 client credentials grant (RFC 6749 4.4) with token caching and refresh.
- Hashes in `requirements.lock`, CycloneDX SBOM, both checked in CI.
- Inventory from one scoped ProvMnS read of SubNetwork / MeContext DNs; coordinates from TMF639 `place`;
  dashboard 08 Geographic Network Overview.
- `late` notification result; notifyAlarmListRebuilt handling with fallback when a producer refuses it; TLS
  failures reported as `tls_error`.
- Gap analysis and MiniSMO enhancement proposals; test report with live MiniSMO 0.7.1 and 0.7.2 evidence.
