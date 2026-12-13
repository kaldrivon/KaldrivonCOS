# Chapter 7 — The connector's internal software architecture

**Learning objectives.** Navigate the source tree; follow execution from the command line to a metric; explain how
configuration is loaded, how capabilities are discovered, how alarms and PM files are processed, how notifications
are handled and how the program shuts down. Every file named here exists in the repository; the code excerpts are
copied from it.

Prerequisites: Chapter 4 (Python basics) and Chapter 5 (asyncio) help, but each concept is explained where it
appears.

---

## 7.1 Source navigation guide

```
src/smo_observability/
  main.py                      command line; starts everything; stops everything
  runtime.py                   the running connector: adapters + stores + loops
  configuration/settings.py    the YAML schema (pydantic models) and loader
  security/http.py             HTTP client toward the SMO: TLS, token, read-only guard
  security/redact.py           removes secrets from anything logged
  security/certs.py            certificate expiry for metrics
  discovery/capabilities.py    which standard interfaces the SMO offers
  adapters/threegpp/fault.py         TS 28.532 Fault Supervision MnS client
  adapters/threegpp/provisioning.py  TS 28.532 Provisioning MnS reads
  adapters/threegpp/filedata.py      TS 28.532 file data reporting MnS (PM files)
  adapters/threegpp/intent.py        TS 28.312 IntentReport parsing
  adapters/tmforum/tmf639.py         TMF639 inventory client
  adapters/ves/receiver.py           VES event parsing (receiver side)
  collection/pm_xml.py         TS 32.435 XML parser
  collection/backoff.py        exponential backoff with jitter
  reconciliation/alarm_store.py  the active-alarm state machine
  models/alarm.py              normalized Alarm
  models/state.py              PM store, inventory store
  metrics/exporter.py          Prometheus instruments and state collector
  events/sink.py               JSON events on stdout
  coordination/lease.py        Kubernetes Lease leader election
  server/app.py                HTTP endpoints (metrics, health, callbacks)
```

A useful way to read it: **adapters** know a standard; **stores** know state; **runtime** knows time (when to do
what); **exporter** and **sink** know the outside observability world. Nothing in the stores or exporter knows which
standard the data came from, and nothing in the adapters knows about Prometheus. That separation is what lets
another SMO or another monitoring backend fit without rewriting the middle.

## 7.2 Where execution starts

`pyproject.toml` declares the command:

```toml
[project.scripts]
smo-observability = "smo_observability.main:cli"
```

When you type `smo-observability run --config config.yaml`, Python calls `cli()` in `main.py`. `cli()` parses the
arguments with `argparse` and, for `run`, calls `asyncio.run(_run(path))`. `asyncio.run` creates the **event loop**
(the scheduler that runs all asynchronous tasks in one thread) and runs `_run` until it returns.

`_run` does, in order:

1. `s = load(path)`: read and validate the YAML (7.3).
2. `rt = Runtime(s)`: build the HTTP client, adapters, stores, metrics (7.4).
3. If `coordination.mode` is `kubernetes-lease`, create a `LeaseElector` whose `on_change` callback is
   `rt.set_leader`.
4. Build one or two `uvicorn` web servers from `server/app.py`: HTTP on `server.port` always; HTTPS on
   `server.tls_port` when a certificate is configured.
5. Install handlers for SIGTERM and SIGINT that set an `asyncio.Event` called `stop`.
6. `await rt.start()`: start the collection loops as tasks.
7. Start the servers (and the elector) as tasks, then `await stop.wait()`: the program now just runs.
8. On SIGTERM: release the Lease, `await rt.stop()` (deletes the connector's own subscription), tell the servers
   to exit.

Step 8 is why Pebble's `kill-delay` is 20 seconds in the charm (`charm/src/charm.py`, `_layer`): Pebble sends
SIGTERM and waits that long before SIGKILL, giving the connector time to clean up at the SMO.

## 7.3 How configuration is loaded

`configuration/settings.py` defines the schema as **pydantic** models: Python classes whose attributes have types
and constraints. Loading is two lines:

```python
def load(path: str | Path) -> Settings:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    return Settings.model_validate(data)
```

`yaml.safe_load` turns the file into dictionaries; `model_validate` checks every field. Three examples of rules
that matter operationally:

```python
class Strict(BaseModel):
    model_config = {"extra": "forbid"}
```

Every section inherits `Strict`, so a misspelled key (`pol_interval_s`) is an error, not silently ignored.

```python
    @field_validator("mns_root", "tmf639_base")
    @classmethod
    def _https(cls, v):
        if v is not None and v.scheme != "https":
            raise ValueError("management interfaces must use https")
        return v
```

Plain HTTP toward the SMO is refused at load time.

```python
    def token(self) -> Optional[str]:
        if self.token_file:
            return self.token_file.read_text(encoding="utf-8").strip() or None
```

The token is read from a file *each time it is needed*, so rotating the secret file is picked up without a restart.
(The charm restarts the service anyway when the secret changes, to keep behaviour simple to reason about.)

`SourceConfig.mns_base(kind)` builds `{MnSRoot}/{MnS name}/{version}` from configuration. This is the hook that
lets a producer with different names or versions work without code: tests prove it with
`test_other_vendor_paths`.

## 7.4 The Runtime object

`Runtime.__init__` in `runtime.py` creates everything once:

```python
        self.client = GuardedClient(s.source, FaultMnS.write_patterns(s), transport=transport)
        self.sem = asyncio.Semaphore(s.source.max_concurrency)
        self.fault = FaultMnS(s, self.client) if s.source.mns_root else None
        ...
        self.alarms = AlarmStore(s.source.id, self._on_alarm)
        self.pm = PmStore(s.cardinality, s.stale_after_s)
        self.inventory = InventoryStore()
```

- One HTTP client is shared by all adapters (one connection pool, one TLS configuration).
- `FaultMnS.write_patterns(s)` returns the only non-GET requests allowed: `POST …/subscriptions` and
  `DELETE …/subscriptions/<id>`, and only when `fault.subscribe` is true. Everything else non-GET raises
  `WriteRefused` (7.5).
- The semaphore limits how many requests run toward the SMO at once.
- `AlarmStore` gets `self._on_alarm` as its listener: whenever an alarm changes, the store calls it, and
  `_on_alarm` updates counters and writes an event. This is **dependency injection** in its simplest form: the
  store does not know about metrics or events; it is handed a function to call.
- The `transport` parameter exists for tests: they pass an in-memory transport to the mock producer, so the same
  code runs without a network.

## 7.5 Talking to the SMO safely: `security/http.py`

```python
    def _check(self, method: str, url: str) -> None:
        if method == "GET":
            return
        path = httpx.URL(url).path
        if method in ("PATCH", "PUT"):
            raise WriteRefused(f"{method} is never sent by this connector")
        if not any(m == method and rx.fullmatch(path) for m, rx in self._allow):
            raise WriteRefused(f"{method} {path} is not one of the connector's own subscription operations")
```

Every request passes through `_check` before it leaves. Acknowledging an alarm in TS 28.532 is a `PATCH` on
`/alarms/{id}`: that is impossible here regardless of what any other code does. The TLS context is created with
`check_hostname = True` and `CERT_REQUIRED`, and there is no configuration option to turn them off.

## 7.6 Discovering capabilities

`discovery/capabilities.py` sends one GET per configured interface and classifies the answer:

| Answer | Status |
|---|---|
| 200 with the standard's shape (e.g. `alarmCount` has `…Count` members) | `supported` |
| 404, 405, 501 | `not_offered` |
| 401, 403 | `unauthorized` |
| connection / timeout | `unreachable` |
| 200 but wrong shape | `invalid` |

`Runtime.rediscover()` stores the result, sets `smo_interface_supported`, and writes a `capability.discovered`
event when a status changes. The collection loops consult `self.supported(iface)` and skip interfaces that are not
offered. Discovery runs at start and every hour (`_housekeeping`). ProvMnS cannot be probed without a DN, so it
starts as `pending` and is decided by the first real read.

## 7.7 Collecting alarms

### The loop

```python
    async def _loop(self, name, iface, interval_s, fn, wake=None):
        bo = Backoff()
        while not self._stop.is_set():
            delay = interval_s
            if self.leader and (iface not in self.capabilities or self.supported(iface)):
                try:
                    await fn()
                    bo.reset()
                    self.ready = True
                except asyncio.CancelledError:
                    raise
                except Exception as e:
                    self._fail(iface, e)
                    self.m.retries.labels(self.settings.source.id, iface).inc()
                    delay = min(interval_s, bo.next_delay())
            ... wait for `delay`, or for stop, or for `wake` ...
```

One generic loop serves every domain. If the work fails, the next attempt comes sooner than the normal interval
but with growing, randomized delay (`collection/backoff.py`: "full jitter", a random value between 0 and
`base × 2^failures`, capped at 300 s). Randomness stops many connectors from retrying in lockstep after a shared
outage. The `wake` event lets something else ask for an immediate run: the fault loop uses it when a notification
arrives without an `objectInstance`, or when leadership is gained.

### One pass: `sync_alarms`

```python
    async def sync_alarms(self) -> dict:
        alarms = await self._timed(FAULT_IF, self.fault.alarms)
        res = self.alarms.reconcile(alarms)
        ...
```

`FaultMnS.alarms()` sends `GET {MnSRoot}/FaultSupervisionMnS/{version}/alarms`. TS 28.532 returns a JSON object
whose keys are alarm IDs and whose values are AlarmRecords. `from_alarm_record` in `models/alarm.py` maps each
record to the normalized `Alarm` dataclass. Field names are kept close to 3GPP's (`perceivedSeverity`,
`probableCause`, `specificProblem`, …), so the mapping is easy to check against the specification.

### The state machine: `reconciliation/alarm_store.py`

`reconcile()` compares the list with what the store holds:

- in the store, not in the list → **cleared** (reason `reconciled`, because we were not told);
- in the list, not in the store → **new** (reason `initial_sync` on the very first pass, otherwise `reconciled`);
- in both with a different severity, acknowledgement or problem → **changed** or **acknowledged**.

Why `initial_sync` matters: after a restart, every active alarm is "new" to the connector but not new in the
network. Counting them as new would make the storm indicator fire after every restart. The runtime's
`_on_alarm` skips statistics for `initial_sync`.

`notify()` applies one TS 28.532 notification and returns `accepted`, `duplicate`, `out_of_order` or `invalid`.
The rules, in the order the code applies them:

1. Unknown type or no `alarmId` → `invalid`.
2. Seen this exact (alarmId, type, eventTime, notificationId) before → `duplicate`. The producer retries on
   failure, so duplicates are normal (one appeared in the live MiniSMO test).
3. A clear is applied whenever it is not a repeat; it removes the alarm and leaves a **tombstone** (alarm ID →
   clear time).
4. A raise or change older than a tombstone, or older than what we hold, → `out_of_order`, ignored.

Both dedup memory and tombstones are bounded (`OrderedDict` trimmed to 20 000 entries), so memory cannot grow
without limit.

## 7.8 Receiving notifications: `server/app.py`

```python
    async def fault_notification(req: Request):
        if not hmac.compare_digest(req.path_params["secret"], rt.callback_secret):
            rt.m.notifications.labels(src, FAULT_IF, "rejected").inc()
            return PlainTextResponse("not found", 404)
        if not rt.leader:
            return PlainTextResponse("standby", 503)
        body, err = await body_json(req)
        ...
            res = rt.alarms.notify(nt, b)
```

TS 28.532's subscription has a `consumerReference` (where to send) but no field for credentials. The connector
therefore puts a 256-bit random secret in the callback path when it subscribes; a request without it is answered
404 and counted as `rejected`. `hmac.compare_digest` compares in constant time so the secret cannot be guessed byte
by byte from response times. A standby answers 503 so the SMO retries later (by then, hopefully against the leader).
`body_json` reads the body in chunks and stops at `server.max_body_bytes`.

## 7.9 Processing PM files

`sync_pm_files` (in `runtime.py`):

1. `FileDataReporting.list_files()` → `GET …/fileDataReportingMnS/{version}/files?fileDataType=Performance&beginTime=…&endTime=…`.
2. For each new `fileLocation`: `fetch()` checks the host (only the MnSRoot host, unless the operator allows
   others or rewrites them), the size limit, decompresses with a bounded read, and downloads.
3. `pm_xml.parse()` turns the TS 32.435 XML into `PmSample`s.
4. `PmStore.add()` keeps the newest value per (NF, measurement, object, granularity), enforcing the allowlist and the
   series cap.
5. The file is remembered in `processed_files` so it is not fetched again.

The parser in `collection/pm_xml.py` is worth reading slowly, because it encodes three decisions:

```python
def _num(text: Optional[str]) -> Optional[float]:
    t = (text or "").strip()
    if not t:
        return None
    try:
        v = float(t)
    except ValueError:
        return None
```

An empty result or `NIL` becomes `None`, and `PmStore.add` counts it as unavailable and creates **no series**. A
dashboard therefore shows a gap, never a misleading zero.

```python
    root = ET.fromstring(data, forbid_dtd=True)
```

`ET` here is `defusedxml.ElementTree`. Forbidding DTDs blocks XML external entity attacks: a malicious file cannot
make the connector read `/etc/passwd` (test `test_external_entities_refused`).

```python
                if prefix and obj and not obj.startswith(prefix):
                    obj = f"{prefix},{obj}"           # measObjLdn is a local DN below dnPrefix
```

TS 32.435 local DNs are relative to `dnPrefix`. This line was added after a test failed: without it, a cell's DN and
its managed element's DN did not line up, and the `object` label was wrong.

## 7.10 From state to metrics: `metrics/exporter.py`

There are two kinds of metrics:

- **Instruments** (class `Instruments`): counters, gauges and histograms updated as things happen, e.g.
  `smo_collection_failures_total`, `smo_alarm_time_to_clear_seconds`.
- **State rendered at scrape time** (class `StateCollector`): every time Prometheus scrapes, `collect()` walks
  the stores and yields metric families. Example:

```python
            for a in store.active.values():
                counts[a.severity] = counts.get(a.severity, 0) + 1
            ...
            for s in ACTIVE_SEVERITIES:
                active.add_metric([store.source, s], counts.get(s, 0))
```

Every severity is emitted, with zero when there are none, so "0 critical alarms" is a real measurement. That is
different from PM, where a missing value is *absent*. The difference is deliberate: zero alarms is a fact, a
missing counter is not.

Label discipline: the alarm count per NF uses `nf`, the ManagedElement part of the DN (`managed_element()` in
`models/alarm.py`), not the full object DN, and never the alarm ID. Each distinct label combination is a separate
time series in Prometheus; alarm IDs would create a new series per alarm, forever.

A standby yields only `smo_connector_uptime_seconds`, so during a failover two pods never report the same alarms.

## 7.11 Events: `events/sink.py`

```python
        rec = {"ts": ..., "level": level, "logger": "smo_observability.events", "event": event, **redact.value(fields)}
        line = json.dumps(rec, separators=(",", ":"), default=str)
```

One JSON object per line on stdout. Under Juju, Pebble forwards stdout to Loki; Grafana's Loki panels filter with
`|= "smo_observability.events" | json | event=~"alarm\\..*"`. Every value passes through `redact.value`, which masks
keys that look like secrets and bearer tokens inside strings.

## 7.12 Shutting down safely

`Runtime.stop()`:

```python
        self._stop.set()
        await self.drop_subscription()
        for task in self._tasks:
            task.cancel()
```

Setting `_stop` ends every loop at its next wait; `drop_subscription` sends `DELETE` for the connector's own
subscription and removes the `state_dir` record; cancelling the tasks interrupts anything still waiting. If the
process is killed instead (no chance to clean up), the next start reads the record and deletes the orphan
(`cleanup_orphan_subscription`). Both paths were tested live against MiniSMO 0.7.1 (TEST-REPORT L8, L9).

## 7.13 Error handling summary

| Failure | Where handled | Effect |
|---|---|---|
| SMO unreachable / timeout | `_loop` | `smo_interface_up 0`, `collection.failed` event, backoff, retry |
| 401 / 403 | `_fail` | counted in `smo_authentication_failures_total` |
| Interface not offered | discovery | loop skips it; other domains continue |
| Bad PM file | `sync_pm_files` | counted invalid, file not retried |
| Bad notification | `server/app.py` | 400 / counted invalid |
| Prometheus not scraping | — | nothing breaks; metrics are rendered on demand |
| Leadership lost | `set_leader` | loops idle; subscription deleted by the subscription loop |

## 7.14 Exercises

1. **Read a test.** Open `tests/unit/test_alarm_store.py::test_out_of_order_change_ignored_and_clear_wins`. Predict
   each return value before reading the assertion.
2. **Change a threshold of behaviour.** Make `Backoff`'s cap 120 s instead of 300 s. Which test, if any, would notice?
   (Answer: none asserts the cap; add one in `tests/unit/` that calls `next_delay()` ten times and checks all
   values are ≤ 120.)
3. **Add an attribute.** Add `availabilityStatus` to `smo_managed_element_info`. Hint: it is already in the
   allowlist and read into `ManagedElement.attributes`; the change is in `StateCollector.collect`. Then run
   `python3 tools/gen_metrics_catalog.py` and the tests. Think about cardinality: how many values can this
   attribute take?
4. **Controlled failure.** In `tests/resilience/test_recovery.py`, set `producer.fail_next = 5` in the backoff test.
   Does it still recover? Why might it take longer?

## 7.15 Knowledge check

1. Which file would you change to support a producer that serves the Fault MnS under `/oss/fm/v2`? 
2. Why is the alarm ID not a Prometheus label?
3. What prevents the connector from acknowledging an alarm, even by mistake?
4. After a restart, why does the alarm storm alert not fire?

**Answers.** (1) None: set `source.paths.fault: fm` and `source.paths.fault_version: v2` (with `mns_root` ending
in `/oss`). (2) Each alarm would create a new time series that never goes away: unbounded cardinality. Alarm IDs go
to Loki events instead. (3) `GuardedClient._check` refuses PATCH (and PUT) unconditionally. (4) The first
reconciliation marks restored alarms `initial_sync`, and the storm rule counts only `reason!="initial_sync"`.
