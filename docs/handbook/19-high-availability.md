# Chapter 19 — High availability and redundancy

**Learning objectives.** Explain active-active and active-standby, stateless and stateful, leader election,
Kubernetes Leases, quorum, split-brain and fencing, failover and failback, idempotency, deduplication and
reconciliation, delivery guarantees, RPO and RTO, and failure domains, using what the connector actually does. Know
what it guarantees and what it does not.

**Key terms:** availability, redundancy, failure domain, active-active, active-standby, stateless, stateful,
leader election, lease, quorum, split-brain, fencing, failover, failback, idempotency, deduplication,
reconciliation, at-least-once, exactly-once, RPO, RTO.

---

## 19.1 Start from the telecom picture

You know 1+1 and N+1 redundancy from network elements: a standby board takes over when the active one fails, and
the hard problems are detecting the failure fast and making sure the two boards never both think they are active.
Software HA has the same two problems with different tools. The comparison holds well for the *control* question
(who is active). It holds less well for *state*: a standby board usually mirrors state from the active one, while
the connector's standby holds no state at all and rebuilds it from the SMO.

## 19.2 Four layers of HA, and which one this chapter is about

| Layer | What fails | Who handles it | In this project |
|---|---|---|---|
| Infrastructure | server, disk, power, VM | the hardware / hypervisor / MAAS / OpenStack | outside the connector |
| Kubernetes | node, kubelet, container | Kubernetes reschedules pods; control plane HA needs 3 nodes | Chapter 10 |
| Storage | disk, storage node | Ceph replication | Chapter 18 |
| Application | the connector process or its decisions | the connector and Pebble | **this chapter** |

A highly available Kubernetes cluster does not make an application highly available by itself. If two copies of the
connector both subscribed and both exported alarms, Kubernetes would happily keep both running, and the NOC would
see every alarm twice.

## 19.3 Stateless versus stateful

A **stateful** application owns data that exists nowhere else; losing it loses information. A **stateless** one
can be restarted empty and recover everything from elsewhere.

The connector is deliberately **stateless where it matters**: the SMO holds the truth (alarm list, inventory, PM
files). Its in-memory picture (`AlarmStore`, `PmStore`, `InventoryStore`) is a cache rebuilt by one pass of each
loop. Proven in tests and live:

- `tests/resilience/test_recovery.py::test_connector_restart_rebuilds_state`: a new runtime against the same
  producer reaches the same active alarms, and marks them `initial_sync` so they are not counted as new.
- Live (TEST-REPORT L10): MiniSMO restarted under the running connector; the connector marked the interface down,
  backed off, and recovered without intervention.

The one piece of state worth keeping across restarts is tiny: the URL of the connector's own subscription
(`state_dir`). Section 19.8 explains why.

## 19.4 Active-active versus active-standby

| | Active-active | Active-standby |
|---|---|---|
| All replicas work | yes | only the leader |
| Throughput | scales | one replica's worth |
| Duplicate risk | high unless work is partitioned | low |
| Takeover time | none (others already work) | detection + takeover |

The connector is **active-standby**. Its work is small (one SMO, a few requests a minute), so scaling out buys
nothing, and every replica doing the same reads would mean duplicate subscriptions and duplicate series. A standby
(`smo_leader 0`) answers health checks, exports only `smo_connector_uptime_seconds` (see `StateCollector.collect`),
and answers callbacks with `503` so the SMO retries against the leader.

## 19.5 Leader election with a Kubernetes Lease

A **Lease** (`coordination.k8s.io/v1`) is a small Kubernetes object with a holder name and a renew time. The rule is
simple: whoever holds a lease that was renewed less than `leaseDurationSeconds` ago is the leader.

`coordination/lease.py`, `try_acquire()`, does:

1. `GET` the Lease. If it does not exist, `POST` one naming itself.
2. If someone else holds it and renewed recently, give up for now.
3. Otherwise `PUT` the Lease with itself as holder. The `PUT` carries the `resourceVersion` it read.

Step 3 is what makes it safe. The Kubernetes API server accepts an update only if `resourceVersion` still matches
the stored object (optimistic concurrency). If two standbys try to take over at the same moment, one `PUT` succeeds
and the other gets `409 Conflict`. Tested in `test_lease_single_leader_and_takeover`, including that a stale write
from the old leader is refused.

The leader renews every third of the lease duration; a standby checks every half. With the default 15 s, takeover
after a crash takes about 15 s plus up to 7.5 s.

```mermaid
sequenceDiagram
  participant A as replica A (leader)
  participant K as Kubernetes API (Lease)
  participant B as replica B (standby)
  A->>K: PUT lease (holder A, renewTime t0, rv 41)
  K-->>A: 200 (rv 42)
  B->>K: GET lease
  K-->>B: holder A, renewed t0
  Note over A: node fails at t1
  B->>K: GET lease (t1 + 15 s)
  K-->>B: holder A, renewTime too old
  B->>K: PUT lease (holder B, rv 42)
  K-->>B: 200 (rv 43)
  Note over B: set_leader(True): rediscover, full reconcile, own subscription
```

*Below the diagram.* The Lease is the shared truth; replicas never talk to each other. The API server's
resourceVersion check is the referee.

## 19.6 Quorum, split-brain and fencing

**Split-brain** is two nodes both acting as leader. Classic clusters prevent it with **quorum** (a majority must
agree) and **fencing** (the old leader is forcibly stopped: power off, storage cut). The connector relies on the
Kubernetes API server, which itself runs on a quorum (etcd needs a majority of its members). But a Lease is not
fencing: a leader that froze (paused VM, stalled node) and wakes up after losing the Lease keeps working until its
next renew attempt fails.

The connector's answer is to make that overlap harmless instead of impossible:

- everything it sends to the SMO is a read, plus its own subscription;
- notification handling is idempotent (19.7);
- a leader that sees it lost the Lease stops collecting and deletes its own subscription
  (`_subscription_loop` drops it when `self.leader` is false).

`docs/HIGH-AVAILABILITY.md` states the guarantee in one line: the overlap can cause duplicate reads and duplicate
notifications, never wrong state, because the connector writes nothing to the network.

Do not assume Juju leadership alone gives fencing either. Juju elects a leader unit for the charm's own coordination,
but the workload of the old leader can still be running. That is why the charm uses the Kubernetes Lease for the
workload (`ha-mode=kubernetes-lease`) rather than Juju leadership.

## 19.7 Idempotency, deduplication, reconciliation

An operation is **idempotent** if doing it twice has the same effect as doing it once. The SMO delivers
notifications **at least once**: it retries when it does not get a success answer in time, so the connector can see
the same notification twice. `AlarmStore.notify` in `reconciliation/alarm_store.py`:

| Situation | Result | Effect |
|---|---|---|
| Same (alarmId, type, eventTime, notificationId) again | `duplicate` | ignored |
| A clear for an alarm a list read already cleared | `late` | ignored, no second event |
| A raise for an alarm a list read already added with the same content | `late` | ignored |
| An update older than the stored state | `out_of_order` | ignored |
| A raise older than a known clear | `out_of_order` | ignored (a clear wins) |

**Reconciliation** is the safety net. Every poll compares the full list with the store and corrects both directions.
Live tests showed why it is not optional:

- MiniSMO 0.7.1 sent no raise events after an NF was deleted and re-added (an id-reuse bug, since fixed): four
  alarms were added by reconciliation.
- MiniSMO 0.7.2 sends no event for severity changes and none when an NF's alarms disappear with the NF: again
  corrected by reconciliation.

The metric `smo_alarm_reconcile_corrections_total` counts these corrections. With subscriptions on and a perfect
producer it stays at zero; a growing value means notifications are being lost or are not sent.

## 19.8 Why the subscription URL is kept on disk

The connector is stateless except for one thing it created at the SMO: its subscription. If the process is killed
without a chance to clean up (`SIGKILL`, out-of-memory, node loss), that subscription stays at the SMO and keeps
trying to deliver to a callback secret nobody knows any more. The live test reproduced it (TEST-REPORT L9b).

`state_dir` fixes the common case: the connector writes the subscription URL to a small file, deletes the
subscription on graceful stop, and at start deletes whatever URL the file still names (`cleanup_orphan_subscription`).
That works across container restarts (the container filesystem survives) and, with the optional PVC
(`deployment/kubernetes/60-pvc.optional.yaml`), across pod replacement.

## 19.9 Delivery guarantees, RPO and RTO

| Term | Meaning | For the connector |
|---|---|---|
| At-least-once | every message arrives, maybe twice | what the SMO provides; handled by deduplication |
| Exactly-once | every message arrives once | **not claimed**: not provable across a network and two systems |
| Eventual consistency | correct after some time | correct within one poll interval |
| RPO (recovery point objective) | how much data you can lose | alarm *state*: 0 after reconciliation; lifecycle *events* for changes that happen and revert while no replica is leader can be missed |
| RTO (recovery time objective) | how long until service is back | single replica: container restart (seconds) plus one poll; lease mode: about 15–23 s plus one poll |

These are design values, not measurements on a cluster. The lab run (Chapter 23) is where they get measured.

## 19.10 Failure domains

A **failure domain** is the set of things that fail together. Two replicas on the same node share one failure domain:
the node. The Kubernetes manifest asks the scheduler to spread them (`podAntiAffinity` on `kubernetes.io/hostname` in
`40-deployment.yaml`) and a PodDisruptionBudget keeps one running during a drain.

Three VMs on one workstation are three Kubernetes nodes but **one** physical failure domain. A host reboot, a
disk failure or a power cut takes all three. Use such a lab to learn failover behaviour, not to claim availability.

## 19.11 Failover and failback

**Failover** is the standby taking over. **Failback** is returning to the original active one. The connector has no
preferred leader, so there is no failback: whoever holds the Lease stays leader until it fails or stops. That avoids a
second, unnecessary takeover (and a second short gap in the data).

## 19.12 Hands-on exercises

1. **Restart rebuilds state** (no cluster needed):
   `python3 -m pytest tests/resilience/test_recovery.py -v`. Read `test_connector_restart_rebuilds_state` and
   `test_orphan_subscription_deleted_after_crash`. Expected: all pass.
2. **Lease race**: in `test_lease_single_leader_and_takeover`, change the stale write to use the current
   resourceVersion. What happens, and why is that not a realistic scenario? *(It succeeds: the fake API accepts it.
   A real old leader cannot know the new resourceVersion without reading the Lease, and reading it would show it
   lost.)*
3. **On a cluster** (lab profile 2): deploy with 2 replicas and `coordination.mode: kubernetes-lease`, then
   `kubectl -n smo-observability get pods -L smo-observability/role`. Delete the leader pod and watch the label move
   and `smo_leader` switch in dashboard 19. Measure the gap in `smo_alarms_active`.

## 19.13 Common mistakes

| Mistake | Consequence |
|---|---|
| Scaling the connector to 3 replicas in `single` mode | three subscriptions, every alarm counted three times |
| Treating Juju leadership as fencing | two workloads can act as leader during a split |
| Disabling reconciliation because "we have notifications" | missed raises and clears stay wrong forever (see 19.7) |
| Claiming exactly-once delivery | cannot be demonstrated; say at-least-once with idempotent processing |
| Counting three VMs on one host as redundant hardware | one power cut takes everything |

## 19.14 Knowledge check

1. Why is the connector active-standby and not active-active?
2. What prevents two standbys from both taking the Lease?
3. Name two situations, seen in live tests, where reconciliation corrected state.
4. What is the one piece of state the connector keeps on disk, and why?
5. Why is there no failback?

**Answers.** (1) Its workload is small, and parallel replicas would create duplicate subscriptions and series.
(2) The API server's resourceVersion check: only one `PUT` with the read version succeeds. (3) Raises not sent after
NF re-add (0.7.1); severity changes and NF deletion not notified (0.7.2). (4) Its own subscription URL, so an orphan
left by a crash can be deleted. (5) There is no preferred leader; staying put avoids another takeover gap.
