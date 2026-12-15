#!/usr/bin/env bash
# Kaldrivon SMO Observability - one-command lab install.
#
# Run INSIDE a fresh Ubuntu 24.04 VM (see docs/LAB-QUICKSTART.md for creating it with Multipass):
#   bash install-lab.sh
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
#   SMO_URL, SMO_SOURCE_ID, LB_IP (free address for the load balancer), K8S_CHANNEL, JUJU_CHANNEL (default 3.6/stable), CONNECTOR_CHANNEL (default latest/edge)
set -euo pipefail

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

if [ -z "${SMO_URL:-}" ]; then
  read -rp "Management system https address (e.g. https://192.168.1.50:8770): " SMO_URL
fi
case "$SMO_URL" in https://*) ;; *) fail "the address must start with https://";; esac
SMO_SOURCE_ID=${SMO_SOURCE_ID:-smo}
if ! juju show-secret smo-credentials >/dev/null 2>&1; then
  read -rsp "Read-only API token for the management system (input hidden): " SMO_TOKEN; echo
  [ -n "$SMO_TOKEN" ] || fail "a token is needed"
fi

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

# ------------------------------------------------------------------ 6. Result
say "Checking the connection"
sleep 20
juju run "$APP/0" check-connectivity || true
juju status "$APP"
say "Grafana"
juju run -m cos grafana/leader get-admin-password || true
echo
echo "Done. Dashboards: Grafana > Dashboards > 'Kaldrivon SMO Observability'."
