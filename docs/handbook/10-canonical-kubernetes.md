# Chapter 10 — Canonical Kubernetes

**Learning objectives.** Install a single-node Canonical Kubernetes; enable its built-in features; understand the
load balancer setting used by the lab; connect Juju to it; and know the day-two commands.

**Key terms:** `k8s` snap, track, bootstrap, feature (network, dns, local-storage, load-balancer, ingress, gateway,
metrics-server), L2 mode, CIDR, kubeconfig, worker node.

---

## 10.1 What it is

Canonical Kubernetes is upstream Kubernetes packaged as the `k8s` snap (and as charms for multi-node clusters
managed by Juju). It bundles the pieces a cluster normally needs from elsewhere: networking, DNS, local storage, a
load balancer, ingress and gateway, and a metrics server, each turned on with one command.

## 10.2 Install and bootstrap (single node)

```bash
snap info k8s | grep classic/stable              # pick the newest <N>-classic/stable track
sudo snap install k8s --classic --channel=<N>-classic/stable
sudo k8s bootstrap
sudo k8s status --wait-ready
sudo k8s kubectl get nodes
```

`install-lab.sh` picks the newest `classic/stable` track automatically and skips these steps when they are done.
Pin the track (`1.35-classic/stable`, for example) so a Kubernetes minor upgrade never arrives unplanned.

## 10.3 Features the lab turns on

```bash
sudo k8s enable local-storage                                     # PersistentVolumes on the node's disk
sudo k8s set load-balancer.cidrs=<LB_IP>/32 load-balancer.l2-mode=true
sudo k8s enable load-balancer                                     # Services of type LoadBalancer get <LB_IP>
```

Network and DNS are on by default. COS needs storage (Prometheus and Loki keep data on disk) and its Traefik needs a
LoadBalancer address. Give it a **free** address (or small range) in the node's network, never the node's own
address: in the first lab run, using the VM's own address made Kubernetes networking take over that address, and SSH
to the VM (port 22, not a Service port) stopped answering. In L2 mode the node answers ARP for the load balancer
address, so other machines on the same network reach it.

## 10.4 Connecting Juju

```bash
sudo k8s kubectl config view --raw | juju add-k8s ck8s --client
juju bootstrap ck8s lab
```

`add-k8s` registers the cluster as a Juju cloud using the admin kubeconfig; `bootstrap` creates the Juju controller
as pods in the cluster.

## 10.5 Day two

```bash
sudo k8s status                     # cluster and feature health
sudo k8s get                        # current feature configuration
sudo snap refresh k8s --channel=<N+1>-classic/stable     # minor upgrade, one version at a time
sudo k8s kubectl get pods -A        # everything running
```

Read the release notes of the new track before refreshing; Kubernetes supports upgrading one minor version at a
time.

## 10.6 Notes for Windows and Mint labs

Canonical recommends Multipass for running Canonical Kubernetes on Windows and macOS. Inside WSL it can work, but it
may clash with Docker Desktop's integration; the project's Windows guide uses a Multipass VM for that reason.

**Not yet captured:** real output of these commands in the lab; to be added after the first lab run.

## 10.7 Exercises

1. After `enable load-balancer`, create a test Service of type LoadBalancer and check which address it gets.
2. Which feature would you disable on a node that only runs the connector without COS?

## 10.8 Sources

- https://documentation.ubuntu.com/canonical-kubernetes/
- https://documentation.ubuntu.com/canonical-kubernetes/latest/snap/howto/install/multipass/
