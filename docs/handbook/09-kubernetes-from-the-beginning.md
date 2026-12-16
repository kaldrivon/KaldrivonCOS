# Chapter 9 — Kubernetes from the beginning

**Learning objectives.** Explain Kubernetes' core objects through the connector's own manifests; deploy the
connector without Juju; and understand probes, services, secrets, RBAC, network policy and leader election with a
Lease.

**Key terms:** cluster, node, control plane, kubelet, pod, container, Deployment, ReplicaSet, Service, ConfigMap,
Secret, ServiceAccount, Role, RoleBinding, Lease, probe (startup, liveness, readiness), PersistentVolumeClaim,
NetworkPolicy, namespace, label, selector, `kubectl`.

---

## 9.1 The idea

You tell Kubernetes the **desired state** ("two copies of this container, with this configuration, reachable on this
port"), and its controllers keep changing the actual state until it matches. A telecom comparison: like an OSS
that keeps re-applying a golden configuration, except that this one also restarts failed processes and moves them
to healthy servers.

## 9.2 The parts of a cluster

| Part | Runs where | Does |
|---|---|---|
| API server | control plane | the only door: every `kubectl` command and every controller talks to it |
| etcd | control plane | the database of desired and actual state |
| scheduler | control plane | picks a node for each new pod (resources, affinity) |
| controller manager | control plane | the loops that make actual state match desired state (Deployments, ReplicaSets, ...) |
| kubelet | every node | starts and watches the containers of the pods on its node, runs probes |
| container runtime | every node | pulls images and runs containers (containerd in Canonical Kubernetes) |
| CNI network | every node | gives every pod an address and routes between them (Cilium in Canonical Kubernetes) |

On the lab VM all of this runs on one machine: it is control plane and worker at once. Nothing in the connector
depends on that; the same manifests work on a 3-node cluster.

## 9.3 kubectl in ten minutes

`kubectl` sends requests to the API server. The grammar is always *verb, kind, name, options*:

```bash
kubectl get pods -n smo                          # list (get), in namespace smo
kubectl get pods -A -o wide                      # all namespaces, with node and pod IP
kubectl describe pod <name> -n smo               # everything, plus recent Events at the end
kubectl logs <pod> -c <container> -n smo         # a container's output; --previous for the crashed one
kubectl exec -it <pod> -c <container> -n smo -- sh
kubectl get svc,endpoints -n smo                 # Services and the pod addresses behind them
kubectl get <kind> <name> -o yaml                # the full object as the API server stores it
kubectl explain deployment.spec.strategy         # built-in documentation of any field
kubectl get events -A --sort-by=.lastTimestamp   # what happened recently, cluster-wide
```

On Canonical Kubernetes, prefix with `sudo k8s` (chapter 10). A real example from the lab, the NodePort Service the
install script creates for notifications:

```text
ubuntu@cos-lab:~$ sudo k8s kubectl -n smo get svc smo-callbacks
NAME            TYPE       CLUSTER-IP       EXTERNAL-IP   PORT(S)          AGE
smo-callbacks   NodePort   10.152.183.221   <none>        8443:30443/TCP   24m
```

and the connector's pod an hour after the log-forwarding fix of chapter 17:

```text
ubuntu@cos-lab:~$ sudo k8s kubectl -n smo get pod kaldrivon-smo-observability-k8s-0
NAME                                READY   STATUS    RESTARTS      AGE
kaldrivon-smo-observability-k8s-0   2/2     Running   1 (44s ago)   101s
```

`2/2` means both containers (Juju's `charm` and the workload `connector`) are ready; `RESTARTS 1 (44s ago)` is the one
container restart the charm triggered on purpose; `AGE 101s` is the pod's age since the refresh created it.

## 9.4 Objects, using the connector's manifests

The files in `deployment/kubernetes/` are a complete installation without Juju.

| File | Objects | Why |
|---|---|---|
| `00-namespace.yaml` | Namespace `smo-observability` | a folder for everything below |
| `10-rbac.yaml` | ServiceAccount, Role, RoleBinding | the pod may read/update one Lease and label its own pod, nothing else |
| `20-configmap.yaml` | ConfigMap | `config.yaml` (no secrets) |
| `30-secrets.example.yaml` | Secret | the token, mounted as a file |
| `40-deployment.yaml` | Deployment | two replicas, probes, non-root security context, anti-affinity |
| `50-services.yaml` | Services | metrics (cluster-internal), callbacks (to the active pod) |
| `60-pvc.optional.yaml` | PersistentVolumeClaim | keeps `state_dir` across pod moves (optional) |
| `70-networkpolicy.example.yaml` | NetworkPolicy | example: allow only what the connector needs |

## 9.5 Pods and Deployments

A **pod** is one or more containers that share a network address. A **Deployment** keeps N identical pods running
and replaces them on upgrade (`RollingUpdate`). Pods are disposable: never rely on a pod's name or address; rely on
labels and Services.

## 9.6 Labels and selectors

Kubernetes objects find each other by **labels**, never by names. The Deployment says "my pods carry
`app.kubernetes.io/name: smo-observability`"; the Service says "send traffic to pods with that label"; the
PodDisruptionBudget says "keep at least one pod with that label running". Change a pod's labels and it silently drops
out of the Service. The connector uses that on purpose: only the leader carries `smo-observability/role=leader`, and
the callbacks Service selects on it (9.11).

## 9.7 Deployment, StatefulSet, and what Juju uses

A Deployment's pods are interchangeable and get random names (`smo-observability-7c9f...`). A **StatefulSet** gives
each pod a stable name and ordinal (`-0`, `-1`) and, optionally, its own volume. Juju runs every Kubernetes charm as a
StatefulSet, which is why the lab pod is called `kaldrivon-smo-observability-k8s-0` and why a unit number maps to a
pod name. The plain manifests in this repository use a Deployment, because without Juju the connector needs no stable
identity: the Lease decides who is active.

## 9.8 Resources: requests and limits

```yaml
resources:
  requests: {cpu: 50m, memory: 96Mi}
  limits: {cpu: 500m, memory: 256Mi}
```

A **request** is what the scheduler reserves on a node; a **limit** is the ceiling. `50m` is 50 millicores, one twentieth
of a CPU. Above its CPU limit a container is slowed down; above its memory limit it is killed (`OOMKilled` in
`describe`). The measured connector (53 MB resident, 0.3 % of a core with one SMO) sits well inside these numbers;
large PM loads are what would approach the memory limit (chapter 24, capacity).

## 9.9 Security context

```yaml
securityContext: {runAsNonRoot: true, runAsUser: 584792, seccompProfile: {type: RuntimeDefault}}
containers[].securityContext: {allowPrivilegeEscalation: false, readOnlyRootFilesystem: true,
                               capabilities: {drop: ["ALL"]}}
```

Each line removes an attack path: no root, no gaining privileges, no writing to the image, no Linux capabilities, and
the runtime's default system-call filter. The only writable places are the mounted `state` and `tmp` volumes. The
same user id (584792) is the rock's `_daemon_` user, used by the charm's Pebble layer too (chapter 13).

## 9.10 Probes

```yaml
startupProbe:   {httpGet: {path: /healthz, port: metrics}, periodSeconds: 2, failureThreshold: 30}
livenessProbe:  {httpGet: {path: /healthz, port: metrics}, periodSeconds: 10, failureThreshold: 3}
readinessProbe: {httpGet: {path: /readyz,  port: metrics}, periodSeconds: 10}
```

Startup gives the process up to 60 s to come up; liveness restarts it if it stops answering; readiness keeps it out of
Service endpoints until its first sync is done. Under Juju, Pebble checks do the same job (chapter 13).

## 9.11 Two replicas, one active: the Lease

Two pods would create two subscriptions and double every event. So the connector uses a Kubernetes **Lease** object
for leader election (`coordination/lease.py`): the pod that holds the Lease collects and subscribes; the other only
exports its uptime and waits. Updates use the Lease's `resourceVersion`, so two pods can never both win (optimistic
concurrency: the second update fails because the version changed). The leader also labels its own pod
(`smo-observability/role=leader`), and the callbacks Service selects on that label, so the SMO's notifications always
reach the active pod. Chapter 19 covers failover timing.

## 9.12 Secrets and configuration

ConfigMaps and Secrets are mounted as files. The connector reads the token file on use, so rotating the Secret does
not need a restart (the kubelet updates mounted files after a short delay). Secrets are only base64-encoded in the
API, not encrypted, unless the cluster enables encryption at rest; restrict who can read them with RBAC.

## 9.13 Deploying without Juju

```bash
kubectl apply -f deployment/kubernetes/00-namespace.yaml -f deployment/kubernetes/10-rbac.yaml
kubectl -n smo-observability create configmap smo-observability-config --from-file=config.yaml
kubectl -n smo-observability create secret generic smo-observability-token --from-file=token=./token
kubectl -n smo-observability create secret generic smo-observability-ca --from-file=ca.pem=./smo-ca.pem
kubectl apply -f deployment/kubernetes/40-deployment.yaml -f deployment/kubernetes/50-services.yaml
kubectl -n smo-observability get pods -l app.kubernetes.io/name=smo-observability -L smo-observability/role
kubectl -n smo-observability logs deploy/smo-observability | head
```

Replace `<REGISTRY>` in the Deployment with where you pushed the image. A Prometheus outside Juju finds the pods
through the `prometheus.io/scrape` annotations.

## 9.14 Reading pod states

| What you see | Means | Look at |
|---|---|---|
| `Pending` | not scheduled yet: no node with enough CPU/memory, or a volume not available | `describe pod`, Events: "Insufficient memory", "unbound PersistentVolumeClaims" |
| `ContainerCreating` for minutes | image pull or volume mount slow | Events |
| `ImagePullBackOff` / `ErrImagePull` | wrong image name, registry unreachable, no credentials | Events; the image reference |
| `CrashLoopBackOff` | the process exits again and again; Kubernetes waits longer between tries | `logs --previous` |
| `Running`, READY `0/1` | started but readiness probe fails | `describe` (probe failures), `/readyz` |
| `OOMKilled` (in `describe`, last state) | went over its memory limit | memory limit, PM series volume |
| `Terminating` for long | waiting for the grace period, or a finalizer | `terminationGracePeriodSeconds`, finalizers |

On the lab VM the most common one was `Pending` for COS pods when the VM had too little memory: COS Lite wants about
8 GB on its own.

## 9.15 Exercises

1. Delete the leader pod and watch the other take over (`kubectl get lease -w`). How long did it take?
2. Read `10-rbac.yaml`. Which verbs does the Role allow on Leases, and why not `delete`?
3. What happens to Service endpoints while `/readyz` returns 503?
4. Run `kubectl get pods -A` on the lab VM. Which namespaces map to Juju models, and which one holds Juju's controller?
5. Why does the Role allow `patch` on pods? (Hint: 9.11.)
6. A pod shows `CrashLoopBackOff`. Write the two commands you run first.

Answers: 2. `get`, `create`, `update`: a pod must never delete the Lease another pod may hold. 3. The pod is removed
from the endpoints, so the Service sends it no traffic; it keeps running. 4. `cos`, `smo` are models; `controller-lab`
holds the controller. 5. To set its own leader label. 6. `kubectl describe pod ...` (Events, last state) and
`kubectl logs ... --previous`.

## 9.16 Summary

Desired state, pods behind labels and Services, probes for health, Secrets as files, least-privilege RBAC and a Lease
for one active collector: that is all the Kubernetes the connector needs, and the manifests show each piece.
