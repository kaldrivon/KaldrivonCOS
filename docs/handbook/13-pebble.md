# Chapter 13 — Understanding Pebble

**Learning objectives.** Explain what Pebble does in a charmed workload container; read a Pebble layer; use health
checks to restart a stuck service; follow how logs reach Loki; and inspect a running workload with the `pebble`
command.

**Key terms:** service manager, layer, plan, service, startup, override, check (alive, ready), threshold,
on-check-failure, kill delay, exec, push, pull, log forwarding.

---

## 13.1 Why a service manager inside the container

A container normally runs one process chosen by its image. Under Juju, the charm needs to start, stop, restart and
reconfigure that process from the outside, push files into the container and run commands there. **Pebble** is the
small service manager Juju injects as the entry point of every workload container. The charm talks to it over a Unix
socket that both containers share; operators can talk to it with `kubectl exec` and the `pebble` command.

## 13.2 Layers and the plan

A **layer** is a YAML document that declares services and checks. Layers are stacked; the result is the **plan**.
The charm's layer (`_layer()` in `charm/src/charm.py`):

```yaml
summary: Kaldrivon SMO Observability Connector
services:
  smo-observability:
    override: replace
    summary: connector
    startup: enabled
    command: smo-observability run --config /etc/smo-observability/config.yaml
    user-id: 584792              # the rock's non-root _daemon_ user
    group-id: 584792
    environment: {POD_NAME: <unit>, PYTHONUNBUFFERED: "1"}
    kill-delay: 20s
    on-check-failure: {alive: restart}
checks:
  alive: {override: replace, level: alive, period: 10s, threshold: 3,
          http: {url: "http://localhost:8080/healthz"}}
  ready: {override: replace, level: ready, period: 15s, threshold: 4,
          http: {url: "http://localhost:8080/readyz"}}
```

What each choice is for:

| Setting | Why |
|---|---|
| `override: replace` | the charm's layer fully defines the service; re-adding it is idempotent |
| `startup: enabled` | Pebble starts it on `replan` and after a container restart |
| `user-id` | never run the connector as root |
| `PYTHONUNBUFFERED` | log lines leave immediately, not in 4 kB blocks |
| `kill-delay: 20s` | on stop, SIGTERM first; the connector deletes its own subscription and gives up the lease before SIGKILL |
| `alive` check + `on-check-failure: restart` | if `/healthz` fails 3 times in a row (30 s), Pebble restarts the process |
| `ready` check | `/readyz` reflects whether the connector has done its first sync; Juju and dashboards can see it |

## 13.3 What the charm does with Pebble

```python
self.container.push(path, content, make_dirs=True, permissions=0o600, user_id=WORKLOAD_UID, group_id=WORKLOAD_UID)
self.container.add_layer(SERVICE, self._layer(), combine=True)
self.container.restart(SERVICE)      # when config, token or certificate files changed
self.container.replan()              # otherwise: make the plan current without a needless restart
self.container.exec(["smo-observability", "check", "--config", CONF], timeout=60)   # actions
```

The connector reads its configuration, token and certificates at start, so a changed file means a restart. The
charm compares file contents before pushing (`_push` returns whether anything changed), so an `update-status`
every five minutes never restarts the service.

## 13.4 Logs to Loki

The connector writes one JSON object per line to standard output: logs and lifecycle events
(`alarm.new`, `subscription.created`, `source.resolved`, ...). Pebble captures service output; with the Loki
relation, the `LogForwarder` library configures Pebble's log forwarding to push those lines to Loki, labelled with
the Juju topology. Chapter 17 shows how to query them.

## 13.5 Inspecting a running workload

Juju lets you run a command in the workload container without kubectl. The `pebble` binary is mounted there at
`/charm/bin/pebble`; this was confirmed in the lab:

```bash
juju ssh --container connector kaldrivon-smo-observability-k8s/0 /charm/bin/pebble plan       # the merged layers
juju ssh --container connector kaldrivon-smo-observability-k8s/0 /charm/bin/pebble services   # running or not, since when
juju ssh --container connector kaldrivon-smo-observability-k8s/0 /charm/bin/pebble checks     # alive/ready, failures
juju ssh --container connector kaldrivon-smo-observability-k8s/0 /charm/bin/pebble logs -n 50
```

The same works with `sudo k8s kubectl -n smo exec kaldrivon-smo-observability-k8s-0 -c connector -- /charm/bin/pebble ...`.

`pebble logs` shows what the service wrote, each line prefixed by Pebble's own timestamp and the service name. A real
line from the lab (2026-12-15):

```text
2026-12-15T22:19:31.479Z [smo-observability] {"ts":"2026-12-15T22:19:31.479+00:00","level":"info","logger":"smo_observability.events","event":"streaming.ready","source":"smo","stream_target_path":"/streaming/<secret>/StreamingDataReportingMnS/v1800"}
```

Read it as: Pebble received this line at 22:19:31 UTC from service `smo-observability`; the connector's JSON says
the stream endpoint is ready for source `smo`. The timestamp also told us something useful that evening: the service
had restarted two minutes earlier (a refresh), so the management system had not had time to reconnect its stream.

## 13.6 Searching the logs from the command line

Pebble keeps a limited buffer in memory, and `-n` limits how much of it you get. In the lab,
`pebble logs -n 500 | grep 'stream\.'` returned nothing although stream events existed: with alarm and PM events
arriving all the time, 500 lines covered only a few minutes. Ask for more and filter for the event names:

```bash
juju ssh --container connector kaldrivon-smo-observability-k8s/0 /charm/bin/pebble logs -n 20000 \
  | grep -E '"stream\.|streaming.ready' | tail -5
```

For anything older than the buffer, or for searching across restarts, use Loki (chapter 17): Pebble forwards the
same lines there, and Loki keeps them for its retention period.

Useful event names to search for: `connector.starting` / `connector.stopping`, `source.resolved` (discovery
finished), `subscription.created` / `subscription.deleted`, `alarm.<kind>` (for example `alarm.new`,
`alarm.cleared`), `pm.file_processed` / `pm.file_invalid`, `streaming.ready`, `stream.connected` /
`stream.disconnected`, `collection.failed`, `leadership.changed`. Chapter 17 lists them all.

## 13.7 What happens on a restart

When the charm calls `restart`, Pebble sends SIGTERM and waits up to the kill delay (20 s) before SIGKILL. In those
seconds the connector deletes its own subscriptions on the management system and releases the HA lease, and its web
server closes open stream connections with WebSocket close code 1012 ("service restart"; MiniSMO's log showed exactly
that code in the 5dfe896 test). The management system sees the close and,
from MiniSMO 5dfe896 on, opens a new stream connection for the next period. A container restart by Kubernetes (for
example after an out-of-memory kill) has no grace period, so the subscriptions are left behind; the connector cleans
up its own orphans on the next start, using the subscription IDs it saved in its state directory.

## 13.8 Exercises

1. Make `/healthz` fail on purpose (stop the HTTP server in a test build) and predict after how many seconds Pebble
   restarts the service.
2. Why does the charm not use `kill-delay: 0`? What would be left behind on the SMO?
3. Find where the connector sets `/readyz` to ready.

## 13.9 Summary

Pebble turns a plain process into a managed service: declared in a layer, started as a non-root user, restarted
when its health check fails, stopped gracefully, with its output forwarded to Loki. The charm drives all of it
through a handful of API calls.
