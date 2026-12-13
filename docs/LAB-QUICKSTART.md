# Lab quick start: one Ubuntu VM on a Linux Mint laptop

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

## 3. Canonical Kubernetes (inside the VM)

```bash
snap info k8s | grep classic/stable                 # pick the newest <N>-classic/stable track listed
sudo snap install k8s --classic --channel=<N>-classic/stable
sudo k8s bootstrap
sudo k8s status --wait-ready
sudo k8s enable local-storage
sudo k8s set load-balancer.cidrs=<VM_IP>/32 load-balancer.l2-mode=true      # (verify) one address: the VM's
sudo k8s enable load-balancer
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

```bash
sudo snap install terraform --classic
juju add-model cos
mkdir -p ~/cos && cd ~/cos
cat > main.tf <<'EOF'
terraform {
  required_providers { juju = { source = "juju/juju" } }
}
variable "model" { type = string }
data "juju_model" "model" { name = var.model }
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
```

## 6. Build the connector image and charm (inside the VM)

```bash
sudo snap install lxd && sudo lxd init --auto       # build environment for rockcraft and charmcraft
sudo snap install rockcraft --classic
sudo snap install charmcraft --classic
git clone https://github.com/kaldrivon/KaldrivonCOS.git && cd KaldrivonCOS
(cd containers && rockcraft pack)                   # -> containers/smo-observability_0.1.0_amd64.rock
python3 charm/sync_assets.py
(cd charm && charmcraft pack)                       # -> charm/smo-observability-k8s_amd64.charm
```

The private repository needs a GitHub login for `git clone` (or copy the folder into the VM with
`multipass transfer`).

Put the rock into a registry the cluster can pull from. Simplest for one VM: a local registry. **(verify)** the
containerd path for your Canonical K8s version.

```bash
sudo k8s kubectl run registry --image=registry:2 --port=5000 -n default
sudo k8s kubectl expose pod registry --type=NodePort --port=5000 --name=registry -n default
REG_PORT=$(sudo k8s kubectl get svc registry -n default -o jsonpath='{.spec.ports[0].nodePort}')
sudo rockcraft.skopeo --insecure-policy copy --dest-tls-verify=false \
  oci-archive:containers/smo-observability_0.1.0_amd64.rock docker://localhost:$REG_PORT/smo-observability:0.1.0
# let containerd pull from the plain-HTTP local registry  (verify path)
sudo mkdir -p /var/snap/k8s/common/etc/containerd/hosts.d/localhost:$REG_PORT
printf 'server = "http://localhost:%s"\n[host."http://localhost:%s"]\n  capabilities = ["pull", "resolve"]\n' \
  $REG_PORT $REG_PORT | sudo tee /var/snap/k8s/common/etc/containerd/hosts.d/localhost:$REG_PORT/hosts.toml
```

## 7. Deploy the connector (inside the VM)

```bash
juju add-model smo
juju deploy ./charm/smo-observability-k8s_amd64.charm smo-observability-k8s \
  --resource connector-image=localhost:$REG_PORT/smo-observability:0.1.0
SECRET=$(juju add-secret smo-credentials token=<MINISMO_READ_TOKEN>)   # prints the secret URI (secret:...)
juju grant-secret smo-credentials smo-observability-k8s
juju config smo-observability-k8s \
  source-id=minismo-lab \
  mns-root=https://<MINISMO_HOST>:8770/3GPPManagement \
  tmf639-base=https://<MINISMO_HOST>:8770/tmf-api/resourceInventoryManagement/v4 \
  credentials-secret=$SECRET \
  trusted-ca="$(cat minismo-northbound.crt)" \
  pm-rewrite-file-hosts=<ADDRESS_MINISMO_PUTS_IN_FILELOCATION>
juju integrate smo-observability-k8s admin/cos.prometheus-scrape
juju integrate smo-observability-k8s admin/cos.grafana-dashboards
juju integrate smo-observability-k8s admin/cos.loki-logging
juju status --watch=5s                              # expect: active, "3 interface(s) available"
juju run smo-observability-k8s/0 check-connectivity
```

`minismo-northbound.crt` is MiniSMO's northbound certificate (self-signed by default). Copy it from the MiniSMO
machine: from 0.7.2 it is `certs/northbound.crt` in MiniSMO's data folder (its fingerprint shows under API access);
in 0.7.1 the northbound listener used `certs/ves-collector.crt`. After upgrading MiniSMO from 0.7.1 to 0.7.2, give
the connector the new certificate once (`juju config smo-observability-k8s trusted-ca="$(cat northbound.crt)"`).

With 0.7.2 use `pm-allowed-file-hosts=<ADDRESS_IN_FILELOCATION>` instead of `pm-rewrite-file-hosts`: the new
certificate covers the address MiniSMO advertises.
`<MINISMO_HOST>` must be a name or address inside that certificate, or TLS verification fails (by design).

Open Grafana (URL from step 5) → Dashboards → folder for the `smo` model → "Kaldrivon SMO Observability / 01 …".

## 8. Optional: live alarm notifications

Needs a MiniSMO token allowed to subscribe (SUBSCRIBE scope from 0.7.2: read access plus its own subscriptions;
OPERATE in 0.7.1), HTTPS on the connector, and MiniSMO trusting the connector's certificate.

```bash
juju deploy self-signed-certificates                 # lab CA
juju integrate smo-observability-k8s self-signed-certificates
sudo k8s kubectl -n smo expose pod smo-observability-k8s-0 --name smo-callbacks --type=NodePort --port=8443   # (verify) pod name
CB_PORT=$(sudo k8s kubectl -n smo get svc smo-callbacks -o jsonpath='{.spec.ports[0].nodePort}')
juju config smo-observability-k8s fault-subscribe=true callback-base-url=https://<VM_IP>:$CB_PORT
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

## Sources

- Canonical Kubernetes, install from snap: https://documentation.ubuntu.com/canonical-kubernetes/latest/snap/howto/install/snap/
- Juju + Canonical Kubernetes cloud: https://canonical.com/juju/docs/juju-cli/latest/reference/cloud/list-of-supported-clouds/canonical-kubernetes/
- COS Lite on Canonical Kubernetes: https://canonical.com/observability/docs/latest/tutorial/cos-lite-canonical-k8s-sandbox/
