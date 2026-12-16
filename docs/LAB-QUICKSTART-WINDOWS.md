# Lab quick start on a Windows laptop

Goal: Canonical Kubernetes, Juju, COS Lite and the connector in **one Ubuntu VM** on a Windows laptop, watching
the MiniSMO that runs on the same laptop (Windows side).

The VM runs under Multipass, which is Canonical's recommended way to run Canonical Kubernetes on Windows. WSL is
not used for this: the Kubernetes snap needs a clean machine (it can clash with Docker Desktop's WSL integration),
and networking back to Windows is more predictable from a VM.

Status: the steps follow the documentation of each tool; they have **not been run end to end** on a Windows
laptop yet. Lines marked **(verify)** are the most likely to differ. Report where something stops.

## 1. Check the laptop

Open **PowerShell** (no admin needed for these two):

```powershell
(Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory/1GB     # RAM in GB
(Get-CimInstance Win32_OperatingSystem).Caption                     # Windows edition
```

| | Minimum | Comfortable |
|---|---|---|
| RAM | 16 GB (VM gets 10 GB) | 32 GB (VM gets 16 GB) |
| CPU | 4 cores | 6+ cores |
| Free disk | 70 GB on C: | 100 GB |
| Virtualization | enabled in BIOS/UEFI (Task Manager > Performance > CPU: "Virtualization: Enabled") | |

Edition decides the hypervisor:

- **Windows Pro / Enterprise / Education:** Hyper-V (Multipass default). Continue with step 2.
- **Windows Home:** no Hyper-V; install **VirtualBox** first (virtualbox.org) and choose it during the Multipass
  install. Step 2 does not apply.

Close memory-heavy programs while the lab runs; COS Lite alone wants about 8 GB.

## 2. Turn on Hyper-V (Pro and higher only)

PowerShell **as Administrator**:

```powershell
Enable-WindowsOptionalFeature -Online -FeatureName Microsoft-Hyper-V -All
```

Restart Windows when asked. (Docker Desktop and WSL can stay installed; they use the same virtualization
platform.)

## 3. Install Multipass

1. Download the Windows installer from https://multipass.run/install and run it.
2. Pick **Hyper-V** (or **VirtualBox** on Windows Home) when asked.
3. Open a new PowerShell and check: `multipass version`

## 4. Create the VM

```powershell
multipass launch 24.04 --name cos-lab --cpus 4 --memory 10G --disk 60G
multipass info cos-lab          # note the IPv4 address: <VM_IP>
```

With 32 GB RAM, use `--cpus 6 --memory 16G --disk 80G` instead.

## 5. Let the VM reach MiniSMO

MiniSMO runs on Windows; the VM reaches it through the laptop's address on the VM network.

1. Find that address:

   ```powershell
   ipconfig
   ```

   Hyper-V: the IPv4 address of **"Ethernet adapter vEthernet (Default Switch)"**. VirtualBox: the address of
   **"VirtualBox Host-Only Network"** **(verify)**. This is `<WINDOWS_IP>`.

2. In MiniSMO, check the **northbound listener is on** (port 8770 by default) and listens on all addresses, not
   only 127.0.0.1 **(verify** in MiniSMO's northbound settings).

3. Allow it through Windows Firewall, PowerShell **as Administrator**:

   ```powershell
   New-NetFirewallRule -DisplayName "MiniSMO northbound (lab)" -Direction Inbound -Protocol TCP -LocalPort 8770 -Action Allow
   ```

4. Test from the VM:

   ```powershell
   multipass exec cos-lab -- nc -zv <WINDOWS_IP> 8770
   ```

   Expect `succeeded`. If it times out, recheck the firewall rule and the listener address.

5. **Certificate name.** MiniSMO's northbound certificate must list `<WINDOWS_IP>` (or a name for it), or the
   connector refuses the connection (by design). Step 7 shows whether it matches (`host-name-matches`). If it does
   not, add `<WINDOWS_IP>` to MiniSMO's northbound certificate addresses and let MiniSMO make a new certificate
   **(verify** where MiniSMO 0.7.2 sets them).

6. Create a **read-only API token** in MiniSMO (a SUBSCRIBE token if you want live notifications later) and keep it
   at hand. MiniSMO also shows its northbound certificate's **SHA-256 fingerprint** under **Northbound > API & Webhooks** (the
   listener line at the top; the *Access* tab in Settings shows a different certificate, the web UI's); keep that window open.

## 6. Run the installer in the VM

```powershell
multipass shell cos-lab
```

Inside the VM:

The repository is private, so copy the script into the VM from Windows (download `deployment/lab/install-lab.sh`
from GitHub first), in PowerShell:

```powershell
multipass transfer .\install-lab.sh cos-lab:/home/ubuntu/install-lab.sh
```

Then inside the VM:

```bash
bash install-lab.sh
```

(On a machine that already has Juju and Kubernetes, `bash install-lab.sh --charm-only` installs only the connector;
see `INSTALLATION.md`.)

It asks:

1. **Management system https address:** `https://<WINDOWS_IP>:8770`
2. **Read-only API token:** paste it (input is hidden)

Then it installs Canonical Kubernetes, Juju and COS Lite (20-40 minutes the first time, mostly downloads) and
deploys the connector from Charmhub.

**About Terraform.** The script installs COS Lite with **Terraform**, the way Canonical's own COS tutorial does.
Terraform is a tool that reads a short file describing what should exist (here: "COS Lite in the Juju model `cos`")
and then creates whatever is missing. It talks to Juju through the Juju Terraform provider, and the COS Lite
description itself comes from Canonical's `observability-stack` repository on GitHub. You don't need to learn it
for the lab:

- The script installs it (`sudo snap install terraform --classic`) and writes the file for you to
  `/home/ubuntu/cos/main.tf`.
- Terraform remembers what it created in `/home/ubuntu/cos/terraform.tfstate`. Leave that folder alone.
- Running the script again is safe: Terraform compares what exists with the file and adds only what is missing.
- It is used only for COS Lite. The connector is deployed with plain `juju deploy`, and with `--charm-only` Terraform
  is not used at all.
- To see what it manages: `cd ~/cos && terraform state list`. To remove COS Lite only (not the connector):
  `cd ~/cos && terraform destroy`; it asks before deleting anything.

## 7. Confirm MiniSMO's certificate

The script prints the certificate MiniSMO presents, for example:

```
  subject: commonName=MiniSMO northbound API (...)
  valid-until: ...
  host-name-matches: True
  sha256-fingerprint: C9:29:64:...
```

Compare `sha256-fingerprint` with the fingerprint in MiniSMO's API access window. **Only if they are identical**,
answer `y`. If `host-name-matches` is `False`, answer `n`, fix step 5.5, then run:

```bash
juju run kaldrivon-smo-observability-k8s/leader trust-producer-certificate
juju run kaldrivon-smo-observability-k8s/leader trust-producer-certificate fingerprint=<sha256-fingerprint>
```

## 8. Open Grafana from Windows

At the end the script prints the Grafana URL and admin password (again any time:
`juju run -m cos grafana/leader get-admin-password`). The URL uses the load balancer address the script printed (`Load balancer address: ...`), which the Windows
browser can open
directly. Dashboards > folder of the `smo` model > "Kaldrivon SMO Observability".

Check the connector at any time (inside the VM):

```bash
juju status -m smo
juju run kaldrivon-smo-observability-k8s/0 check-connectivity
```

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

## 9. Stop and start

```powershell
multipass stop cos-lab       # everything inside stops cleanly
multipass start cos-lab      # wait about 5 minutes for Kubernetes and COS to come back
```

**After a Windows restart the Hyper-V Default Switch may give out new addresses.** Then, inside the VM:

```bash
ip -4 addr show eth0                                              # new <VM_IP> and network
sudo k8s set load-balancer.cidrs=<FREE_IP>/32                       # a free address in that network, not <VM_IP>
juju config kaldrivon-smo-observability-k8s smo-url=https://<NEW_WINDOWS_IP>:8770
```

and check that MiniSMO's certificate still lists the new Windows address (step 5.5). To avoid this, run MiniSMO's
northbound listener on an address that does not change (a fixed LAN address of the laptop) **(verify)**.

## 10. Optional: live notifications and PM streaming

Polling works without this. The install script asks at the end; on a lab that is already installed run only this
step:

```bash
bash install-lab.sh --notifications
```

It asks for a MiniSMO token that may subscribe (SUBSCRIBE rights; Enter keeps the current one) and, optionally, an
OPERATE token to create the PM jobs (5-minute files and a stream to the connector; the connector never creates
jobs itself). If MiniSMO already has its Demo Network job `demo-default`, the script creates only the stream job. It sets up a lab certificate for the connector, the address `https://<VM_IP>:30443` that MiniSMO uses,
and turns on alarm notifications, notifyFileReady and PM streaming. One step is yours: MiniSMO must trust the
connector. Do one of these:

- **Import the lab CA** (keeps working when the connector's certificate is renewed). In PowerShell:

  ```powershell
  multipass transfer cos-lab:/home/ubuntu/smo-lab-ca.pem $HOME\Downloads\
  ```

  then in MiniSMO: **FCAPS > NF Security > Certificates > IMPORT CA...**, trusted for *notification receivers*.
- **Or confirm the connector in MiniSMO**, on a MiniSMO build that has it: **INTEGRATION > Northbound > API & Webhooks**,
  *Receivers waiting for your confirmation*, the line `<VM_IP>:30443`. It appears once MiniSMO first tries to send (the
  next alarm change or 5-minute period). Compare the fingerprint with the one the script printed, then **TRUST...**.
  Confirm again after the certificate is renewed.

Press Enter in the script; it waits until the subscriptions are active and says what is missing if they are not.
If MiniSMO cannot reach the VM: `Test-NetConnection <VM_IP> -Port 30443` in PowerShell.

## 11. Remove everything

```powershell
multipass delete cos-lab --purge
Remove-NetFirewallRule -DisplayName "MiniSMO northbound (lab)"
```

## When something stops

| Where | What to check |
|---|---|
| `multipass launch` fails | virtualization enabled in BIOS; Hyper-V turned on (Pro) or VirtualBox chosen (Home) |
| Script stops with an `Error:` from Terraform | run the script again (safe); if it repeats, `cd ~/cos && terraform apply -var="model=cos" -var="owner=admin"` shows the full message. Needs internet access to GitHub and the Terraform registry |
| Alarm log and other Loki panels say "No data" (labs installed before 2026-12-16) | logs cannot reach Loki over HTTPS. In the VM: `juju refresh kaldrivon-smo-observability-k8s --channel latest/edge`, then `juju offer cos.ca:send-ca-cert cos-ca` and `juju integrate kaldrivon-smo-observability-k8s:receive-ca-cert admin/cos.cos-ca`. Logs appear in Grafana Explore within a few minutes |
| Script stops at COS Lite | RAM: `free -g` in the VM; give the VM more memory (`multipass stop cos-lab; multipass set local.cos-lab.memory=16G`) |
| `multipass shell` times out after COS is deployed | the load balancer was given the VM's own address (older script). From PowerShell, right after `multipass restart cos-lab`: `multipass exec cos-lab -- sudo k8s disable load-balancer`, then set `load-balancer.cidrs=<free address>/32` and enable it again |
| `could not read the certificate` | step 5: firewall, listener address, `nc -zv` test |
| Status `certificate not trusted` | step 7 |
| Status `degraded: … unauthorized` | the token lacks read rights in MiniSMO |
| Everything else | `docs/TROUBLESHOOTING.md`; send the output of `juju run kaldrivon-smo-observability-k8s/0 diagnostic-report` |

## Sources

- Canonical Kubernetes with Multipass (Ubuntu/macOS/Windows):
  https://documentation.ubuntu.com/canonical-kubernetes/latest/snap/howto/install/multipass/
- Multipass install: https://multipass.run/install
- Linux steps behind the script: `docs/LAB-QUICKSTART.md`
