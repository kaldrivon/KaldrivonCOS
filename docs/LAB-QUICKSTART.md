# Lab quick start: one Ubuntu VM on a Linux Mint laptop

On a Windows laptop, follow `LAB-QUICKSTART-WINDOWS.md` instead.

Goal: Canonical Kubernetes + Juju + COS Lite + the connector in **one VM**, watching a MiniSMO that runs outside
Kubernetes (on the Mint host, on Windows, or anywhere the VM can reach).

Status of these steps: the Canonical commands follow Canonical's current documentation (links at the end). They
were **not run** in the connector's development environment (no VM or Kubernetes there). Lines marked
**(verify)** are the ones most likely to differ on your versions. Everything that changes your machine is marked
**CHANGES HOST**.

## 1. What you need

| | Minimum (works, tight) | Comfortable |
|---|---|---|
| Laptop | 4 cores / 8 threads, 16 GB RAM, 80 GB free SSD | 6+ cores, 32 GB RAM |
| VM | 4 vCPU, 10 GB RAM, 60 GB disk | 6 vCPU, 16 GB RAM, 80 GB disk |
| Why | COS Lite alone asks for 4 CPU / 8 GB / 40 GB (Canonical's sandbox minimum). The connector adds about 60 MB RAM. | Headroom for Grafana use and the Juju controller |

Also: virtualization enabled in the BIOS (VT-x / AMD-V), and MiniSMO 0.7.1 with its **northbound listener on**
(*TOOLS > Northbound*), reachable from the VM on its port (8770 by default).

## 2. Create the VM with Multipass (on the Mint laptop)

Linux Mint blocks snapd by default. **CHANGES HOST:**

```bash
sudo rm /etc/apt/preferences.d/nosnap.pref          # Mint's snap block
sudo apt update && sudo apt install -y snapd
sudo snap install multipass
multipass launch 24.04 --name cos-lab --cpus 4 --memory 10G --disk 60G
multipass shell cos-lab                             # everything below runs INSIDE the VM unless stated
```

No snaps on your Mint? Use virt-manager instead: an Ubuntu Server 24.04 VM with the same size, bridged or NAT
networking, then continue at step 3 inside it.

Find the VM's address (you need it later): `multipass info cos-lab` on the laptop, field `IPv4`.

## Fast path: one script (inside the VM)

After step 2, everything else (steps 3-7) is one script. It asks for MiniSMO's address, a read-only API token,
and to confirm MiniSMO's certificate fingerprint; steps already done are skipped if you run it again.

```bash
git clone https://github.com/kaldrivon/KaldrivonCOS.git      # or copy deployment/lab/install-lab.sh into the VM
bash KaldrivonCOS/deployment/lab/install-lab.sh
```

The script follows the commands below; it was **not yet run end to end** on a real VM. If it stops, the step
where it stopped is described below and can be finished by hand.

## 3. Canonical Kubernetes (inside the VM)

```bash
snap info k8s | grep classic/stable                 # pick the newest <N>-classic/stable track listed
sudo snap install k8s --classic --channel=<N>-classic/stable
sudo k8s bootstrap
sudo k8s status --wait-ready
sudo k8s enable local-storage
sudo k8s set load-balancer.cidrs=<LB_IP>/32 load-balancer.l2-mode=true      # a FREE address in the VM's network, never the VM's own
sudo k8s enable load-balancer
# Using the VM's own address makes Kubernetes networking take over that address: SSH to the VM stops working.
sudo k8s kubectl get nodes                          # expect: one node, Ready
```

## 4. Juju 3.6 and a controller (inside the VM)

```bash
sudo snap install juju --channel=3.6/stable
mkdir -p ~/.local/share                             # the strictly confined juju snap needs this to exist
sudo k8s kubectl config view --raw | juju add-k8s ck8s --client
juju bootstrap ck8s lab
juju controllers                                    # expect: lab*
```

## 5. COS Lite (inside the VM)

Canonical's current tutorial deploys COS Lite with Terraform. **(verify)** the module options against the
tutorial for your COS track.

Terraform reads a short file (`main.tf`) that says what should exist, here COS Lite in the model `cos`, and asks
Juju (through the Juju Terraform provider) to create whatever is missing. It keeps a record of what it made in
`~/cos/terraform.tfstate`, so running `terraform apply` again is safe and only adds what is missing; don't delete that
file. `terraform destroy` in `~/cos` removes COS Lite again. Handbook chapter 14 explains the terms.

```bash
sudo snap install terraform --classic
juju add-model cos
mkdir -p ~/cos && cd ~/cos
cat > main.tf <<'EOF'
terraform {
  required_providers { juju = { source = "juju/juju" } }
}
variable "model" { type = string }
data "juju_model" "model" {
  name  = var.model
  owner = "admin"                      # juju provider 2.x needs name and owner together
}
module "cos-lite" {
  source       = "git::https://github.com/canonical/observability-stack//terraform/cos-lite"
  model        = { uuid = data.juju_model.model.uuid }
  risk         = "edge"          # Canonical's tutorial value; use a stable risk when your track offers one
  internal_tls = true
}
EOF
terraform init
terraform apply -var="model=cos"
juju status --relations --watch=5s                  # wait until everything is active/idle (10-20 min first time)
juju run grafana/leader get-admin-password          # prints the Grafana URL and admin password
```

Older, simpler alternative (COS track 2 bundle): `juju deploy cos-lite --trust` in the `cos` model.

Make COS endpoints usable from the connector's model:

```bash
juju offer cos.prometheus:metrics-endpoint prometheus-scrape
juju offer cos.grafana:grafana-dashboard grafana-dashboards
juju offer cos.loki:logging loki-logging
juju offer cos.ca:send-ca-cert cos-ca          # needed when COS serves HTTPS (section 8 of the Windows guide)
```

## 6. Get the connector (inside the VM)

The charm and its image are published on Charmhub, so normally there is nothing to build: step 7 deploys straight
from Charmhub. Building it yourself is only needed for unreleased changes; see "Build locally" at the end.

## 7. Deploy the connector (inside the VM)

```bash
juju add-model smo
juju deploy kaldrivon-smo-observability-k8s --channel=latest/edge --trust
SECRET=$(juju add-secret smo-credentials token=<MINISMO_READ_TOKEN>)   # prints the secret URI (secret:...)
juju grant-secret smo-credentials kaldrivon-smo-observability-k8s
juju config kaldrivon-smo-observability-k8s source-id=minismo-lab smo-url=https://<MINISMO_HOST>:8770 \
  credentials-secret=$SECRET
juju integrate kaldrivon-smo-observability-k8s admin/cos.prometheus-scrape
juju integrate kaldrivon-smo-observability-k8s admin/cos.grafana-dashboards
juju integrate kaldrivon-smo-observability-k8s admin/cos.cos-ca              # the COS CA, before Loki
juju integrate kaldrivon-smo-observability-k8s admin/cos.loki-logging
juju run kaldrivon-smo-observability-k8s/leader trust-producer-certificate
```

The last command shows MiniSMO's certificate and its SHA-256 fingerprint. Compare it with the fingerprint MiniSMO
shows (MiniSMO 0.7.2: Northbound > API & Webhooks, "Certificate SHA-256" in the listener line at the top; not the Access tab, which shows the web UI's certificate). If they are identical:

```bash
juju run kaldrivon-smo-observability-k8s/leader trust-producer-certificate fingerprint=<sha256-fingerprint>
juju status --watch=5s                              # expect: active, "N interface(s) available"
juju run kaldrivon-smo-observability-k8s/0 check-connectivity
```

`smo-url` is all the connector needs: it finds the 3GPP and TM Forum interfaces at their standard locations and
uses the ones MiniSMO offers. `<MINISMO_HOST>` must be a name or address listed in MiniSMO's certificate
(`host-name-matches` in the action output), or TLS verification fails (by design).

PM files: with 0.7.2 add `pm-allowed-file-hosts=<ADDRESS_IN_FILELOCATION>` when MiniSMO advertises its files on
another address than `<MINISMO_HOST>`; with 0.7.1 use `pm-rewrite-file-hosts` instead. After a MiniSMO upgrade that
creates a new certificate, run the trust action again.

### PM needs a measurement job in MiniSMO

MiniSMO publishes PM as files (3GPP TS 32.435, listed by the file data reporting MnS) only for a **PerfMetricJob**
(3GPP TS 28.550 / TS 28.622) that a consumer created, or for a manual export. Without one, the file list is empty
and dashboard 04 stays at "No data". The connector never creates jobs (it does not change the system it watches);
create one yourself with a MiniSMO token that may provision:

```bash
curl -sS --cacert smo-ca.pem -X PUT -H "Authorization: Bearer <PROVISIONING_TOKEN>" -H "Content-Type: application/json" \
  "https://<MINISMO_HOST>:8770/3GPPManagement/ProvMnS/v1800/SubNetwork=DEMO/PerfMetricJob=cos-lab" \
  -d '{"attributes":{"administrativeState":"UNLOCKED","jobId":"cos-lab","performanceMetrics":["*"],"granularityPeriod":300,"reportingCtrl":{"fileReportingPeriod":5}}}'
```

`SubNetwork=DEMO` covers the Demo Network NFs (use another DN to choose other NFs), `"*"` every measurement MiniSMO
collects, 300 s values in one file every 5 minutes. Files appear after the first period; the connector reads them at
its next PM interval (default 5 minutes). Remove the job with the same URL and `-X DELETE`.


Open Grafana (URL from step 5) → Dashboards → folder for the `smo` model → "Kaldrivon SMO Observability / 01 …".

## 8. Optional: live alarm notifications

The install script does all of this with `bash install-lab.sh --notifications` (see `LAB-QUICKSTART-WINDOWS.md`
section 10); the steps below are the manual equivalent.

Needs a MiniSMO token allowed to subscribe (SUBSCRIBE scope from 0.7.2: read access plus its own subscriptions;
OPERATE in 0.7.1), HTTPS on the connector, and MiniSMO trusting the connector's certificate.

```bash
juju deploy self-signed-certificates                 # lab CA
juju integrate kaldrivon-smo-observability-k8s self-signed-certificates
sudo k8s kubectl -n smo expose pod kaldrivon-smo-observability-k8s-0 --name smo-callbacks --type=NodePort --port=8443   # (verify) pod name
CB_PORT=$(sudo k8s kubectl -n smo get svc smo-callbacks -o jsonpath='{.spec.ports[0].nodePort}')
juju config kaldrivon-smo-observability-k8s fault-subscribe=true callback-base-url=https://<VM_IP>:$CB_PORT
juju run self-signed-certificates/0 get-ca-certificate   # install this CA in the trust store of the MiniSMO machine
```

The certificate the connector gets must contain the name or address in `callback-base-url`; with the lab CA the
SANs are the pod and service names, so either use a DNS name that matches or issue a certificate with the VM
address (see `JUJU-DEPLOYMENT.md`).

## 9. Stop and start the lab

```bash
multipass stop cos-lab        # on the laptop; everything inside stops cleanly
multipass start cos-lab       # wait ~5 min, then: multipass shell cos-lab; juju status -m cos
```

Delete everything: `multipass delete --purge cos-lab` (**removes all data in the VM**).

## Build locally (only for unreleased changes)

```bash
sudo snap install lxd && sudo lxd init --auto
sudo snap install rockcraft --classic && sudo snap install charmcraft --classic
git clone https://github.com/kaldrivon/KaldrivonCOS.git && cd KaldrivonCOS
(cd containers && rockcraft pack) && python3 charm/sync_assets.py && (cd charm && charmcraft pack)
sudo rockcraft.skopeo --insecure-policy copy oci-archive:containers/smo-observability_0.1.0_amd64.rock \
  docker-daemon:smo-observability:dev                 # needs Docker in the VM; or push to any registry you use
juju deploy ./charm/kaldrivon-smo-observability-k8s_amd64.charm --trust --resource connector-image=smo-observability:dev
```

## Sources

- Canonical Kubernetes, install from snap: https://documentation.ubuntu.com/canonical-kubernetes/latest/snap/howto/install/snap/
- Juju + Canonical Kubernetes cloud: https://canonical.com/juju/docs/juju-cli/latest/reference/cloud/list-of-supported-clouds/canonical-kubernetes/
- COS Lite on Canonical Kubernetes: https://canonical.com/observability/docs/latest/tutorial/cos-lite-canonical-k8s-sandbox/
