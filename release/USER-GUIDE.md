# Kaldrivon SMO Observability for COS — User Guide

The connector brings alarms, performance measurements and inventory from an SMO or network management system into
the Canonical Observability Stack (COS): Grafana dashboards, Prometheus alerts and Loki logs. It is a Juju charm,
`smo-observability-k8s`, published on Charmhub under the Apache 2.0 license.

## 1. What it does, and what it never does

It reads through published standards only:

| Data | Standard |
|---|---|
| Active alarms, alarm notifications | 3GPP TS 28.532 Fault Supervision MnS, or TM Forum TMF642 v4 |
| Network functions, sites and coordinates | TM Forum TMF639 v4; 3GPP TS 28.532 Provisioning MnS (TS 28.622 NRM) |
| Performance measurement files | 3GPP TS 28.532 file data reporting (TS 32.435 XML files) |
| Performance measurement streams | 3GPP TS 28.532 streaming data reporting (WebSocket) |
| Intent fulfilment (optional) | 3GPP TS 28.312 IntentReports |

It is **read-only**. It never acknowledges, clears or changes alarms, never changes configuration and never creates
measurement jobs. The only thing it writes to the management system is its own notification subscription, when you
turn notifications on, and it deletes that subscription when it stops. It always checks the management system's
TLS certificate and keeps its API token in a Juju secret.

Tested with Kaldrivon MiniSMO 0.7.2. Any management system that offers the interfaces above over HTTPS should work;
section 15 explains how to point it at one from another vendor.

## 2. What you need

**From the management system (MiniSMO):**
- its northbound API address, for example `https://192.168.1.20:8770`, reachable from where the connector runs;
- an API token: **READ** rights for polling, **SUBSCRIBE** for live notifications;
- optionally a second token with **OPERATE** rights, used once by the installer to create the measurement jobs.

**Where the connector runs, choose one:**
- **Evaluation:** an Ubuntu 24.04 machine or VM with 4 CPUs, 10 GB RAM (16 GB is more comfortable) and 60 GB disk. The
  installer adds Canonical Kubernetes, Juju and COS Lite.
- **Existing environment:** a Juju 3.6 controller with a Kubernetes cloud, and COS in the same controller.

## 3. Install on a Windows laptop (evaluation)

MiniSMO runs on Windows; the connector and COS run in an Ubuntu VM next to it. This is the tested path.

1. **Hyper-V** (Windows Pro, Enterprise, Education), PowerShell as Administrator, then restart:
   ```powershell
   Enable-WindowsOptionalFeature -Online -FeatureName Microsoft-Hyper-V -All
   ```
2. **Multipass:** install it from https://multipass.run/install and choose Hyper-V. (Windows Home has no Hyper-V;
   Multipass can use VirtualBox there instead. That combination has not been tested with this connector.)
3. **The VM:**
   ```powershell
   multipass launch 24.04 --name cos-lab --cpus 4 --memory 10G --disk 60G
   ```
4. **MiniSMO's address as the VM sees it:** in `ipconfig`, the IPv4 address of
   "Ethernet adapter vEthernet (Default Switch)". MiniSMO's API is then `https://<that address>:8770`.
5. **Let the VM in:** PowerShell as Administrator:
   ```powershell
   New-NetFirewallRule -DisplayName "MiniSMO northbound" -Direction Inbound -Protocol TCP -LocalPort 8770 -Action Allow
   ```
   Check from the VM: `multipass exec cos-lab -- nc -zv <that address> 8770` should print `succeeded`.
6. **Copy the installer in and run it** (from the folder where you unpacked this release):
   ```powershell
   multipass transfer .\install.sh cos-lab:/home/ubuntu/install.sh
   multipass shell cos-lab
   ```
   then inside the VM:
   ```bash
   bash install.sh
   ```

The installer asks for MiniSMO's address and the READ token, then takes 30 to 45 minutes the first time, mostly
downloads. Running it again is safe: it skips what is done.

## 4. Install on an Ubuntu machine (evaluation)

Copy `install.sh` to the machine and run `bash install.sh`. Steps and questions are the same as in section 3.

## 5. Install into an existing Juju and COS

```bash
bash install.sh --charm-only
```

It uses the current controller, creates the model `smo`, deploys the charm from Charmhub, stores the token as a Juju
secret and relates the connector to the COS offers it finds. Nothing else in the cluster is installed or changed.
Use another model name with `SMO_MODEL=<name>`, and another `source-id` with `SMO_SOURCE_ID=<name>` when a
second connector watches another management system. This mode was tested on an existing lab controller, not yet on
a production cluster. The manual steps below do the same thing:

```bash
juju add-model smo
juju deploy smo-observability-k8s --channel=latest/stable --trust
juju add-secret smo-credentials token#file=$HOME/token.txt          # prints secret:<id>
juju grant-secret smo-credentials smo-observability-k8s
juju config smo-observability-k8s smo-url=https://<management system>:8770 credentials-secret=secret:<id>
juju integrate smo-observability-k8s <owner>/cos.prometheus-scrape
juju integrate smo-observability-k8s <owner>/cos.grafana-dashboards
juju integrate smo-observability-k8s <owner>/cos.loki-logging
```

Find your COS offer names with `juju find-offers`. If COS serves its pages over HTTPS with its own CA, also relate
the CA, before Loki if you can, or the connector's logs cannot reach Loki. `ca` below is the CA application in the
COS model; COS Lite installed with Canonical's Terraform module calls it that:

```bash
juju offer cos.ca:send-ca-cert cos-ca
juju integrate smo-observability-k8s:receive-ca-cert <owner>/cos.cos-ca
```

Delete `token.txt` afterwards. Keep it in your home folder while you use it: the Juju snap cannot read `/tmp`.

## 6. Trust the management system's certificate

The connector does not connect until you confirm the certificate. The installer shows it:

```text
  subject: commonName=MiniSMO northbound API (...)
  valid-until: ...
  host-name-matches: True
  sha256-fingerprint: 6B:84:E9:...
```

In MiniSMO open **Northbound > API & Webhooks**: the listener line at the top ends with **Certificate SHA-256**.
Answer `y` only if the two are identical. (The fingerprint under *Settings > Access* belongs to MiniSMO's web page,
a different certificate.) Later, or by hand:

```bash
juju run smo-observability-k8s/leader trust-producer-certificate
juju run smo-observability-k8s/leader trust-producer-certificate fingerprint=<sha256-fingerprint>
```

## 7. Live notifications and performance data (optional)

At the end the installer asks **"Turn on live alarm notifications and PM streaming? [Y/n]"**. Without them the
connector polls: alarms every 60 seconds, measurement files every 5 minutes. With them, MiniSMO pushes alarm changes,
announces each new measurement file, and streams measurements over a WebSocket.

What the installer does:
1. asks for a token with **SUBSCRIBE** rights (Enter keeps the current one);
2. gives the connector a certificate from a small lab CA and opens port **30443** on the VM for MiniSMO;
3. asks you to make MiniSMO trust the connector. Do one of these:
   - **Import the lab CA** (keeps working when the certificate is renewed): copy it out of the VM with
     `multipass transfer cos-lab:/home/ubuntu/smo-lab-ca.pem $HOME\Downloads\`, then in MiniSMO
     **FCAPS > NF Security > Certificates > IMPORT CA...**, trusted for notification receivers.
   - **Or confirm the connector in MiniSMO**: **Northbound > API & Webhooks**, *Receivers waiting for your
     confirmation*, compare the fingerprint the installer printed, then **TRUST...**. It appears once MiniSMO first
     tries to send. Confirm again after the certificate is renewed.
4. optionally asks for an **OPERATE** token and creates the measurement jobs in MiniSMO (a stream to the connector,
   and a file job unless MiniSMO already has its Demo Network job). MiniSMO only produces measurements for such
   jobs. The connector itself never creates them.

To turn this on later: `bash install.sh --notifications`.

The first streamed values appear about 10 minutes after the job is created. After a restart of the connector, MiniSMO
reconnects for the next 5-minute period.

## 8. Open Grafana

The installer prints Grafana's address and admin password at the end (again later:
`juju run -m cos grafana/leader get-admin-password`). Open the address from the Windows browser.

To avoid the browser's certificate warning, trust the COS lab CA once, in PowerShell:

```powershell
multipass transfer cos-lab:/home/ubuntu/cos-lab-ca.pem $HOME\Downloads\
Import-Certificate -FilePath $HOME\Downloads\cos-lab-ca.pem -CertStoreLocation Cert:\CurrentUser\Root
```

Dashboards are under **Dashboards > Kaldrivon SMO Observability**:

| Dashboard | Shows |
|---|---|
| 01 Network Operations Overview | the network at a glance: alarms, NFs, freshness of the data |
| 02 Fault Management | active alarms by severity and NF, the alarm log |
| 03 Alarm Analysis and Trends | new and cleared alarms per hour, time to clear, most frequent problems |
| 04 RAN Performance | measurement values per cell and NF, newest period |
| 06 Network Function Inventory | every NF with type, vendor, software version, state |
| 08 Geographic Network Overview | NFs on a map (when the management system gives coordinates), coloured by alarms |
| 15 Intent-Based Service Assurance | intent fulfilment, when intents are configured |
| 19 Connector Health | the connector itself: collection, notifications, certificates |
| 20 Standards and Interface Availability | which interfaces the management system offers and whether they answer |

A panel that says "No data" means there is nothing to show, never a made-up zero. Examples: "Mean time to
acknowledge" stays empty when nobody acknowledges alarms; the map needs coordinates; measurements need a job.

## 9. Everyday checks

```bash
juju status smo-observability-k8s
juju run smo-observability-k8s/0 show-collection-statistics
juju run smo-observability-k8s/0 check-connectivity
```

| Status message | Meaning | What to do |
|---|---|---|
| active, `N interface(s) available` | working | nothing |
| active, `degraded: <interfaces>` | some interfaces fail | `check-connectivity` says why |
| active, `certificate not trusted: ...` | no certificate confirmed yet | section 6 |
| active, `certificate changed or no longer trusted: ...` | the management system presents a new certificate | check with its administrator that it is expected, then section 6 |
| blocked, `set smo-url ...` | no address configured | `juju config ... smo-url=https://...` |
| blocked, `... must start with https://` | plain HTTP is refused | use the HTTPS address |
| blocked, `credentials-secret ...` | the token secret is missing, not granted or empty | section 5, secret commands |
| waiting, `connector not answering yet` | starting | wait a minute |

`show-collection-statistics` lists, among others: `smo_interface_up` (1 per working interface), active alarms per
severity, measurement files parsed, stream connections and units received.

Other actions: `discover-capabilities` (look again at what the management system offers), `show-subscription-status`,
`show-stream-target` (the address for a streaming job), `reconcile-alarms` (re-read the full alarm list now),
`show-standards-coverage`, `diagnostic-report` (for support; contains no secrets), `forget-producer-certificate`.

## 10. Changing the token

Create the new token in MiniSMO with the same rights, then in the VM:

```bash
read -rsp "New token: " T; echo; printf '%s' "$T" > ~/newtoken && chmod 600 ~/newtoken && unset T
[ -s ~/newtoken ] && echo "length: $(wc -c < ~/newtoken)" || echo "EMPTY - paste again"
juju update-secret smo-credentials token#file=$HOME/newtoken && rm ~/newtoken
```

Run the last line only if the second printed a length (the prompt shows nothing while you paste). When
`juju status` is `active` again, revoke the old token in MiniSMO.

## 11. When the management system's certificate changes

MiniSMO issues a new certificate, for example, when its advertised address changes. The connector then stops
collecting from it (by design) and the status says *certificate changed or no longer trusted*. Confirm the new one as
in section 6.

## 12. Alerts

The connector ships these Prometheus alert rules; they appear in COS Alertmanager. Thresholds marked "example" are
starting points to tune.

| Alert | Fires when | First step |
|---|---|---|
| SmoCriticalAlarmsActive | critical network alarms active for 2 minutes | dashboard 02; handle the alarm in the management system |
| SmoAlarmStorm | more than 50 new alarms in 10 minutes (example) | dashboard 03, which NFs |
| SmoNetworkFunctionDisabled | an NF reports operational state disabled for 5 minutes | check the NF in the management system |
| SmoIntentNotFulfilled | an intent report says not fulfilled for 15 minutes | dashboard 15 |
| SmoPerformanceDataMissing | no new measurement period for an NF for 1 hour (example) | is the measurement job still there |
| SmoHighPrbUtilisation | PRB usage above 85 % for 30 minutes (example) | dashboard 04 |
| SmoInterfaceUnavailable | an interface fails for 5 minutes | `check-connectivity`: network, certificate or token |
| SmoAuthenticationFailing | the management system rejects the token | section 10 |
| SmoAlarmDataStale | alarms not refreshed for too long | `check-connectivity` |
| SmoSubscriptionMissing | notifications on but no subscription for 10 minutes | `show-subscription-status`; token SUBSCRIBE rights; MiniSMO trusting the connector |
| SmoNotificationsRejected | notifications arrive but are rejected | `show-subscription-status` |
| SmoNoLeader | no connector unit is collecting | `juju status` |
| SmoCertificateExpiringSoon | the connector's own certificate expires soon | the certificate provider (for example the lab CA) |
| SmoCollectionSlow | collecting takes long | network to the management system; its load |
| SmoPmSeriesLimitReached | more measurement series than the limit | raise `max-pm-series` or set `measurement-allowlist` |

## 13. Common problems

| Symptom | Cause and fix |
|---|---|
| `could not read the certificate` during install | the VM cannot reach MiniSMO: firewall rule, address, `nc -zv` test (section 3) |
| `host-name-matches: False` | the address you gave is not in MiniSMO's certificate; use the address MiniSMO's certificate lists |
| Measurement dashboards empty | no measurement job in MiniSMO (section 7, step 4), or wait two 5-minute periods |
| Log panels ("alarm log", "most frequent problems") empty, other panels fine | logs cannot reach Loki over HTTPS; relate the COS CA (section 5, `receive-ca-cert`) |
| Map shows no NFs | the management system gives no coordinates for them |
| `unreachable` on every interface, and the management system is reached through a web proxy | the connector connects directly by default. To use the proxy set for the Juju model (`juju model-config juju-https-proxy=...`), run `juju config smo-observability-k8s use-juju-proxy=true`; put the management system's address in `juju-no-proxy` if it must be reached directly |
| `multipass shell` times out after install | the VM is short of memory or stopped: `multipass restart cos-lab`; give it more memory (`multipass stop cos-lab; multipass set local.cos-lab.memory=16G`) |
| Status `blocked` after changing the token | the new token was empty or lacks rights (section 10) |
| `rate_limited` (HTTP 429) on every interface | the management system limits requests. MiniSMO also refuses a whole machine for a minute after repeated wrong tokens from it, which hits every connector on that machine: check that each connector's token is valid. The connector retries by itself |

For support, send the output of `juju status -m smo` and
`juju run smo-observability-k8s/0 diagnostic-report`. Neither contains secrets.

## Installed before 16 December 2026?

The charm then had the name `kaldrivon-smo-observability-k8s`; it is now `smo-observability-k8s` (same charm). To
move to it without reinstalling:

```bash
juju refresh kaldrivon-smo-observability-k8s --switch smo-observability-k8s --channel=latest/stable
```

Your connector keeps its name `kaldrivon-smo-observability-k8s`: use that name instead of `smo-observability-k8s` in
the commands of this guide. Running `install.sh` again does the switch for you.

## 14. Removing it

```bash
juju destroy-model smo --no-prompt --destroy-storage       # the connector
juju destroy-model cos --no-prompt --destroy-storage       # COS, if the installer added it
```

On Windows, removing the VM removes everything: `multipass delete cos-lab --purge`. Measurement jobs you created in
MiniSMO stay there until you delete them; the connector's own subscriptions are removed when it stops.

## 15. Using it with another management system

The connector has nothing built in for a particular vendor. It talks to the standard interfaces in section 1, so a
management system from another vendor works if it offers them. It has been tested with MiniSMO only; with any other
system, treat the first installation as a test.

**When nothing special is needed.** If the system offers the 3GPP interfaces under `/3GPPManagement` and the TM Forum
APIs under `/tmf-api/...` on one HTTPS address, and accepts a bearer token, the installation is the same as for
MiniSMO: its address and a token. The connector finds out by itself which interfaces answer, and uses the others
when one is missing.

**Questions for the vendor, and the setting for each answer:**

| Ask | If the answer differs from the default | Setting |
|---|---|---|
| Which northbound interfaces does it offer: 3GPP TS 28.532 Fault Supervision, Provisioning, file data reporting, streaming; TM Forum TMF642 and TMF639; ONAP VES? | at least one alarm interface is needed (3GPP Fault Supervision or TMF642) | `fault-interface` to force one |
| What is the 3GPP MnSRoot (base address) and version? | another path than `/3GPPManagement`, or not `v1800` | `mns-root`, `mns-version`, `fault-mns-name` |
| Where are the TM Forum APIs? | another path or host | `tmf642-base`, `tmf639-base` |
| How does an API client log in? | OAuth 2.0 client credentials instead of a fixed token | `oauth2-token-url`, `oauth2-client-id` (and `oauth2-scope`, `oauth2-auth-method`); the secret's key is then `client-secret` instead of `token` |
| Who signs its HTTPS certificate? | a company CA | `trusted-ca` with that CA, instead of confirming the certificate itself |
| Is there an inventory API (TMF639)? | no: only the 3GPP Provisioning MnS | `inventory-container-dns` with the SubNetwork or MeContext DNs to list |
| Where are measurement files downloaded from? | another host than the API address, or an address that does not match its certificate | `pm-allowed-file-hosts`, `pm-rewrite-file-hosts` |
| Can it send notifications to a subscriber, and to which address? | yes, and it can reach the connector | `callback-base-url`, `fault-subscribe`, `pm-subscribe`, `pm-streaming` (section 7) |
| Does it forward events as ONAP VES instead? | yes | `ves-enabled`, `ves-user`, and the key `ves-password` in the secret |

Set them with `juju config smo-observability-k8s <setting>=<value>`. For example, a system with its MnS
under another path that uses OAuth:

```bash
juju add-secret smo2-credentials client-secret#file=$HOME/client-secret.txt
juju grant-secret smo2-credentials smo-observability-k8s
juju config smo-observability-k8s source-id=nms-east \
  mns-root=https://nms.example:443/oss/3GPPManagement \
  oauth2-token-url=https://nms.example:443/oauth/token oauth2-client-id=cos-connector \
  credentials-secret=secret:<id>
```

Then check what the connector found:

```bash
juju run smo-observability-k8s/0 discover-capabilities
juju run smo-observability-k8s/0 check-connectivity
```

Each interface shows `supported`, `not_offered`, `not_configured` (turned off in the connector), `unauthorized` (the
account lacks rights), `tls_error` (certificate), `unreachable`, `rate_limited` or `unavailable` (the system is
busy; the connector tries again every minute), or `invalid` (it answers, but not in the standard format; send the
output to the vendor and to us). Dashboard 20 shows the same.

**What it cannot do:**
- Fetch measurement files over SFTP or FTP; only HTTPS downloads are supported.
- Log in with anything other than a bearer token or OAuth 2.0 client credentials (for example client certificates or
  vendor-specific headers).
- Read vendor-specific (non-standard) APIs. That's deliberate: the connector stays the same for every vendor.
- Create measurement jobs. The operator of the management system sets them up there.

**Measurements** keep the names the system reports, standard (3GPP TS 28.552) or the vendor's own. Dashboard 04
offers whatever names arrive in its measurement selector. To keep only some of them, use `measurement-allowlist`.

**Several management systems** need one connector each, in their own models, with a different `source-id` each. The
dashboards' **Source** selector then switches between them.

