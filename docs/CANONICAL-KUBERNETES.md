# Plain Kubernetes deployment (no Juju)

Files in `deployment/kubernetes/`, applied in order. Works on Canonical Kubernetes (`sudo k8s kubectl …`) and any
conformant cluster. Not executed in the development environment.

```bash
K="sudo k8s kubectl"
$K apply -f deployment/kubernetes/00-namespace.yaml -f deployment/kubernetes/10-rbac.yaml
$K -n smo-observability create secret generic smo-observability-token --from-file=token=./token.txt
$K -n smo-observability create secret generic smo-observability-ca --from-file=ca.pem=./smo-ca.pem
# edit the placeholders first:
$K apply -f deployment/kubernetes/20-configmap.yaml -f deployment/kubernetes/40-deployment.yaml -f deployment/kubernetes/50-services.yaml
$K -n smo-observability rollout status deploy/smo-observability
$K -n smo-observability get pods -L smo-observability/role       # one leader, one standby
```

| File | What |
|---|---|
| 00-namespace | namespace with Pod Security `restricted` |
| 10-rbac | ServiceAccount; Role: leases get/create/update, pods patch (own leader label) |
| 20-configmap | connector configuration (no secrets) |
| 30-secrets.example | shape of the token Secret; create real ones from files |
| 40-deployment | 2 replicas, anti-affinity, probes, limits 500m/256Mi, non-root, read-only root FS, PDB |
| 50-services | metrics ClusterIP; callbacks NodePort 30443 selecting the leader pod |
| 60-pvc.optional | durable `state_dir` across pod replacement (Ceph RBD storage class if available) |
| 70-networkpolicy.example | scraping from COS, callbacks from the SMO, egress to SMO, DNS and API server |

Resource sizing: requests 50m / 96Mi, limits 500m / 256Mi, from the measured lab footprint (~53 MB RSS, <1 % CPU
with one NF). Raise the memory limit for large PM volumes (series are bounded by `max_pm_series`).
