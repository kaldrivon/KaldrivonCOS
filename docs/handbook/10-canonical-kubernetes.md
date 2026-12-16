# Chapter 10 — Canonical Kubernetes

**Learning objectives.** Install a single-node Canonical Kubernetes; understand what the `k8s` snap contains and
which features the lab turns on; choose a load balancer address that does not break the node; reach a pod from
outside the cluster with a NodePort; connect Juju; inspect the cluster when something is wrong; and plan upgrades.

**Key terms:** `k8s` snap, track, risk, bootstrap, feature (network, dns, local-storage, load-balancer, ingress,
gateway, metrics-server), Cilium, L2 mode, CIDR, Service (ClusterIP, NodePort, LoadBalancer), namespace,
kubeconfig, node.

**Before you start:** an Ubuntu 24.04 machine or VM with 4 CPUs, 10 GB RAM or more and 50 GB disk (COS Lite is the
heavy part). On Windows, a Multipass VM (`docs/LAB-QUICKSTART-WINDOWS.md`). Outputs marked "lab" are copied from the
user's Windows lab in December 2026 (VM `cos-lab`, Canonical Kubernetes 1.36).

---

## 10.1 What it is

Kubernetes itself is only the orchestrator: it schedules containers and keeps them running. A working cluster also
needs a network between pods, a DNS for service names, storage for databases, a way to get traffic in from outside,
and metrics about itself. Upstream Kubernetes leaves those to you to pick and install.

Canonical Kubernetes is upstream Kubernetes plus those missing pieces, packaged as one snap called `k8s`. Each piece
is a **feature** you switch on or off with one command:

| Feature | What it gives | On by default | Used by the lab |
|---|---|---|---|
| network | pod networking (Cilium) | yes | yes |
| dns | service names like `prometheus.cos.svc` (CoreDNS) | yes | yes |
| local-storage | PersistentVolumes on the node's own disk | no | yes: Prometheus and Loki keep data |
| load-balancer | external addresses for Services of type LoadBalancer | no | yes: Traefik (Grafana's entry point) |
| ingress, gateway | HTTP routing into the cluster | no | no: COS brings Traefik |
| metrics-server | `kubectl top` | yes | not needed |

For multi-node clusters the same software is available as Juju charms (`k8s` and `k8s-worker`); this project's lab
uses the single-node snap.

## 10.2 Install and bootstrap

```bash
snap info k8s | grep classic/stable          # which tracks exist
sudo snap install k8s --classic --channel=1.36-classic/stable
sudo k8s bootstrap                           # turn this machine into a cluster node
sudo k8s status --wait-ready                 # waits until the cluster is up
sudo k8s kubectl get nodes
```

**Tracks.** Each Kubernetes minor version has its own track (`1.35-classic`, `1.36-classic`, ...) with risk levels
(`stable`, `candidate`, `beta`, `edge`). Pin a track: a snap on a pinned track only receives patch updates, never a
surprise minor upgrade.

The lab script picks the newest track automatically, and the first version of that logic taught a lesson. It took the
highest number it saw in `snap info k8s`, which in December 2026 was `1.39-classic/stable`, and the install failed.
A track can be listed before anything is published in it; `snap info` then shows `--` (nothing) or `^` (closed,
follows a lower risk) in place of a version. The script now takes the newest `classic/stable` track whose version
column holds a real version. In the user's lab that was 1.36. You can always override it:
`K8S_CHANNEL=1.35-classic/stable bash install-lab.sh`.

**Bootstrap** here means "make this machine a Kubernetes node and start the control plane". It is unrelated to
`juju bootstrap` (chapter 11), which creates Juju's controller *inside* the cluster afterwards.

## 10.3 kubectl

Canonical Kubernetes ships its own `kubectl`: `sudo k8s kubectl ...`. You do not need to install kubectl separately.
The lab script wraps it in a small function, `kc`, so that the same script also works on a machine where a normal
`kubectl` with a kubeconfig exists (the "existing cluster" mode). Commands you will use:

```bash
sudo k8s kubectl get nodes -o wide            # the node and its address
sudo k8s kubectl get pods -A                  # every pod in every namespace
sudo k8s kubectl get svc -A                   # every Service, with ClusterIP / NodePort / external IP
sudo k8s kubectl -n smo describe pod kaldrivon-smo-observability-k8s-0
sudo k8s kubectl -n smo logs kaldrivon-smo-observability-k8s-0 -c connector --tail=50
sudo k8s kubectl get events -A --sort-by=.lastTimestamp | tail -20
```

Every Juju model is a namespace with the same name. The connector lives in namespace `smo`, COS in `cos`, Juju's
controller in `controller-lab`. A Juju-managed pod has two containers: `charm` (the charm code and the Juju agent) and
the workload container, here `connector`. You rarely need kubectl with Juju, but when a pod will not start (image pull
errors, out of memory, disk full), `describe` and `events` show what Juju cannot.

## 10.4 Storage

```bash
sudo k8s enable local-storage
sudo k8s kubectl get pvc -A                   # claims made by Prometheus, Loki, Grafana
```

Local storage puts volumes on the node's own disk. That is right for a lab and wrong for production: if the node dies,
the data goes with it. Chapter 18 covers distributed storage (Ceph) for real deployments. The connector itself stores
nothing that matters; Prometheus and Loki hold the history.

## 10.5 The load balancer, and the mistake that cut off SSH

COS Lite's Traefik is a Service of type **LoadBalancer**: it wants an address reachable from outside the cluster, so
your browser on Windows can open Grafana. On a laptop or a VM there is no cloud load balancer, so Canonical
Kubernetes provides one:

```bash
sudo k8s set load-balancer.cidrs=10.97.0.240/32 load-balancer.l2-mode=true
sudo k8s enable load-balancer
```

`cidrs` is the pool of addresses it may hand out; `/32` means exactly one address. **L2 mode** makes the node answer
ARP requests for that address, so other machines on the same network send traffic for it to the node, as if it were
the node's second IP address.

The first lab run gave the load balancer the VM's own address (10.97.0.235). The install finished, Traefik took that
address, and then this happened on Windows:

- `multipass shell cos-lab` failed with "ssh connection failed: 'Timeout connecting to 10.97.0.235'".
- `Test-NetConnection 10.97.0.235 -Port 22` returned False, while the same test on port 80 returned True.

Port 80 was Traefik, now owning the address; port 22 (SSH, a normal process on the VM, not a Kubernetes Service) no
longer received its traffic. A restart brought SSH back for a few seconds until Kubernetes started again. Recovering
in place was fiddly, so the user reinstalled the VM.

The rule: **the load balancer address must be a free address on the node's network, never the node's own.** The lab
script now proposes one (six addresses below the network's broadcast address; the user's lab used `10.97.0.240`),
accepts an override with `LB_IP=...`, refuses to continue if it equals the VM address, and after COS is deployed checks that no Service holds the VM
address. If you run your own cluster, pick an address your DHCP server will never hand out.

## 10.6 Services: how traffic reaches a pod

| Type | Reachable from | Used for |
|---|---|---|
| ClusterIP | inside the cluster only | the connector's `/metrics` for Prometheus (Address in `juju status`, e.g. `10.152.183.123`) |
| NodePort | the node's address, a port from 30000-32767 | MiniSMO sending notifications to the connector |
| LoadBalancer | its own external address | Traefik, so Windows can open Grafana |

Notifications and PM streams go the other way from polling: MiniSMO, outside the cluster, opens connections *to* the
connector. The lab script creates a NodePort Service for that, port 30443 on the VM address. Real output (lab):

```text
ubuntu@cos-lab:~$ sudo k8s kubectl -n smo get svc smo-callbacks
NAME            TYPE       CLUSTER-IP       EXTERNAL-IP   PORT(S)          AGE
smo-callbacks   NodePort   10.152.183.221   <none>        8443:30443/TCP   24m
```

`8443:30443` reads "the pod's port 8443, exposed on the node's port 30443". The connector is then told its public
address with `juju config ... callback-base-url=https://<VM_IP>:30443`, and its certificate is issued for that address
(chapter 21). A NodePort is enough for a lab; production would use a LoadBalancer address or an ingress with a proper
DNS name.

## 10.7 Connecting Juju

```bash
sudo k8s kubectl config view --raw | juju add-k8s ck8s --client
juju bootstrap ck8s lab
```

`add-k8s` reads the cluster's admin kubeconfig from standard input and registers it as a Juju cloud named `ck8s`.
`--client` stores it on your machine only. `bootstrap` then creates the controller `lab` as pods in namespace
`controller-lab`. Chapter 11 continues from here.

## 10.8 Inspecting a cluster that misbehaves

A short checklist, in the order that finds most problems fastest:

1. `sudo k8s status`: is the cluster ready, which features are on?
2. `sudo k8s kubectl get nodes`: is the node `Ready`? If not, `describe node` shows pressure (memory, disk, PIDs).
3. `sudo k8s kubectl get pods -A | grep -v Running`: anything stuck in `Pending`, `CrashLoopBackOff`,
   `ImagePullBackOff`?
4. For a stuck pod: `describe pod` (the Events at the end) and `logs -c <container> --previous`.
5. `df -h /` and `free -g`: COS Lite fills small disks and wants about 8 GB of memory; `Pending` pods with
   "Insufficient memory" mean the VM is too small (`multipass set local.cos-lab.memory=16G`, VM stopped first).
6. `sudo k8s get load-balancer` and `kubectl get svc -A`: which addresses are handed out (10.5).

## 10.9 Day two: upgrades and removal

```bash
sudo snap refresh k8s --channel=1.37-classic/stable    # one minor version at a time
sudo k8s status --wait-ready
```

Kubernetes supports upgrading one minor version at a time; read the release notes of the new track first. On a lab VM
the simplest "upgrade" is often a new VM and a fresh run of the install script, which takes 20-40 minutes.

To remove everything: `sudo snap remove k8s --purge`. On Windows, deleting the VM is cleaner:
`multipass delete cos-lab; multipass purge`.

## 10.10 Windows and Linux Mint labs

Canonical recommends Multipass for running Canonical Kubernetes on Windows and macOS. Inside WSL it can work, but it
may clash with Docker Desktop's integration, and WSL's networking makes the load balancer address hard to reach from
Windows. The project's Windows guide uses a Multipass VM for those reasons. On Linux Mint (an Ubuntu derivative) the
snap installs directly, or you use Multipass in the same way.

## 10.11 Exercises

1. Run `snap info k8s` and find a track that is listed but has no stable release (`--` or `^`).
2. After `enable load-balancer`, create a test Service of type LoadBalancer
   (`kubectl create deployment web --image=nginx`, `kubectl expose deployment web --type=LoadBalancer --port=80`).
   Which address does it get? Delete both afterwards.
3. Which Service type would you choose for each: Prometheus scraping the connector; MiniSMO sending notifications;
   a browser opening Grafana? Why?
4. Why must the load balancer address never be the node's own address? Explain using the lab's symptoms.

Answers: 2. The single address from `load-balancer.cidrs`, or `<pending>` if Traefik already holds it (the pool has one
address). 3. ClusterIP; NodePort (lab) or LoadBalancer; LoadBalancer. 4. The address then belongs to the Service:
traffic for ports Kubernetes does not serve, such as SSH, no longer reaches the node.

## 10.12 Sources

- https://documentation.ubuntu.com/canonical-kubernetes/
- https://documentation.ubuntu.com/canonical-kubernetes/latest/snap/howto/install/multipass/
- `deployment/lab/install-lab.sh` (section 1), `docs/LAB-QUICKSTART-WINDOWS.md`
