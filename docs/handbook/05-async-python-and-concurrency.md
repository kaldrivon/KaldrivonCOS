# Chapter 5 — Asynchronous Python and concurrent applications

**Learning objectives.** Explain blocking versus non-blocking I/O; read and write `async`/`await` code; use tasks,
semaphores, locks, timeouts and cancellation; recognise race conditions and deadlocks; design retries with
exponential backoff and jitter; and explain the connector's concurrency architecture and why one unresponsive
system cannot freeze it.

**Key terms:** synchronous, asynchronous, blocking, non-blocking, event loop, coroutine, `async def`, `await`,
task, `gather`, queue, worker, semaphore, lock, timeout, cancellation, race condition, deadlock, retry, exponential
backoff, jitter, backpressure.

---

## 5.1 Why a monitoring program must not wait

Picture an NMS polling 100 network elements one after the other. Element 42 has a half-open TCP session: it accepts
the connection and never answers. A naive poller waits on element 42 forever, and the other 99 are never polled
again. The NOC sees a frozen screen that still looks healthy. That is the failure this chapter prevents.

Most of a monitoring program's time is spent **waiting**: for a TCP connection, for TLS, for the server to answer.
The CPU is idle during that wait. Concurrency means using that idle time for other requests.

## 5.2 Synchronous, blocking

A **synchronous** call runs to completion before the next line runs. A **blocking** call is a synchronous call that
waits for something outside the program (network, disk). In a single thread, one blocking call stops everything.

```python
import time
def get_alarms(nf):
    time.sleep(0.1)          # stands for a network round trip; the whole program waits here
    return []
for nf in nfs:               # 100 NFs x 0.1 s = 10 s, and one hung NF = forever
    get_alarms(nf)
```

## 5.3 Asynchronous, non-blocking: the event loop

Python's **asyncio** runs many activities in one thread. An activity is a **coroutine**, defined with `async def`.
When a coroutine reaches `await` on something that would wait (a network read, a sleep), it hands control back to
the **event loop**, which runs another coroutine that is ready. When the network data arrives, the loop resumes the
first one where it stopped.

```python
import asyncio
async def get_alarms(nf):
    await asyncio.sleep(0.1)     # "wait for the network" without blocking the loop
    return []
```

Line by line: `async def` makes `get_alarms` a coroutine function; calling it returns a coroutine object, which does
nothing until awaited or scheduled. `await asyncio.sleep(0.1)` suspends this coroutine for 0.1 s and lets others run.

A telecom comparison: the event loop is like a single operator handling many trouble tickets. They do not stare at
one ticket while waiting for a field engineer to call back; they put it aside and work on the next, and pick it up
when the call comes. Limits of the comparison: the operator really is one person (one thread), so CPU-heavy work
(parsing a huge file) still holds everyone up while it runs.

## 5.4 Tasks and gather

`asyncio.create_task(coro)` schedules a coroutine to run concurrently and returns a **task** you can await or
cancel later. `asyncio.gather(*coros)` runs several and waits for all of them.

## 5.5 Semaphores, locks, timeouts, cancellation

- **Semaphore**: at most N coroutines inside a block at once. Used to avoid sending 1000 simultaneous requests to
  one SMO (**backpressure** toward the producer).
- **Lock**: at most one. Used when two coroutines must not do the same thing at the same time.
- **Timeout**: `asyncio.wait_for(coro, seconds)` raises `TimeoutError` if the coroutine is not done in time.
- **Cancellation**: `task.cancel()` raises `CancelledError` inside the task at its next `await`, so it can clean up.

## 5.6 The 100-NF experiment (runnable)

`docs/handbook/examples/ch05_100_nfs.py` simulates 100 NFs answering in 50–150 ms; `NF-042` never answers. No network
is used; all data are **synthetic**. It compares four strategies. The heart of strategy 3 and 4:

```python
async def concurrent(limit=10, timeout=1.0, retries=0):
    sem = asyncio.Semaphore(limit)

    async def one(nf):
        for attempt in range(retries + 1):
            try:
                async with sem:
                    return await asyncio.wait_for(get_alarms(nf), timeout)
            except asyncio.TimeoutError:
                if attempt == retries:
                    raise
                await asyncio.sleep(random.uniform(0, 0.1 * 2 ** attempt))   # backoff with full jitter
    results = await asyncio.gather(*(one(nf) for nf in DELAYS), return_exceptions=True)
```

- `async with sem:` waits for a free slot (10 at most) and releases it when the block ends, even on error.
- `asyncio.wait_for(…, timeout)` turns "forever" into "one second".
- `return_exceptions=True` makes `gather` return the exception for NF-042 instead of failing the whole batch: one
  bad element does not lose the 99 good answers.
- The sleep before a retry grows (`2 ** attempt`) and is randomised (`uniform(0, …)`).

Actual output from one run on 2026-12-13 (times vary slightly between machines and runs):

```
1 sequential, no timeout : still stuck after 5.0 s (hung on NF-042)
2 sequential, 1 s timeout: 10.66 s, 10 alarms, failed: ['NF-042']
3 concurrent, limit 10  :  1.34 s, 10 alarms, failed: ['NF-042']
4 concurrent + 2 retries:  3.41 s, 10 alarms, failed: ['NF-042']
```

Reading it: without a timeout the poller never finishes (the frozen NOC screen). A timeout alone makes it finish,
but every NF still waits its turn: about 100 × 0.1 s plus the 1 s timeout. Concurrency with a limit of 10 does the
same work in about one tenth of the time and still isolates NF-042. Retries cost time (two more timeouts for NF-042)
and only help when failures are transient: they cannot fix a hung element.

**Exercise.** Change `limit` to 1, 50 and 100 and explain the times. Then make NF-042 answer on its third attempt
(hint: count calls in a dictionary) and run strategy 4 again. How many alarms and failures do you get? *(10 alarms,
no failures: NF-042 now answers, but 42 is not a multiple of 10, so it has no alarm.)*

## 5.7 Exponential backoff and jitter

After a failure, retrying immediately and at a fixed interval has two problems: it hammers a struggling server,
and when many clients failed together (a shared outage) they all retry at the same moments. **Exponential backoff**
doubles the wait after each failure; **jitter** randomises it. The connector uses "full jitter": a random wait
between 0 and `base × 2^failures`, capped (`collection/backoff.py`):

```python
    def next_delay(self) -> float:
        self.failures += 1
        return random.uniform(0, min(self.cap, self.base * (2 ** (self.failures - 1))))
```

With `base = 2 s` and `cap = 300 s`, waits are drawn from [0, 2], [0, 4], [0, 8] … up to [0, 300] seconds.
`reset()` after a success starts again from the small window.

## 5.8 Race conditions and deadlocks

A **race condition** is a result that depends on timing. Example in this project: a notification says "alarm 17
cleared" while a poll that started earlier returns a list that still contains alarm 17. If the poll's result were
applied blindly after the notification, alarm 17 would come back. The alarm store avoids that by comparing the
producer's times and by tombstones for cleared alarms (Chapter 7, 7.7). Because asyncio runs one coroutine at a time
and switches only at `await`, the store's methods (which contain no `await`) are never interrupted half-way: that
removes a whole class of races without locks.

A **deadlock** is two activities each waiting for the other. With asyncio the usual form is awaiting something that
can only happen after the current coroutine finishes, or holding a lock while awaiting a call that needs the same
lock. The connector keeps lock use to one place (`OAuth2ClientCredentials.token`) and never awaits anything else while
holding it except the token request itself.

## 5.9 The connector's concurrency architecture

```mermaid
flowchart TB
  L[asyncio event loop, one thread]
  L --> F[fault loop]
  L --> I[inventory loop]
  L --> P[PM loop]
  L --> N[intent loop]
  L --> S[subscription loop]
  L --> H[housekeeping]
  L --> W1[HTTP server :8080]
  L --> W2[HTTPS server :8443]
  L --> E[lease elector]
  F & I & P & N --> SEM{{semaphore: source.max_concurrency}}
  SEM --> SMO[(SMO northbound)]
```

*Below the diagram.* Everything runs in one event loop (`main._run` → `asyncio.run`). Each data domain has its own
loop task created in `Runtime.start()`; the web servers and the lease elector are further tasks. All requests toward
the SMO pass one semaphore. Consequences:

- A hung PM file download delays only the PM loop; alarms keep flowing.
- Every request has a timeout (`source.timeout_s`, 10 s by default, set on the HTTP client).
- A failing domain backs off on its own; the others keep their normal intervals.
- Shutdown sets one event (`_stop`) that every loop waits on, so all loops end promptly, then the remaining tasks
  are cancelled (`Runtime.stop()`).
- Prometheus scrapes never wait for the network: `/metrics` renders in-memory state.

The generic loop (`runtime.py`, `_loop`) puts these together; it is explained line by line in Chapter 7, 7.7.

## 5.10 Practical exercise with the real code

Run the resilience test that injects failures:

```bash
python3 -m pytest tests/resilience/test_recovery.py::test_producer_errors_back_off_then_recover -v
```

It makes the mock producer answer `500` twice, runs the real `_loop`, and asserts the alarms arrive afterwards and
that `collection.failed` events were written. Change `producer.fail_next` to 20: does the test still pass within its
time budget? Why? *(It can fail: with more failures the backoff windows grow; the test waits at most ~4 s.)*

## 5.11 Common mistakes

| Mistake | Effect | Fix |
|---|---|---|
| Calling a blocking function (`time.sleep`, `requests.get`) inside a coroutine | freezes every task | use the async version (`asyncio.sleep`, `httpx.AsyncClient`) or run it in a thread |
| Forgetting `await` | the coroutine never runs; a warning appears | `await` it or create a task |
| No timeout on network calls | one hung peer stalls a loop forever | timeouts on every client |
| Unbounded `gather` over thousands of peers | overload of the producer and of memory | semaphore |
| Swallowing `CancelledError` | shutdown hangs | re-raise it (see `_loop`) |

## 5.12 Summary

The connector waits a lot and computes little, which is exactly what asyncio is for. Timeouts bound every wait,
semaphores bound load on the SMO, separate loops isolate failures, and backoff with jitter keeps retries polite.

## 5.13 Knowledge check

1. Why does `asyncio` avoid many race conditions without locks?
2. What does `return_exceptions=True` change in `gather`?
3. Why add jitter to backoff?
4. Which part of the connector protects the SMO from too many parallel requests?

**Answers.** (1) Coroutines switch only at `await`, so code without `await` runs without interruption. (2) Failures
are returned as values instead of aborting the whole gather. (3) To spread retries of many clients over time after a
shared outage. (4) The semaphore sized by `source.max_concurrency`.
