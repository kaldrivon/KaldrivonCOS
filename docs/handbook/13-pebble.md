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

```bash
kubectl -n smo exec -it kaldrivon-smo-observability-k8s-0 -c connector -- /charm/bin/pebble plan
kubectl -n smo exec -it kaldrivon-smo-observability-k8s-0 -c connector -- /charm/bin/pebble services
kubectl -n smo exec -it kaldrivon-smo-observability-k8s-0 -c connector -- /charm/bin/pebble checks
kubectl -n smo exec -it kaldrivon-smo-observability-k8s-0 -c connector -- /charm/bin/pebble logs -n 50
```

**(verify)** the path of the `pebble` binary inside the workload container on your Juju version; `/charm/bin/pebble`
is where Juju mounts it. Output of these commands was not captured yet (no cluster in the development environment);
the lab run will add it here.

## 13.6 Exercises

1. Make `/healthz` fail on purpose (stop the HTTP server in a test build) and predict after how many seconds Pebble
   restarts the service.
2. Why does the charm not use `kill-delay: 0`? What would be left behind on the SMO?
3. Find where the connector sets `/readyz` to ready.

## 13.7 Summary

Pebble turns a plain process into a managed service: declared in a layer, started as a non-root user, restarted
when its health check fails, stopped gracefully, with its output forwarded to Loki. The charm drives all of it
through a handful of API calls.
