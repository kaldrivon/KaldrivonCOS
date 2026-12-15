# Chapter 17 — Loki, events and logs

**Learning objectives.** Explain the difference between metrics, events and logs; read the connector's structured
events; query them with LogQL; and decide what belongs in Loki and what in Prometheus.

**Key terms:** log line, structured logging, JSON, event, stream, label, LogQL, line filter, parser, `unwrap`,
retention, redaction.

---

## 17.1 Metrics, events, logs

| | Prometheus metric | Event (Loki) | Log line (Loki) |
|---|---|---|---|
| Answers | how many, how fast, now and over time | what happened to *this* alarm, subscription, interface | what the program did and why it failed |
| Identity | bounded labels only | may carry alarm id, DN, notification type | free text, redacted |
| Example | `smo_alarms_active{severity="MAJOR"} 3` | `{"event":"alarm.cleared","alarmId":"73","reason":"notification"}` | `{"level":"warning","message":"retrying after ConnectError"}` |

The connector writes events and logs as one JSON object per line on standard output. Under Juju, Pebble forwards
them to Loki (chapter 13).

## 17.2 The events

Real lines from a live run (shortened):

```json
{"ts":"2026-12-15T16:30:22.594+00:00","level":"info","logger":"smo_observability.events","event":"subscription.created","source":"minismo-072","interface":"3gpp-fault-mns","subscription":"https://localhost:8770/3GPPManagement/FaultSupervisionMnS/v1800/subscriptions/..."}
{"ts":"2026-12-15T16:50:59.091+00:00","level":"info","logger":"smo_observability.events","event":"alarm.new","reason":"notification","source":"minismo-072","alarmId":"73","objectInstance":"SubNetwork=Lab,ManagedElement=LAB-DU-1","nf":"SubNetwork=Lab,ManagedElement=LAB-DU-1","perceivedSeverity":"MINOR"}
{"ts":"2026-12-15T16:50:59.114+00:00","level":"info","logger":"smo_observability.events","event":"alarm.cleared","reason":"notification","source":"minismo-072","alarmId":"73","perceivedSeverity":"CLEARED"}
```

| Event | When |
|---|---|
| `connector.starting`, `source.resolved` | start-up; which interfaces were found, which alarm standard was chosen |
| `capability.discovered` | an interface's status changed |
| `subscription.created`, `subscription.deleted` | own subscription lifecycle |
| `alarm.new`, `alarm.changed`, `alarm.acknowledged`, `alarm.cleared`, `alarm.commented`, `alarm.list_rebuilt` | alarm lifecycle; `reason` is `initial_sync`, `notification` or `reconciled` |
| `server.no_tls` | callbacks served without TLS (warning) |

`reason` is what makes the events useful for quality analysis: an `alarm.cleared` with `reason="reconciled"` means
the SMO never told us; the list read found it. That is how GAP-15, GAP-16 and GAP-17 were found.

## 17.3 LogQL

```logql
# all events from the connector in the smo model
{juju_model="smo", juju_application="kaldrivon-smo-observability-k8s"} | json | event=~"alarm\\..*"

# the life of one alarm
{juju_application="kaldrivon-smo-observability-k8s"} | json | alarmId="73"

# clears the SMO did not notify (found by the list read)
{juju_application="kaldrivon-smo-observability-k8s"} | json | event="alarm.cleared" | reason="reconciled"

# count of such corrections per hour
sum by (source) (count_over_time({juju_application="kaldrivon-smo-observability-k8s"} | json | reason="reconciled" [1h]))

# warnings and errors only
{juju_application="kaldrivon-smo-observability-k8s"} | json | level=~"warning|error"
```

`{...}` selects **streams** by Loki labels (here the Juju topology COS adds). `| json` parses the line so its fields
can be filtered. Keep stream labels few (topology only); filter on parsed fields.

**(verify)** the exact stream labels in your COS version with Grafana > Explore > Loki > label browser; the queries
were written from the COS documentation and not yet run against a deployed Loki.

## 17.4 What never goes into a log line

Tokens, passwords, client secrets, private keys, `Authorization` headers. Every line passes `security/redact.py`
(chapter 21). Alarm `additionalText` is passed through as the SMO sent it; if a producer puts secrets there, that is
the producer's bug, and redaction of known patterns still applies.

## 17.5 Retention and volume

Each alarm produces two to four events over its life; a network with 1000 alarm changes an hour writes a few
thousand lines an hour, well within a COS Lite Loki. Set retention in COS to cover your trend window (for example 30
days) and keep long-term counts in Prometheus.

## 17.6 Exercises

1. Write a LogQL query that lists alarms raised and cleared within 60 seconds.
2. Which event tells you which alarm interface `auto` chose at start-up? Write the query.
3. Build a Grafana table panel from the "clears the SMO did not notify" query, with columns time, alarmId, nf.

## 17.7 Summary

Prometheus counts, Loki remembers. The connector writes structured, redacted JSON events with a `reason` that
separates what the SMO told us from what we had to find out ourselves.
