#!/usr/bin/env bash
# Kaldrivon SMO Observability - one-command lab install.
#
# Run INSIDE a fresh Ubuntu 24.04 VM (see docs/LAB-QUICKSTART.md for creating it with Multipass):
#   bash install-lab.sh                   full install; asks at the end whether to turn on live notifications
#   bash install-lab.sh --notifications   only the notification step, on a lab that is already installed
#
# It installs Canonical Kubernetes, Juju and COS Lite, deploys the connector from Charmhub, connects it to COS and
# to your management system, and asks you to confirm the system's certificate fingerprint. It asks three questions:
# the system's https address, a read-only API token, and whether the certificate fingerprint is right.
# Steps that are already done are skipped, so it is safe to run again after an interruption.
#
# Status: written against the documented commands of each tool; NOT yet run end to end on a real VM. Report what
# breaks. Lab use only: single node, edge channel of the connector.
#
# Environment overrides (optional):
#   NOTIFICATIONS=y|n (skip the question), JOB_DN (where the PM jobs are created, default SubNetwork=DEMO),
#   SMO_URL, SMO_SOURCE_ID, LB_IP (free address for the load balancer), K8S_CHANNEL, JUJU_CHANNEL (default 3.6/stable), CONNECTOR_CHANNEL (default latest/edge)
set -euo pipefail
NOTIFY_ONLY=""
[ "${1:-}" = "--notifications" ] && NOTIFY_ONLY=1

APP=kaldrivon-smo-observability-k8s
JUJU_CHANNEL=${JUJU_CHANNEL:-3.6/stable}
CONNECTOR_CHANNEL=${CONNECTOR_CHANNEL:-latest/edge}
CONTROLLER=lab
CLOUD=ck8s

say()  { printf '\n\033[1m==> %s\033[0m\n' "$*"; }
fail() { printf '\n\033[31mERROR:\033[0m %s\n' "$*" >&2; exit 1; }
have() { command -v "$1" >/dev/null 2>&1; }

# ------------------------------------------------------------------ 0. checks and questions
[ "$(id -u)" -ne 0 ] || fail "run as your normal user (the script uses sudo where needed)"
. /etc/os-release
[ "${ID:-}" = ubuntu ] || fail "this script expects Ubuntu (found ${ID:-unknown})"
mem_gb=$(awk '/MemTotal/ {printf "%d", $2/1024/1024}' /proc/meminfo)
cpus=$(nproc)
[ "$mem_gb" -ge 8 ] || fail "COS Lite needs at least 8 GB RAM in the VM (found ${mem_gb} GB); 10 GB or more is better"
[ "$cpus" -ge 4 ] || echo "warning: ${cpus} CPUs; 4 or more recommended"
VM_IP=$(hostname -I | awk '{print $1}')
# The load balancer needs its OWN free address in the VM's network. Never the VM's address: Kubernetes networking
# then takes over that address and drops everything that is not a Service port, including SSH (multipass shell).
if [ -z "${LB_IP:-}" ]; then
  LB_IP=$(python3 -c 'import ipaddress,subprocess,sys
c=subprocess.run(["ip","-4","-o","addr","show","scope","global"],capture_output=True,text=True).stdout.split()
n=ipaddress.ip_interface(c[c.index("inet")+1]).network
print(n.broadcast_address-6 if n.num_addresses>8 else sys.exit(1))') || fail "set LB_IP to a free address in the VM's network"
fi
[ "$LB_IP" != "$VM_IP" ] || fail "LB_IP must not be the VM's own address"
echo "Load balancer address: $LB_IP (VM: $VM_IP). Override with LB_IP=<free address> if it is in use."

if [ -n "$NOTIFY_ONLY" ] && [ -z "${SMO_URL:-}" ]; then
  SMO_URL=$(juju config kaldrivon-smo-observability-k8s smo-url 2>/dev/null || true)
fi
if [ -z "${SMO_URL:-}" ]; then
  read -rp "Management system https address (e.g. https://192.168.1.50:8770): " SMO_URL
fi
case "$SMO_URL" in https://*) ;; *) fail "the address must start with https://";; esac
SMO_SOURCE_ID=${SMO_SOURCE_ID:-smo}
if ! juju show-secret smo-credentials >/dev/null 2>&1; then
  read -rsp "Read-only API token for the management system (input hidden): " SMO_TOKEN; echo
  [ -n "$SMO_TOKEN" ] || fail "a token is needed"
fi

if [ -z "$NOTIFY_ONLY" ]; then
# ------------------------------------------------------------------ 1. Canonical Kubernetes
if ! have k8s; then
  say "Installing Canonical Kubernetes"
  if [ -z "${K8S_CHANNEL:-}" ]; then
    # newest <N>-classic/stable track that has a release ("--" or "^" means nothing published there yet)
    K8S_CHANNEL=$(snap info k8s | awk '/^ +[0-9.]+-classic\/stable:/ && $2 != "--" && $2 != "^" {gsub(":","",$1); print $1}' | sort -V | tail -1)
    [ -n "$K8S_CHANNEL" ] || fail "could not find a k8s classic/stable channel; set K8S_CHANNEL"
  fi
  sudo snap install k8s --classic --channel="$K8S_CHANNEL"
fi
if ! sudo k8s status >/dev/null 2>&1; then
  say "Bootstrapping the Kubernetes node"
  sudo k8s bootstrap
fi
sudo k8s status --wait-ready --timeout 10m
sudo k8s enable local-storage
sudo k8s set load-balancer.cidrs="${LB_IP}/32" load-balancer.l2-mode=true
sudo k8s enable load-balancer

# ------------------------------------------------------------------ 2. Juju
if ! have juju; then
  say "Installing Juju ($JUJU_CHANNEL)"
  sudo snap install juju --channel="$JUJU_CHANNEL"
fi
if ! juju controllers --format=json 2>/dev/null | grep -q "\"$CONTROLLER\""; then
  say "Bootstrapping the Juju controller"
  sudo k8s kubectl config view --raw | juju add-k8s "$CLOUD" --client
  juju bootstrap "$CLOUD" "$CONTROLLER"
fi

# ------------------------------------------------------------------ 3. COS Lite
say "Deploying COS Lite (10-20 minutes the first time)"
have terraform || sudo snap install terraform --classic
juju models --format=json | grep -q '"short-name": *"cos"' || juju add-model cos
mkdir -p "$HOME/cos"
cat > "$HOME/cos/main.tf" <<'EOF'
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
  risk         = "edge"
  internal_tls = true
}
EOF
# terraform apply is idempotent: on a re-run it only adds what is missing
(cd "$HOME/cos" && terraform init -input=false -upgrade >/dev/null && \
  terraform apply -input=false -auto-approve -var="model=cos")
# Safety check: no Service may hold the VM's own address (that cuts off SSH to the VM).
if sudo k8s kubectl get svc -A -o jsonpath='{range .items[*]}{.status.loadBalancer.ingress[*].ip}{" "}{end}' \
     | tr ' ' '\n' | grep -qx "$VM_IP"; then
  fail "a LoadBalancer Service got the VM address $VM_IP; check: sudo k8s get load-balancer"
fi
say "Waiting for COS Lite to become active (watch progress in another shell: juju status -m cos --watch 5s)"
if ! juju wait-for model cos --timeout 40m \
     --query='forEach(units, unit => unit.workload-status == "active")'; then
  echo "warning: not every COS unit is active after 40 minutes; continuing. Check: juju status -m cos"
  juju status -m cos || true
fi
# HTTPS for Grafana and the other COS web pages: Traefik gets its certificate from the COS lab CA ("ca"). The
# module's internal_tls only covers traffic between the COS charms; the browser-facing side needs this relation.
out=$(juju integrate -m cos traefik:certificates ca:certificates 2>&1) || case "$out" in
  *"already exists"*) ;;
  *) echo "warning: HTTPS for COS not set up: $out";;
esac
juju run -m cos ca/0 get-ca-certificate --format=json 2>/dev/null | python3 -c 'import json,sys
d=json.load(sys.stdin); r=next(iter(d.values())).get("results",{})
print(r.get("ca-certificate") or r.get("ca") or "")' > "$HOME/cos-lab-ca.pem" || true
for offer in "prometheus:metrics-endpoint prometheus-scrape" "grafana:grafana-dashboard grafana-dashboards" \
             "loki:logging loki-logging"; do
  set -- $offer
  juju offers -m cos --format=json 2>/dev/null | grep -q "\"$2\"" || juju offer "cos.$1" "$2"
done

# ------------------------------------------------------------------ 4. The connector
juju models --format=json | grep -q '"short-name": *"smo"' || juju add-model smo
juju switch "$CONTROLLER:admin/smo" >/dev/null
if ! juju status --format=json | grep -q "\"$APP\""; then
  say "Deploying the connector from Charmhub ($CONNECTOR_CHANNEL)"
  juju deploy "$APP" --channel="$CONNECTOR_CHANNEL" --trust
fi
if ! juju show-secret smo-credentials >/dev/null 2>&1; then
  # the juju snap cannot read /tmp (private to each snap) or hidden files: use a plain file in $HOME
  tok=$(mktemp "$HOME/smo-token.XXXXXX"); chmod 600 "$tok"; printf '%s' "$SMO_TOKEN" > "$tok"
  juju add-secret smo-credentials "token#file=$tok" >/dev/null
  rm -f "$tok"; unset SMO_TOKEN
fi
juju grant-secret smo-credentials "$APP"
SECRET_URI=$(juju secrets --format=json | python3 -c 'import json,sys
d=json.load(sys.stdin); k=next(k for k,v in d.items() if v.get("label")=="smo-credentials" or v.get("name")=="smo-credentials")
print(k if k.startswith("secret:") else "secret:"+k)')                 # juju config wants the secret: URI form
juju config "$APP" smo-url="$SMO_URL" source-id="$SMO_SOURCE_ID" credentials-secret="$SECRET_URI"
for rel in prometheus-scrape grafana-dashboards loki-logging; do
  out=$(juju integrate "$APP" "admin/cos.$rel" 2>&1) || case "$out" in
    *"already exists"*) ;;                                              # already integrated: fine
    *) echo "warning: integrate with admin/cos.$rel failed: $out";;
  esac
done
juju wait-for application "$APP" --timeout 15m --query='status=="active" || status=="blocked"'

# ------------------------------------------------------------------ 5. Trust the system's certificate
say "Certificate of $SMO_URL"
out=$(juju run "$APP/leader" trust-producer-certificate --format=json)
fp=$(printf '%s' "$out" | python3 -c 'import json,sys
d=json.load(sys.stdin); r=next(iter(d.values())).get("results",{}); print(r.get("sha256-fingerprint",""))')
printf '%s' "$out" | python3 -c 'import json,sys
d=json.load(sys.stdin); r=next(iter(d.values())).get("results",{})
for k in ("subject","issuer","valid-until","host-name-matches","warning","sha256-fingerprint"):
    if r.get(k): print(f"  {k}: {r[k]}")'
[ -n "$fp" ] || fail "could not read the certificate; check the address and that the VM can reach it"
echo
echo "Compare the SHA-256 fingerprint above with the one your management system shows"
echo "(MiniSMO: Settings > API access). Trust it only if they are identical."
read -rp "Trust this certificate? [y/N] " ok
case "$ok" in
  y|Y|yes) juju run "$APP/leader" trust-producer-certificate fingerprint="$fp" >/dev/null && echo "trusted";;
  *) echo "not trusted; run later: juju run $APP/leader trust-producer-certificate";;
esac

fi   # end of the full install (steps 1-5)

# ------------------------------------------------------------------ 6. Live notifications (optional)
# Alarm notifications, notifyFileReady and PM streaming need: a certificate for the connector (self-signed lab CA),
# an address the management system reaches (NodePort 30443 on the VM), a token with SUBSCRIBE rights, and the
# management system trusting the lab CA (one import on its side). PM jobs are created only with an OPERATE token you
# give here; the connector itself never creates them.
NOTIFICATIONS=${NOTIFICATIONS:-}
[ -n "$NOTIFY_ONLY" ] && NOTIFICATIONS=y
if [ -z "$NOTIFICATIONS" ]; then
  read -rp "Turn on live alarm notifications and PM streaming? [Y/n] " NOTIFICATIONS
  NOTIFICATIONS=${NOTIFICATIONS:-y}
fi
case "$NOTIFICATIONS" in
y|Y|yes)
  juju switch "$CONTROLLER:admin/smo" >/dev/null
  CB_PORT=30443
  CB_URL="https://${VM_IP}:${CB_PORT}"

  say "Token with SUBSCRIBE rights"
  read -rsp "MiniSMO token that may subscribe (Enter keeps the current token): " SUB_TOKEN; echo
  if [ -n "$SUB_TOKEN" ]; then
    tok=$(mktemp "$HOME/smo-token.XXXXXX"); chmod 600 "$tok"; printf '%s' "$SUB_TOKEN" > "$tok"
    juju update-secret smo-credentials "token#file=$tok" >/dev/null
    rm -f "$tok"; unset SUB_TOKEN
  fi

  say "Certificate for the connector (lab CA)"
  juju status --format=json | grep -q '"smo-ca"' || juju deploy self-signed-certificates smo-ca
  out=$(juju integrate "$APP:certificates" smo-ca:certificates 2>&1) || case "$out" in
    *"already exists"*) ;;
    *) fail "integrate with the lab CA failed: $out";;
  esac

  say "Address the management system uses: $CB_URL"
  sudo k8s kubectl -n smo apply -f - >/dev/null <<EOF
apiVersion: v1
kind: Service
metadata:
  name: smo-callbacks
  labels: {app.kubernetes.io/managed-by: install-lab}
spec:
  type: NodePort
  selector: {app.kubernetes.io/name: $APP}
  ports:
  - {name: https, port: 8443, targetPort: 8443, nodePort: $CB_PORT}
EOF
  juju config "$APP" callback-base-url="$CB_URL" fault-subscribe=true pm-subscribe=true pm-streaming=true
  juju wait-for application smo-ca --timeout 10m --query='status=="active"' >/dev/null
  juju wait-for application "$APP" --timeout 10m --query='status=="active"' >/dev/null || true

  say "Lab CA for the management system"
  juju run smo-ca/0 get-ca-certificate --format=json | python3 -c 'import json,sys
d=json.load(sys.stdin); r=next(iter(d.values())).get("results",{})
print(r.get("ca-certificate") or r.get("ca") or "")' > "$HOME/smo-lab-ca.pem"
  grep -q "BEGIN CERTIFICATE" "$HOME/smo-lab-ca.pem" || fail "could not read the lab CA (juju run smo-ca/0 get-ca-certificate)"
  openssl x509 -in "$HOME/smo-lab-ca.pem" -noout -subject -fingerprint -sha256 | sed 's/^/  /'

  say "PM jobs on the management system (optional)"
  read -rsp "MiniSMO OPERATE token to create the PM jobs (Enter to skip): " OP_TOKEN; echo
  if [ -n "$OP_TOKEN" ]; then
    JOB_DN=${JOB_DN:-SubNetwork=DEMO}
    juju ssh --container connector "$APP/0" cat /etc/smo-observability/trusted-ca.pem > "$HOME/smo-ca.pem" 2>/dev/null || true
    CAOPT=(--cacert "$HOME/smo-ca.pem"); [ -s "$HOME/smo-ca.pem" ] || CAOPT=()
    TARGET=$(juju run "$APP/leader" show-stream-target --format=json | python3 -c 'import json,sys
d=json.load(sys.stdin); print(next(iter(d.values())).get("results",{}).get("stream-target",""))')
    for job in files stream; do
      if [ "$job" = files ]; then rc='{"fileReportingPeriod":5}'; else rc="{\"streamTarget\":\"$TARGET\"}"; fi
      code=$(curl -sS -o /tmp/job.out -w '%{http_code}' "${CAOPT[@]}" -X PUT \
        -H "Authorization: Bearer $OP_TOKEN" -H "Content-Type: application/json" \
        "$SMO_URL/3GPPManagement/ProvMnS/v1800/$JOB_DN/PerfMetricJob=cos-$job" \
        -d "{\"attributes\":{\"administrativeState\":\"UNLOCKED\",\"jobId\":\"cos-$job\",\"performanceMetrics\":[\"*\"],\"granularityPeriod\":300,\"reportingCtrl\":$rc}}" || true)
      echo "  PerfMetricJob=cos-$job under $JOB_DN: HTTP $code"
      [ "$code" = 200 ] || [ "$code" = 201 ] || sed 's/^/    /' /tmp/job.out; echo
    done
    unset OP_TOKEN; rm -f /tmp/job.out
  fi

  echo
  echo "One step on Windows (MiniSMO must trust the connector's lab certificate):"
  echo "  1. In PowerShell:  multipass transfer cos-lab:/home/ubuntu/smo-lab-ca.pem \$HOME\\Downloads\\"
  echo "  2. In MiniSMO:     FCAPS > NF Security > Certificates > IMPORT CA..., trusted for notification receivers"
  read -rp "Press Enter when the CA is imported in MiniSMO... " _
  say "Waiting for the connector's subscriptions (up to 10 minutes)"
  for _i in $(seq 1 60); do
    subs=$(juju ssh --container connector "$APP/0" /charm/bin/pebble logs -n 2000 2>/dev/null \
           | grep -o '"event":"subscription.created"[^}]*"interface":"[a-z0-9-]*"' | grep -o '"interface":"[a-z0-9-]*"' | sort -u || true)
    if printf '%s' "$subs" | grep -q fault && printf '%s' "$subs" | grep -q file-data; then
      echo "  alarm notifications: on"; echo "  notifyFileReady: on"
      echo "  PM streaming: waiting for the stream job (first values after two periods, about 10 minutes)"
      break
    fi
    sleep 10
  done
  printf '%s' "${subs:-}" | grep -q fault || {
    echo "  Subscriptions not active yet. Check: the CA import in MiniSMO, the token's SUBSCRIBE rights, and that"
    echo "  Windows reaches $CB_URL (PowerShell: Test-NetConnection $VM_IP -Port $CB_PORT)."
    echo "  The connector keeps retrying; details: juju ssh --container connector $APP/0 /charm/bin/pebble logs -n 50"; }
  ;;
*) echo "Live notifications skipped (polling only). Later: bash install-lab.sh --notifications";;
esac

# ------------------------------------------------------------------ 7. Result
say "Checking the connection"
sleep 20
juju run "$APP/0" check-connectivity || true
juju status "$APP"
say "Grafana"
juju run -m cos grafana/leader get-admin-password || true
if grep -q "BEGIN CERTIFICATE" "$HOME/cos-lab-ca.pem" 2>/dev/null; then
  echo
  echo "To open Grafana over HTTPS without a browser warning, trust the COS lab CA once on Windows (PowerShell):"
  echo "  multipass transfer cos-lab:/home/ubuntu/cos-lab-ca.pem \$HOME\\Downloads\\"
  echo "  Import-Certificate -FilePath \$HOME\\Downloads\\cos-lab-ca.pem -CertStoreLocation Cert:\\CurrentUser\\Root"
  echo "Then use the https:// address above. Remove it later in certmgr.msc (Trusted Root, issued by the lab CA)."
fi
echo
echo "Done. Dashboards: Grafana > Dashboards > 'Kaldrivon SMO Observability'."
