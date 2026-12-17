# Roadmap

## 0.1.0 (done 2026-12-16)

- First real Juju / COS deployment (Windows lab), outputs in TEST-REPORT; `promtool` rule checks and rule tests in CI;
  dashboards rendered in COS Grafana; Loki labels checked in Explore.
- In the lab: token and certificate rotation, two-unit active-standby failover (one machine), `--charm-only` on an
  existing controller.
- Live against MiniSMO 0.7.2: Demo Network NFs (files, streams, map), VES re-emit, intent reports, refused
  subscriptions.
- Image build in CI (rock in the release workflow, Dockerfile in CI); hashes in `requirements.lock`, CycloneDX SBOM
  checked in CI.

## 0.1.x

- Image signing (cosign or Charmhub-side), once a key-management decision is made.
- HA failover with a real node failure (needs a second machine).
- Charmhub public listing review: repository work done (`docs/charmhub-listing-readiness.md`); needs a public
  repository, a decision on the charm name and a stable release.
- Handbook: expand chapters 2, 6, 18-20, 22, 25, 26.

## Next (from MiniSMO 0.7.2 testing)

- Heartbeat supervision (TS 28.622 HeartbeatControl) for SUBSCRIBE-scope consumers: needs an own-object PUT path in
  the write guard.
- All MiniSMO proposals P1–P14 that were implemented are verified live; re-test on the 0.7.2 release build.

## 0.2

- OAuth 2.0 against real identity providers (implemented and mock-tested in 0.1.0); private_key_jwt client auth (RFC 7523).
- PM history: Prometheus remote write with the original period timestamps, so earlier periods in a file are kept.
- CM change notifications (NtfSubscriptionControl) as Loki events, opt-in.
- OTLP export of events (OpenTelemetry Collector) alongside Pebble log forwarding.

## 0.3

- Direct O2ims consumer adapter toward an authorized O-Cloud (external data source, GAP-04).
- MDA reports (TS 28.104).
- Topology from standardized containment for a node-graph dashboard.
- R1 data consumer (CAPIF onboarding as an rApp-like consumer), when the operator authorizes it.

Depends on MiniSMO (proposals P1–P10): standard measurement names, objectInstance in notifications, subscribe
scope for read-only tokens, periodic file reporting, coordinates in TMF639.
