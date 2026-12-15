# Chapter 18 — Ceph and distributed storage

**Learning objectives.** Explain block, file and object storage; describe how Ceph spreads data and survives disk and
node failures; know where storage matters for this project (COS data, connector state) and where it does not.

**Key terms:** block, file, object storage, RADOS, OSD, monitor (MON), manager (MGR), placement group, CRUSH,
replication, erasure coding, RBD, CephFS, RADOS Gateway (S3), MicroCeph, CSI, StorageClass, PersistentVolume.

This chapter is conceptual: no Ceph cluster was built for this project. Commands are from Canonical's and Ceph's
documentation and are marked as not run.

---

## 18.1 Three kinds of storage

| Kind | Looks like | Typical use in a telco cloud |
|---|---|---|
| Block | a raw disk | VM disks (OpenStack Cinder), databases, Kubernetes PersistentVolumes |
| File | a shared folder | shared configuration, home directories (CephFS) |
| Object | buckets of objects over HTTP (S3 API) | backups, logs and metrics in scalable COS (Loki, Mimir, Tempo store chunks in object storage) |

## 18.2 How Ceph works

Ceph stores everything as objects in **RADOS**. Disks are run by **OSD** daemons; **monitors** keep the cluster
map; **managers** collect statistics. An object goes into a **placement group**, and the **CRUSH** algorithm computes
which OSDs hold that group, so any client can find data without asking a central server. Durability comes from
**replication** (usually 3 copies on 3 different hosts) or **erasure coding** (data plus parity chunks, less raw
space, more CPU). When a disk or host fails, Ceph re-creates the missing copies elsewhere.

On top of RADOS: **RBD** (block devices), **CephFS** (file system) and **RADOS Gateway** (S3 and Swift).

## 18.3 Canonical's packaging

**MicroCeph** is a snap that installs a small Ceph cluster with a few commands; Charmed Ceph deploys larger clusters
with Juju; Canonical OpenStack (Sunbeam) can use MicroCeph for its storage. (Commands below not run here.)

```bash
sudo snap install microceph
sudo microceph cluster bootstrap
sudo microceph disk add --all-available --wipe        # destroys data on those disks
sudo microceph.ceph status
```

## 18.4 Where storage matters for this project

| Data | Where it lives | Needs distributed storage? |
|---|---|---|
| Connector state (`state_dir`: own subscription URL) | a few hundred bytes; emptyDir or a small PVC | no; losing it costs one orphan subscription, cleaned up by the SMO or the next run |
| Connector metrics and events | not stored by the connector; sent to COS | no |
| COS Lite Prometheus and Loki data | PersistentVolumes on the node (local-storage in the lab) | for production, yes: a PVC on replicated block storage survives node loss |
| Scalable COS (Mimir, Loki, Tempo) | object storage (S3 API) | yes: RADOS Gateway or another S3 store |

The connector is deliberately stateless: the SMO is the source of truth, and a restart rebuilds everything with one
list read (`initial_sync`). That is why it needs no Ceph.

## 18.5 Exercises

1. A three-node Ceph cluster with 3x replication loses one node. Is data lost? Can it still accept writes?
2. Why does scalable COS use object storage rather than block storage for metrics?
3. What would you lose if the lab VM's disk failed, and what would come back by itself?

## 18.6 Sources

- Ceph architecture: https://docs.ceph.com/en/latest/architecture/
- MicroCeph: https://canonical-microceph.readthedocs-hosted.com/
