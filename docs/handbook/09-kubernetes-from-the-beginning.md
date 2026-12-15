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

## 9.2 Objects, using the connector's manifests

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

## 9.3 Pods and Deployments

A **pod** is one or more containers that share a network address. A **Deployment** keeps N identical pods running
and replaces them on upgrade (`RollingUpdate`). Pods are disposable: never rely on a pod's name or address; rely on
labels and Services.

## 9.4 Probes

```yaml
startupProbe:   {httpGet: {path: /healthz, port: metrics}, periodSeconds: 2, failureThreshold: 30}
livenessProbe:  {httpGet: {path: /healthz, port: metrics}, periodSeconds: 10, failureThreshold: 3}
readinessProbe: {httpGet: {path: /readyz,  port: metrics}, periodSeconds: 10}
```

Startup gives the process up to 60 s to come up; liveness restarts it if it stops answering; readiness keeps it out of
Service endpoints until its first sync is done. Under Juju, Pebble checks do the same job (chapter 13).

## 9.5 Two replicas, one active: the Lease

Two pods would create two subscriptions and double every event. So the connector uses a Kubernetes **Lease** object
for leader election (`coordination/lease.py`): the pod that holds the Lease collects and subscribes; the other only
exports its uptime and waits. Updates use the Lease's `resourceVersion`, so two pods can never both win (optimistic
concurrency: the second update fails because the version changed). The leader also labels its own pod
(`smo-observability/role=leader`), and the callbacks Service selects on that label, so the SMO's notifications always
reach the active pod. Chapter 19 covers failover timing.

## 9.6 Secrets and configuration

ConfigMaps and Secrets are mounted as files. The connector reads the token file on use, so rotating the Secret does
not need a restart (the kubelet updates mounted files after a short delay). Secrets are only base64-encoded in the
API, not encrypted, unless the cluster enables encryption at rest; restrict who can read them with RBAC.

## 9.7 Deploying without Juju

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

## 9.8 Exercises

1. Delete the leader pod and watch the other take over (`kubectl get lease -w`). How long did it take?
2. Read `10-rbac.yaml`. Which verbs does the Role allow on Leases, and why not `delete`?
3. What happens to Service endpoints while `/readyz` returns 503?

## 9.9 Summary

Desired state, pods behind labels and Services, probes for health, Secrets as files, least-privilege RBAC and a Lease
for one active collector: that is all the Kubernetes the connector needs, and the manifests show each piece.
