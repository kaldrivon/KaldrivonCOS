# Roadmap

## 0.1.x (hardening)

- First real Juju / COS deployment from LAB-QUICKSTART; fix what differs; record outputs in TEST-REPORT.
- Run `promtool check rules` and render every dashboard in Grafana; Loki queries against real Pebble labels.
- Image build in CI; image signing. (Done: hashes in `requirements.lock`, CycloneDX SBOM checked in CI.)
- Live tests with the MiniSMO Demo Network (DEMO-O-CU-CP / -O-CU-UP / -O-DU / -O-RU / DEMO-OCLOUD), VES re-emit
  and intents.

## Next (from MiniSMO 0.7.2 testing)

- Heartbeat supervision (TS 28.622 HeartbeatControl) for SUBSCRIBE-scope consumers: needs an own-object PUT path in
  the write guard.
- All MiniSMO proposals P1–P14 that were implemented are verified live; re-test on the 0.7.2 release build.

## 0.2

- OAuth 2.0 against real identity providers (implemented and mock-tested in 0.1.0); private_key_jwt client auth (RFC 7523).
- notifyFileReady subscription (TS 28.532) instead of listing only.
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
