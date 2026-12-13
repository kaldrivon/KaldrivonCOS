# Roadmap

## 0.1.x (hardening)

- First real Juju / COS deployment from LAB-QUICKSTART; fix what differs; record outputs in TEST-REPORT.
- Run `promtool check rules` and render every dashboard in Grafana; Loki queries against real Pebble labels.
- Hashes in `requirements.lock`; SBOM (CycloneDX) and image build in CI; image signing.
- Live tests with the MiniSMO Demo Network (DEMO-O-CU-CP / -O-CU-UP / -O-DU / -O-RU / DEMO-OCLOUD), VES re-emit
  and intents.

## 0.2

- OAuth 2.0 client-credentials token fetching and refresh (RFC 6749 §4.4) for producers that require it.
- notifyFileReady subscription (TS 28.532) instead of listing only.
- PM history: Prometheus remote write with the original period timestamps, so earlier periods in a file are kept.
- CM change notifications (NtfSubscriptionControl) as Loki events, opt-in.
- TMF642 alarm adapter as an alternative FM source.
- OTLP export of events (OpenTelemetry Collector) alongside Pebble log forwarding.

## 0.3

- Direct O2ims consumer adapter toward an authorized O-Cloud (external data source, GAP-04).
- MDA reports (TS 28.104).
- Topology from standardized containment for a node-graph dashboard.
- R1 data consumer (CAPIF onboarding as an rApp-like consumer), when the operator authorizes it.

Depends on MiniSMO (proposals P1–P10): standard measurement names, objectInstance in notifications, subscribe
scope for read-only tokens, periodic file reporting, coordinates in TMF639.
