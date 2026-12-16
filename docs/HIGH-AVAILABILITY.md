# High availability and resilience

## Modes

| Mode | How | Use |
|---|---|---|
| `single` (default) | One replica; Kubernetes / Pebble restart it | Labs, small deployments. Recovery time = restart time (seconds) |
| `kubernetes-lease` | Several replicas, one holds a `coordination.k8s.io/v1` Lease and works; the others wait | Faster takeover after node loss |

## What the leader does and the standby does not

Only the leader runs collection loops, owns the Fault MnS subscription and exports network state. A standby answers
health checks, exports self-monitoring only (`smo_leader 0`, uptime), and answers 503 to callbacks so the
producer retries. Each replica labels its own pod `smo-observability/role=leader` or `standby` from its first lease
round on, so a callback Service that selects `smo-observability/role: leader` reaches only the leader. The plain
Kubernetes manifests do that; the lab installer does it when `ha-mode` is `kubernetes-lease` at the time it creates
the `smo-callbacks` Service. If you turn HA on later, add the selector yourself:

```bash
sudo k8s kubectl -n smo patch svc smo-callbacks --type merge -p '{"spec":{"selector":{"smo-observability/role":"leader"}}}'
```

## Tested under Juju (lab, 2026-12-16)

Two units on one machine (`juju config ... ha-mode=kubernetes-lease`, `juju scale-application ... 2`), test script
`tests/lab/ha-test.sh`, charm revision 15: one unit collected (`smo_leader 1`), the other stood by (`smo_leader 0`);
the callback Service pointed at the leader only; after the leader pod was deleted, the standby took over in **6 s**,
collected at once, and the callback Service followed it. Found: a replica that started as standby never wrote its
`standby` label (only changes of leadership were labelled); fixed in revision 17 and covered by a test. Re-run on
revision 17: all 9 checks passed, takeover in **3 s**. A node failure cannot be shown on one machine.

## Failover sequence

1. Leader dies (node loss, OOM, eviction). Its Lease is no longer renewed.
2. After `lease_duration_s` (15 s default) a standby takes the Lease with a resourceVersion-checked update (two
   replicas cannot both succeed).
3. New leader: rediscovers capabilities, reconciles the full alarm list at once (`initial_sync`, so restored alarms
   are not counted as new) and creates its own subscription. A leader that is still alive but lost the Lease
   deletes its subscription itself; a leader that died leaves its subscription behind until that pod comes back
   with its `state_dir` (each replica has its own state directory).
4. Prometheus sees the series from the new pod; dashboards aggregate over pods, so the switch shows as a short gap.

Graceful shutdown (rolling upgrade, drain): SIGTERM → the leader deletes its own subscription, releases the Lease
(the standby takes over at once) and exits within the 20–30 s grace period.

## Guarantees and limits

- **No fencing.** Juju leadership and Kubernetes Leases do not stop a paused old leader from working for up to one
  lease period. Effects are limited to duplicate reads and duplicate notifications (deduplicated); the connector
  writes nothing to the network.
- **Duplicate subscriptions** are bounded: at most one per process. A crashed process's subscription is deleted
  by the next process when `state_dir` persists (container restart: always; pod replacement: only with the
  optional PVC). Without that, the orphan keeps failing at the producer (callbacks answered 404).
- **Delivery semantics:** at-least-once from the producer; idempotent processing; eventual consistency within one
  poll interval. Not exactly-once.
- **Event loss:** lifecycle events for changes that happen while no replica is leader and revert before the next
  poll are not seen. Active alarm state and counts are corrected by the next full read.
- **PM:** files already listed are processed again after a takeover (state is in memory); values are idempotent
  (same period, same value).
- **RPO/RTO:** RTO ≈ lease duration + one reconciliation when the leader dies without releasing the lease; 3-6 s
  measured in the lab when its pod was deleted (graceful release); RPO for alarm state =
  0 after reconciliation (the producer holds the truth); lifecycle events in the gap may be missing.

## Juju

`ha-mode=kubernetes-lease` with `juju add-unit -n 1` and the application deployed with `--trust` (the Lease and
pod-label API calls need permissions in the model namespace). Juju's own leader is not used for collection.

## Three VMs on one workstation

Three nodes on one physical host protect against process and VM failures, not host, disk or power failures. Use
it to learn failover, not to claim availability.
