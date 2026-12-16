# Chapter 22 — Testing and software delivery

**Learning objectives.** Describe the connector's test layers and what each can and cannot prove; write a test
against the mock producer; run the charm's state tests; read the CI and release workflows; publish a charm and its
image to Charmhub; and write a test report that never claims more than was run.

**Key terms:** unit test, integration test, mock, fixture, ASGI transport, resilience test, interoperability test,
evidence, state test (`ops.testing`), CI, release channel (edge, beta, candidate, stable), revision, resource,
OCI image, rock, SBOM, reproducibility.

---

## 22.1 What a test can prove

A test proves one thing: *this input produced this output on this day*. Everything else is inference. The
connector therefore keeps four kinds of evidence apart, and the test report (`docs/TEST-REPORT.md`) says which kind
each claim rests on:

| Layer | Talks to | Proves | Cannot prove |
|---|---|---|---|
| Unit | nothing (pure functions, the alarm store, the parser) | the logic is right for the cases written down | that a real SMO sends those cases |
| Integration | a **mock** producer written from the standards (`tests/mock_producer.py`) | the adapters speak the standard as we read it | that a vendor reads it the same way |
| Resilience | the mock, with injected failures | recovery: missed notifications, restarts, errors, leader changes | timing on a real network |
| Interoperability | a **real** MiniSMO, live | it works with that system, that version, that day | anything about other vendors |
| Charm state | a simulated Juju model (`ops.testing`) | the charm reacts correctly to events and renders valid config | that Juju, Kubernetes and COS behave as simulated |

A mock written by the same person who wrote the adapter shares that person's misunderstandings. That is why the
live runs matter: they found the missing `dnPrefix` in PM object names, the self-signed callback problem, raise
events lost after id reuse, notifications sent in the wrong order (GAP-17), and a "changed" event counted twice.
None of those showed up against the mock.

## 22.2 Running the tests

```bash
. .venv/bin/activate
pip install pytest pytest-asyncio "ops[testing]" cosl cryptography
python -m pytest -q                                  # connector: unit, integration, resilience
(cd charm && python -m pytest tests/unit -q)         # charm state tests
```

At the time of writing: 77 connector tests and 11 charm tests, all passing, in well under two seconds. Speed matters:
tests that take minutes stop being run before each commit.

## 22.3 A unit test

`tests/unit/test_alarm_store.py`, written after the live retest showed a change notification arriving after the
list read had already applied it:

```python
def test_change_already_applied_by_list_read_is_late():
    s, ev = store()
    s.reconcile([mk("1", sev="MAJOR")])
    s.reconcile([mk("1", sev="CRITICAL")])          # the list read sees the change first
    ev.clear()
    assert s.notify(*n("1", "notifyChangedAlarm", T0 + timedelta(seconds=5), perceivedSeverity="CRITICAL")) == "late"
    assert ev == []
    assert s.notify(*n("1", "notifyChangedAlarm", T0 + timedelta(seconds=9), perceivedSeverity="MINOR")) == "accepted"
    assert ev == [("changed", "1", "notification")]
```

Pattern: **arrange** (build a store, feed it a known state), **act** (deliver a notification), **assert** (the
result and the events). The second half matters as much as the first: it proves the fix did not swallow real
changes. Every bug found live gets a test like this before the fix, so it cannot come back unnoticed.

## 22.4 An integration test against the mock producer

The mock is a small web application (Starlette) that implements the parts of TS 28.532, TMF639 and TMF642 the
connector uses. The trick that makes it fast: `httpx.ASGITransport` lets the connector's real HTTP client call the
mock **in memory**, with no network and no ports.

```python
async def test_tm_forum_only_system():
    r = await resolve(url_settings(), transport(MockProducer(offer=("tmf639", "tmf642"))))
    assert r.dropped == ["mns_root"] and r.settings.source.mns_root is None
    assert r.fault_interface == "tmf642-alarm-management"
```

`MockProducer(offer=...)` publishes only some standards; everything else answers 404. The test proves that with
only `source.url` configured, a TM Forum-only system ends up with TMF642 as the alarm source and no 3GPP polling.
`pytest-asyncio` runs `async def` tests; fixtures in `tests/conftest.py` build settings, producers and runtimes.

## 22.5 Resilience tests

`tests/resilience/test_recovery.py` breaks things on purpose:

```python
async def test_missed_clear_recovered_by_reconcile(producer, runtime_factory):
    aid = producer.raise_alarm(DU)
    rt = runtime_factory()
    await rt.sync_alarms()
    producer.clear_alarm(aid)              # the clear notification never arrives
    await rt.sync_alarms()
    assert rt.alarms.active == {}
    assert rt.sink.events("alarm.cleared")[0]["reason"] == "reconciled"
```

Others cover a restart with empty state (alarms must come back as `initial_sync`, not as new alarms that would
page someone), producer errors with backoff, and leader election against a fake Kubernetes API.

## 22.6 Live interoperability runs and evidence

A live run is only worth something if someone else can check it. Each one leaves a file in
`tests/interoperability/evidence/` with the MiniSMO version and commit, the configuration (no secrets), the exact
metrics at the end, and the per-alarm timeline for anything unexpected. The test report links each test id (L1 to
L42) to its evidence. When a run fails because of the lab setup rather than the product (for example, MiniSMO
restarted without the trust bundle for the connector's callback certificate), the evidence says so, in the same
place.

## 22.7 Charm state tests

`ops.testing` simulates the Juju model around the charm: config, secrets, relations, the workload container and
its files, commands the charm runs in the container. A test builds a `State`, fires an event and inspects the state
that comes out:

```python
def test_trust_action_shows_then_trusts(tmp_path):
    s = secret()
    con, st = trust_state(tmp_path, s)          # container whose `fetch-certificate` returns a known certificate
    c = ctx()
    c.run(c.on.action("trust-producer-certificate"), st)
    assert c.action_results["sha256-fingerprint"] == "AB:CD:EF" and "next-step" in c.action_results
    assert not (tmp_path / "trusted-ca.pem").exists()                 # showing trusts nothing
    out = c.run(c.on.action("trust-producer-certificate", params={"fingerprint": "abcdef"}), st)
    assert "PINNED" in (tmp_path / "trusted-ca.pem").read_text()
```

One test also feeds the configuration the charm renders into the connector's own Pydantic model, so a charm option
can never produce a file the connector refuses.

## 22.8 Continuous integration

`.github/workflows/ci.yaml` runs on every push and pull request, on one free Ubuntu runner:

1. install from the hashed lock file;
2. connector tests, charm tests;
3. dashboards regenerated from source and compared (`git diff --exit-code`);
4. every dashboard and alert query refers to a metric the connector exports;
5. charm assets, metrics catalog and SBOM in sync with their sources;
6. documentation references resolve (`tools/check_docs.py`);
7. the handbook's runnable example still runs;
8. everything byte-compiles.

Steps 3 to 7 exist because generated files drift silently: a dashboard edited by hand, a metric renamed in code but
not in an alert. CI makes drift a red build instead of a surprise in a NOC.

## 22.9 Release: rock, charm, Charmhub

`.github/workflows/release.yaml` runs on a version tag (`v0.1.0`) or by hand with a channel:

1. version in `pyproject.toml`, `rockcraft.yaml` and the tag must agree;
2. all tests again;
3. `rockcraft pack` builds the OCI image (the rock) from `containers/rockcraft.yaml`;
4. `charmcraft pack` builds the charm; packages with compiled parts come from wheels (building them from source
   broke once when an upstream build tool changed, see the release run of 2026-12-15);
5. `charmcraft upload` sends the charm and gets a **revision** number;
6. `charmcraft upload-resource` sends the image as the charm's `connector-image` resource;
7. `charmcraft release` puts that revision with that resource revision into a **channel**.

Packing happens directly on the Ubuntu 24.04 runner (`--destructive-mode`), because the runner already matches the
charm and rock base and has no LXD.

Channels say how much trust a build has earned:

| Risk | Meaning here |
|---|---|
| edge | every successful release run; what the lab uses |
| beta | ran end to end in the lab (Juju, COS, dashboards seen) |
| candidate | ran against a second producer or in a customer-like environment |
| stable | candidate plus time, no open critical issues |

Moving a revision between channels needs no rebuild: `charmcraft release <charm> --revision=N --channel=latest/beta
--resource=connector-image:M`. The store token lives only in the repository secret `CHARMHUB_TOKEN`. In this repository the `promote` workflow does exactly that, run by hand from GitHub Actions.

## 22.10 Writing the test report honestly

Rules the report follows, and that any report you write about this connector should follow:

- Every PASS names its evidence. No evidence, no PASS.
- NOT EXECUTED is a normal result, with the reason (for example: image build had no Docker in that environment).
- A finding about the other system is reported to its owner as a proposal, with the standard behind it and a test
  that will show when it is fixed (see `MINISMO-STANDARDS-ENHANCEMENT-PROPOSALS.md`, P1 to P14).
- A finding that turns out to be wrong is withdrawn in the open (GAP-14: TMF642 v4.0.0 does define `Alarm.id` as
  an integer).

## 22.11 Exercises

1. Add a mock producer option that delays every notification by one poll interval, and a test that proves the
   connector counts those notifications as `late`, not `duplicate`.
2. Break `managed_element` on purpose (return the full DN) and see which tests fail. Then restore it.
3. Read the last release run's log in GitHub Actions and find the charm revision and resource revision it
   released.
4. Promote a revision from edge to beta in a fork of the repository with your own Charmhub name.

## 22.12 Summary

Fast unit, integration and resilience tests protect the logic; live runs against a real system protect against
shared misunderstandings; state tests protect the charm; CI protects against drift; the release workflow turns a
green build into a revision in a channel. The report says exactly which of these each claim stands on.
