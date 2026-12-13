# Chapter 1 — The complete solution from the beginning

**Learning objectives.** After this chapter you can explain, in your own words: what the connector does and why an
operator would want it; what MiniSMO, Kubernetes, Juju, a charm, COS and Ceph each contribute; how the pieces talk to
each other; where each piece runs; and where every kind of data ends up.

**Key terms introduced:** SMO, MnS, northbound interface, observability, metric, log, dashboard, container,
Kubernetes, pod, Juju, charm, Pebble, COS, Prometheus, Loki, Grafana, Ceph.

---

## 1.1 The problem in telecom terms

You already know the classic picture. Network functions (NFs) report alarms and performance counters to an element
or network manager. That manager shows them to operators and forwards them northbound to an OSS. In an O-RAN
network the **Service Management and Orchestration** framework (**SMO**) takes that management role for the RAN.
Kaldrivon MiniSMO is a small SMO: it talks NETCONF and VES southbound to O-DUs, O-RUs and O-CUs, and O2 to O-Clouds.

The operator also runs the *platform* under those NFs: servers, Ubuntu, Kubernetes, storage. That platform has its
own monitoring, usually a different team with different tools. When a cell's throughput drops, the RAN engineer
looks at the SMO and the cloud engineer looks at Grafana, and nobody sees both on one timeline.

The connector closes that gap. It takes fault, performance, inventory and intent information **out of the SMO
through standardized northbound interfaces** and puts it into the same observability system that already watches
the platform: the Canonical Observability Stack.

> **Customer one-liner.** "It lets your NOC see RAN alarms and KPIs next to Kubernetes and server health, in one
> Grafana, without tying you to one SMO vendor."

## 1.2 The smallest picture

```mermaid
flowchart LR
  NF[Network functions] -- NETCONF / VES --> SMO[MiniSMO]
  SMO -- 3GPP / TM Forum northbound --> C[Connector]
  C -- metrics --> P[Prometheus]
  C -- events --> L[Loki]
  P & L --> G[Grafana]
```

*Read it left to right.* NFs report to the SMO the way they always have. The connector asks the SMO for what it
knows, using standards that any SMO could implement. It turns the answers into two kinds of observability data:
**metrics** (numbers over time, like "3 major alarms" or "PRB usage 41 %") go to **Prometheus**, and **events**
(things that happened, like "alarm 17 cleared at 10:05") go to **Loki**. **Grafana** draws both.

The connector does not replace the SMO and never changes anything in the network. It is an observer.

## 1.3 What each component is, in one paragraph

**MiniSMO.** Kaldrivon's SMO. For this project the important part is its *northbound listener*: an HTTPS port where
it offers 3GPP management services (TS 28.532 Fault Supervision, Provisioning, file data reporting), TM Forum Open
APIs and others. The connector uses only those. MiniSMO runs on Windows or Linux, outside Kubernetes.

**The connector.** A Python program (package `smo_observability`) that runs continuously. It reads from the SMO on a
schedule, can also receive notifications pushed by the SMO, keeps a small in-memory picture of the current state,
and publishes that picture as metrics and events. Chapter 7 walks through its code.

**A container.** A packaged, isolated process with everything it needs (Python, libraries, the connector). Think of
it as a very light VNF image: it contains the application and its user-space dependencies, not a whole operating
system kernel. The connector's image is built from `containers/rockcraft.yaml` (Canonical's tool) or
`containers/Dockerfile`.

**Kubernetes.** The platform that runs containers across machines, restarts them when they fail and connects them on
a network. In NFV terms it plays a role similar to a VIM plus a basic VNF manager for containers, but the comparison
is loose: Kubernetes works by continuously reconciling a declared desired state, not by executing workflows.
**Canonical Kubernetes** is Canonical's Kubernetes distribution, installed as the `k8s` snap.

**A pod.** Kubernetes' unit of deployment: one or more containers that share a network address. Under Juju, each
connector unit is one pod with two containers (explained below).

**Juju.** Canonical's application orchestration tool. You tell it *what* you want ("deploy the connector, connect
it to Prometheus") and it drives Kubernetes to make it so, keeps configuration and secrets, and lets applications
exchange information automatically through **relations** (also called integrations). The closest telecom analogy
is a service orchestrator with a catalogue of pre-built lifecycle logic per application.

**A charm.** The packaged operational knowledge for one application: how to install it, configure it, upgrade it,
connect it to others. Our charm is `charm/` (name `kaldrivon-smo-observability-k8s`). The charm is code too (Python, using the
Operator Framework). It runs in its own container next to the workload.

**Pebble.** A tiny service manager inside the workload container. The charm tells Pebble "run this command, check
this health URL", and Pebble starts, stops and restarts the connector process. It also forwards the process's output
to Loki.

**COS (Canonical Observability Stack).** A set of charms that together provide Prometheus (metrics database),
Loki (log database), Grafana (dashboards) and Alertmanager (alert routing). **COS Lite** is the smaller version used in
labs and small sites.

**Ceph.** Distributed storage. It is **optional** here: the connector itself needs almost no storage. Ceph matters
when Prometheus and Loki need durable, replicated disks, or when the connector should keep its small state file
across pod moves.

## 1.4 The full picture

```mermaid
flowchart TB
  subgraph Site["Operator site / lab"]
    subgraph Win["Windows or Linux PC"]
      MS[MiniSMO 0.7.1<br/>northbound HTTPS :8770]
    end
    subgraph VM["Ubuntu machine or VM"]
      subgraph K8s["Canonical Kubernetes"]
        subgraph M1["Juju model: smo"]
          subgraph Pod["pod kaldrivon-smo-observability-k8s-0"]
            CH[charm container<br/>charm.py]
            WL[connector container<br/>Pebble → smo-observability]
          end
        end
        subgraph M2["Juju model: cos"]
          PR[Prometheus]
          LK[Loki]
          GF[Grafana]
          AM[Alertmanager]
        end
        CTRL[Juju controller]
      end
    end
  end
  WL -- "HTTPS GET (3GPP MnS, TMF639, files)" --> MS
  MS -- "HTTPS POST notifications (optional)" --> WL
  PR -- "scrape :8080/metrics" --> WL
  WL -- "Pebble log forwarding" --> LK
  CH -. "Pebble API (layer, files)" .-> WL
  CH -. "relations" .-> PR & LK & GF
  CTRL -. "drives" .-> CH
  PR --> AM
  GF --> PR & LK
```

**Legend:** solid arrows carry data; dotted arrows carry control. Boxes nested inside others run inside them.

*Below the diagram.* Everything except MiniSMO runs inside one Kubernetes cluster. Juju keeps two **models** (think
of a model as a project namespace): `smo` with the connector, `cos` with the observability stack. The Juju
**controller** is itself a pod in the cluster. The connector's pod has the charm container (control logic only) and
the workload container (the running connector). Data flows: the connector polls MiniSMO; MiniSMO may push
notifications back; Prometheus pulls metrics from the connector; Pebble pushes the connector's events to Loki;
Grafana queries Prometheus and Loki when you open a dashboard.

## 1.5 How the components talk

| From → To | Protocol | What | Who starts it |
|---|---|---|---|
| Connector → MiniSMO | HTTPS (TLS verified), bearer token | `GET` alarm list, counts, MO attributes, file list, files, inventory | Connector, on a timer |
| MiniSMO → Connector | HTTPS POST | TS 28.532 alarm notifications (only if the subscription is enabled) | MiniSMO, when something happens |
| Prometheus → Connector | HTTP GET `/metrics` | current state as text | Prometheus, every scrape interval |
| Pebble → Loki | HTTP (Loki push API) | each line the connector prints | Pebble, continuously |
| Grafana → Prometheus / Loki | HTTP (PromQL / LogQL queries) | data for panels | Grafana, when a dashboard loads or refreshes |
| Charm ↔ Juju controller | Juju API | events, config, secrets, relation data | Juju |
| Charm → Pebble | Pebble API over a local socket | files, service layer, health checks | the charm, on every event |

Notice the direction of the first two rows. Normal operation needs only the connector to reach MiniSMO. The
reverse direction (notifications) is optional: it makes alarms appear within seconds instead of within one poll
interval, but it needs MiniSMO to reach the connector over HTTPS and to trust its certificate.

## 1.6 Where things physically run and where data is stored

| Data | Lives in | Survives what |
|---|---|---|
| Alarm truth, PM files, inventory | MiniSMO's database and export folder | MiniSMO's own backups |
| Connector's current picture | connector process memory | nothing; rebuilt from MiniSMO after a restart in one poll |
| Connector's subscription record | `state_dir` file in the container (optional PVC) | container restarts (PVC: pod moves too) |
| Metrics history | Prometheus's disk (COS) | per COS retention and its storage |
| Events / logs history | Loki's disk (COS) | per COS retention and its storage |
| Dashboards | Grafana (provisioned from the charm) | re-provisioned by the relation |
| Configuration, secrets | Juju controller (config, Juju secrets); rendered into the container by the charm | controller backups |

This is the most important design consequence of the whole project: **the connector is stateless in the way that
matters**. MiniSMO holds the truth. If the connector dies, Kubernetes restarts it, it reads the alarm list again,
and its picture is correct again. Chapter 19 goes deeper.

## 1.7 Verify it yourself

With the lab from `docs/LAB-QUICKSTART.md` running:

```bash
juju status -m smo                                    # the connector unit: active, "3 interface(s) available"
juju run kaldrivon-smo-observability-k8s/0 discover-capabilities # what MiniSMO offers, as the connector sees it
juju ssh -m smo --container connector kaldrivon-smo-observability-k8s/0 \
  python3 -c "import urllib.request as u;print(u.urlopen('http://127.0.0.1:8080/metrics').read().decode()[:800])"
```

Expected: the first command shows `active`; the second lists `3gpp-fault-mns: supported`,
`3gpp-file-data-reporting-mns: supported`, `tmf639-resource-inventory: supported`; the third prints lines starting
with `smo_`. (Illustrative description; exact output depends on your MiniSMO.)

Without a lab, run the integration tests: `python3 -m pytest tests/integration -v`. They exercise the same flows
against a mock SMO built from the standards (synthetic data).

## 1.8 Common misunderstandings

- *"The connector monitors MiniSMO's health."* No. `smo_interface_up` says whether the connector could reach an
  interface. It does not say MiniSMO is healthy inside.
- *"It does full FCAPS."* No. It observes faults and performance, and reads some configuration. It never
  acknowledges, clears or configures. Accounting and security management are out of scope.
- *"If it is REST, it is standard."* No. The standard is the information model plus the interface, for example
  TS 28.532's alarm resource. A vendor's own JSON over HTTPS is not a standard interface.

## 1.9 Summary

The connector is a read-only bridge from standardized SMO northbound interfaces to the Canonical Observability Stack.
It runs as a container in Canonical Kubernetes, is managed by a Juju charm, and relies on MiniSMO (or any SMO with the
same standards) as the source of truth. Prometheus keeps the numbers, Loki the events, Grafana shows both.

## 1.10 Knowledge check

1. Which component decides when the connector process is restarted after it crashes: Kubernetes, Juju or Pebble?
2. Why can the connector lose all its memory without losing alarm information?
3. Which direction of traffic is optional, and what do you gain by enabling it?
4. Name two things the connector deliberately never does.

**Answers.** (1) Pebble restarts the process inside the container (its `alive` check and service manager);
Kubernetes replaces the whole pod if the container or node fails. Juju does not restart processes directly.
(2) Because MiniSMO holds the alarm list; one poll rebuilds the picture. (3) MiniSMO → connector notifications;
alarms appear within seconds rather than within a poll interval. (4) Acknowledge or clear alarms; change network
configuration (also: use proprietary MiniSMO APIs).
