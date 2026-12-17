#!/usr/bin/env bash
# Kaldrivon SMO Observability - install the connector, with or without a lab around it.
#
#   bash install-lab.sh                  Lab in a fresh Ubuntu 24.04 VM: Canonical Kubernetes, Juju, COS Lite and the
#                                        connector. When a Juju controller already exists, it offers to use it and
#                                        installs only what is missing.
#   bash install-lab.sh --charm-only     Only the connector, on an existing Juju controller with a Kubernetes cloud.
#                                        Connects to COS when the controller offers it (prometheus_scrape,
#                                        grafana_dashboard, loki_push_api); nothing else is installed or changed.
#   bash install-lab.sh --notifications  Only the live-notification step, on an installation that already exists.
#
# It asks for the management system's https address, an API token, and whether the certificate fingerprint is right;
# at the end whether to turn on live notifications. Steps that are done already are skipped, so a re-run is safe.
#
# Environment overrides (optional):
#   SMO_URL, SMO_SOURCE_ID, SMO_MODEL (default smo), SMO_CLOUD (cloud for a new connector model),
#   COS_MODEL (default cos), COS_PROMETHEUS_OFFER, COS_GRAFANA_OFFER, COS_LOKI_OFFER, COS_CA_OFFER (offer URLs; found
#   automatically),
#   NOTIFICATIONS=y|n, CB_HOST (address of a cluster node the management system reaches; default the VM address),
#   JOB_DN (where PM jobs are created, default SubNetwork=DEMO), LB_IP (free address for the lab load balancer),
#   K8S_CHANNEL, JUJU_CHANNEL (default 3.6/stable), CONNECTOR_CHANNEL (default latest/stable; latest/edge for the newest build)
#
# Tested end to end on a Windows laptop with a Multipass VM, including live notifications, and --charm-only on that
# lab's existing controller with a second connector.
set -euo pipefail

say()  { printf '\n\033[1m==> %s\033[0m\n' "$*"; }
fail() { printf '\n\033[31mERROR:\033[0m %s\n' "$*" >&2; exit 1; }
have() { command -v "$1" >/dev/null 2>&1; }

MODE=lab
NOTIFY_ONLY=""
DEPLOY_COS=""
for arg in "$@"; do
  case "$arg" in
    --charm-only) MODE=charm;;
    --notifications) NOTIFY_ONLY=1; MODE=charm;;
    -h|--help) awk 'NR == 1 { next } /^#/ { sub(/^# ?/, ""); print; next } { exit }' "$0"; exit 0;;
    *) fail "unknown option: $arg (see --help)";;
  esac
done

CHARM=smo-observability-k8s
OLD_CHARM=kaldrivon-smo-observability-k8s   # the charm's name until 2026-12-16; installations from before keep this application name
APP=${APP:-$CHARM}
if juju status -m "lab:${SMO_MODEL:-smo}" --format=json 2>/dev/null | grep -q "\"$OLD_CHARM\""; then APP=$OLD_CHARM; fi
JUJU_CHANNEL=${JUJU_CHANNEL:-3.6/stable}
CONNECTOR_CHANNEL=${CONNECTOR_CHANNEL:-latest/stable}
SMO_MODEL=${SMO_MODEL:-smo}
COS_MODEL=${COS_MODEL:-cos}
CONTROLLER=lab
CLOUD=ck8s
VM_IP=$(hostname -I 2>/dev/null | awk '{print $1}')

# kubectl of the cluster the connector runs on: Canonical Kubernetes on this machine, else a configured kubectl
kc() {
  if have k8s && sudo k8s kubectl version >/dev/null 2>&1; then sudo k8s kubectl "$@"
  elif have kubectl; then kubectl "$@"
  else return 127; fi
}

# ------------------------------------------------------------------ 0. what is here already
[ "$(id -u)" -ne 0 ] || fail "run as your normal user (the script uses sudo where needed)"
EXISTING=""
if have juju && juju controllers --format=json 2>/dev/null | python3 -c 'import json,sys
sys.exit(0 if json.load(sys.stdin).get("controllers") else 1)' 2>/dev/null; then
  EXISTING=$(juju switch 2>/dev/null | cut -d: -f1)
fi
if [ "$MODE" = charm ]; then
  [ -n "$EXISTING" ] || fail "--charm-only needs an existing Juju controller (juju controllers shows none)"
  CONTROLLER=$EXISTING
elif [ -n "$EXISTING" ] && [ "$EXISTING" != "$CONTROLLER" ]; then
  read -rp "Juju controller '$EXISTING' found. Use it and install only the connector (and COS if missing)? [Y/n] " use
  case "${use:-y}" in y|Y|yes) MODE=existing; CONTROLLER=$EXISTING;; esac
fi
echo "Mode: $MODE   controller: $CONTROLLER   connector model: $SMO_MODEL"

if [ "$MODE" = lab ]; then
  . /etc/os-release
  [ "${ID:-}" = ubuntu ] || fail "the lab install expects Ubuntu (found ${ID:-unknown}); use --charm-only on other systems"
  mem_gb=$(awk '/MemTotal/ {printf "%d", $2/1024/1024}' /proc/meminfo)
  cpus=$(nproc)
  [ "$mem_gb" -ge 8 ] || fail "COS Lite needs at least 8 GB RAM in the VM (found ${mem_gb} GB); 10 GB or more is better"
  [ "$cpus" -ge 4 ] || echo "warning: ${cpus} CPUs; 4 or more recommended"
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
fi

if [ -n "$NOTIFY_ONLY" ] && [ -z "${SMO_URL:-}" ]; then
  SMO_URL=$(juju config -m "$CONTROLLER:$SMO_MODEL" "$APP" smo-url 2>/dev/null || true)
fi
if [ -z "${SMO_URL:-}" ]; then
  read -rp "Management system https address (e.g. https://192.168.1.50:8770): " SMO_URL
fi
case "$SMO_URL" in https://*) ;; *) fail "the address must start with https://";; esac
# check the address before anything is deployed: a name this machine cannot resolve, or a closed port, would only
# show up minutes later as "could not read the certificate"
SMO_HOSTPORT=${SMO_URL#https://}; SMO_HOSTPORT=${SMO_HOSTPORT%%/*}
SMO_HOST=${SMO_HOSTPORT%:*}; SMO_PORT=${SMO_HOSTPORT##*:}
[ "$SMO_PORT" = "$SMO_HOSTPORT" ] && SMO_PORT=443
getent hosts "$SMO_HOST" >/dev/null ||
  fail "$SMO_HOST cannot be resolved here; use the management system's IP address or a DNS name this machine knows"
timeout 5 bash -c ": </dev/tcp/$SMO_HOST/$SMO_PORT" 2>/dev/null ||
  fail "nothing answers at $SMO_HOST:$SMO_PORT from here (firewall on the management system's machine, its listener address or port)"
SMO_SOURCE_ID=${SMO_SOURCE_ID:-smo}
if [ -z "$NOTIFY_ONLY" ] && ! juju show-secret -m "$CONTROLLER:$SMO_MODEL" smo-credentials >/dev/null 2>&1; then
  read -rsp "Read-only API token for the management system (input hidden): " SMO_TOKEN; echo
  [ -n "$SMO_TOKEN" ] || fail "a token is needed"
elif [ -z "$NOTIFY_ONLY" ]; then
  echo "The API token is already stored in this model (secret smo-credentials); it is not asked again."
  echo "Do not paste a token now. To change it later: juju update-secret -m $SMO_MODEL smo-credentials token#file=<file>"
fi

if [ -z "$NOTIFY_ONLY" ]; then
if [ "$MODE" = lab ]; then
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

fi   # end of lab-only steps (Kubernetes, Juju)

# ------------------------------------------------------------------ 3. COS
find_offer() {   # first offer URL on this controller for an interface, preferring names that contain $2
  juju find-offers --interface "$1" --format json 2>/dev/null | python3 -c 'import json,sys
d=json.load(sys.stdin) or {}; keys=sorted(d); pref=[k for k in keys if sys.argv[1] in k]
print((pref or keys or [""])[0])' "$2"
}
juju switch "$CONTROLLER" >/dev/null
if [ "$MODE" = lab ]; then
  DEPLOY_COS=1
elif [ -z "$(find_offer prometheus_scrape prometheus)" ] && [ "$MODE" = existing ]; then
  read -rp "No COS offers found on '$CONTROLLER'. Deploy COS Lite into model '$COS_MODEL' (needs ~8 GB RAM)? [y/N] " dc
  case "${dc:-n}" in y|Y|yes) DEPLOY_COS=1;; esac
fi
if [ -n "$DEPLOY_COS" ]; then
say "Deploying COS Lite (10-20 minutes the first time)"
JUJU_USER=$(juju whoami --format=json | python3 -c 'import json,sys; print(json.load(sys.stdin).get("user") or "admin")')
have terraform || sudo snap install terraform --classic
juju models --format=json | grep -q "\"short-name\": *\"$COS_MODEL\"" || juju add-model "$COS_MODEL"
mkdir -p "$HOME/cos"
cat > "$HOME/cos/main.tf" <<'EOF'
terraform {
  required_providers { juju = { source = "juju/juju" } }
}
variable "model" { type = string }
variable "owner" { type = string }
data "juju_model" "model" {
  name  = var.model
  owner = var.owner                    # juju provider 2.x needs name and owner together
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
  terraform apply -input=false -auto-approve -var="model=$COS_MODEL" -var="owner=$JUJU_USER")
# Safety check: no Service may hold the VM's own address (that cuts off SSH to the VM).
if [ "$MODE" = lab ] && kc get svc -A -o jsonpath='{range .items[*]}{.status.loadBalancer.ingress[*].ip}{" "}{end}' \
     | tr ' ' '\n' | grep -qx "$VM_IP"; then
  fail "a LoadBalancer Service got the VM address $VM_IP; check: sudo k8s get load-balancer"
fi
say "Waiting for COS Lite to become active (watch progress in another shell: juju status -m $COS_MODEL --watch 5s)"
if ! juju wait-for model "$COS_MODEL" --timeout 40m \
     --query='forEach(units, unit => unit.workload-status == "active")'; then
  echo "warning: not every COS unit is active after 40 minutes; continuing. Check: juju status -m $COS_MODEL"
  juju status -m "$COS_MODEL" || true
fi
# HTTPS for Grafana and the other COS web pages: Traefik gets its certificate from the COS lab CA ("ca"). The
# module's internal_tls only covers traffic between the COS charms; the browser-facing side needs this relation.
out=$(juju integrate -m "$COS_MODEL" traefik:certificates ca:certificates 2>&1) || case "$out" in
  *"already exists"*) ;;
  *) echo "warning: HTTPS for COS not set up: $out";;
esac
juju run -m "$COS_MODEL" ca/0 get-ca-certificate --format=json 2>/dev/null | python3 -c 'import json,sys
d=json.load(sys.stdin); r=next(iter(d.values())).get("results",{})
print(r.get("ca-certificate") or r.get("ca") or "")' > "$HOME/cos-lab-ca.pem" || true
for offer in "prometheus:metrics-endpoint prometheus-scrape" "grafana:grafana-dashboard grafana-dashboards" \
             "loki:logging loki-logging" "ca:send-ca-cert cos-ca"; do
  set -- $offer
  juju offers -m "$COS_MODEL" --format=json 2>/dev/null | grep -q "\"$2\"" || juju offer "$COS_MODEL.$1" "$2"
done
fi   # end of COS deployment
COS_PROMETHEUS_OFFER=${COS_PROMETHEUS_OFFER:-$(find_offer prometheus_scrape prometheus)}
COS_GRAFANA_OFFER=${COS_GRAFANA_OFFER:-$(find_offer grafana_dashboard grafana)}
COS_LOKI_OFFER=${COS_LOKI_OFFER:-$(find_offer loki_push_api loki)}
# the CA behind COS's HTTPS addresses: Pebble must trust it to push logs to Loki through Traefik
COS_CA_OFFER=${COS_CA_OFFER:-$(find_offer certificate_transfer cos-ca)}

# ------------------------------------------------------------------ 4. The connector
juju switch "$CONTROLLER" >/dev/null
juju models --format=json | grep -q "\"short-name\": *\"$SMO_MODEL\"" || juju add-model "$SMO_MODEL" ${SMO_CLOUD:+"$SMO_CLOUD"}
juju switch "$CONTROLLER:$SMO_MODEL" >/dev/null
if ! juju status --format=json | grep -q "\"$APP\""; then
  say "Deploying the connector from Charmhub ($CONNECTOR_CHANNEL)"
  juju deploy "$CHARM" "$APP" --channel="$CONNECTOR_CHANNEL" --trust
else
  cur=$(juju status --format=json | python3 -c 'import json,sys;print(json.load(sys.stdin)["applications"][sys.argv[1]].get("charm-name",""))' "$APP")
  if [ "$cur" = "$OLD_CHARM" ]; then
    say "Switching $APP to the renamed charm $CHARM (same charm, new name)"
    juju refresh "$APP" --switch "$CHARM" --channel="$CONNECTOR_CHANNEL" \
      || echo "warning: could not switch to $CHARM ($CHARM not on Charmhub yet?); $APP keeps running $OLD_CHARM"
  fi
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
for offer in "$COS_CA_OFFER" "$COS_PROMETHEUS_OFFER" "$COS_GRAFANA_OFFER" "$COS_LOKI_OFFER"; do   # CA before Loki
  [ -n "$offer" ] || continue
  out=$(juju integrate "$APP" "$offer" 2>&1) || case "$out" in
    *"already exists"*) ;;                                              # already integrated: fine
    *) echo "warning: integrate with $offer failed: $out";;
  esac
done
[ -n "$COS_PROMETHEUS_OFFER" ] || echo "note: no COS offers found; the connector runs, but nothing scrapes it yet.
  Offer COS endpoints (prometheus_scrape, grafana_dashboard, loki_push_api) and run this script again."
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
echo "(MiniSMO: Northbound > API & Webhooks, Certificate SHA-256). Trust it only if they are identical."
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
  juju switch "$CONTROLLER:$SMO_MODEL" >/dev/null
  CB_PORT=30443
  if [ -z "${CB_HOST:-}" ]; then
    if [ "$MODE" = lab ] || { have k8s && sudo k8s status >/dev/null 2>&1; }; then CB_HOST=$VM_IP
    else read -rp "Address of a cluster node the management system can reach (NodePort $CB_PORT): " CB_HOST; fi
  fi
  CB_URL="https://${CB_HOST}:${CB_PORT}"
  kc version >/dev/null 2>&1 || fail "kubectl for the connector's cluster is needed for the NodePort Service"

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
  # with two units in active-standby only the leader may receive notifications: select on the role label the
  # connector puts on its pod (in single mode there is no such label, so select on the application only)
  ROLE_SEL=""
  [ "$(juju config "$APP" ha-mode)" = kubernetes-lease ] && ROLE_SEL=", smo-observability/role: leader"
  kc -n "$SMO_MODEL" apply -f - >/dev/null <<EOF
apiVersion: v1
kind: Service
metadata:
  name: smo-callbacks
  labels: {app.kubernetes.io/managed-by: install-lab}
spec:
  type: NodePort
  selector: {app.kubernetes.io/name: $APP$ROLE_SEL}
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
    JOBS="files stream"
    # MiniSMO builds from 2026-12-15 make a default file job for the Demo Network (demo-default); a second one
    # would only produce the same files twice
    dcode=$(curl -sS -o /dev/null -w '%{http_code}' "${CAOPT[@]}" -H "Authorization: Bearer $OP_TOKEN" \
      "$SMO_URL/3GPPManagement/ProvMnS/v1800/$JOB_DN/PerfMetricJob=demo-default" || true)
    if [ "$dcode" = 200 ]; then
      echo "  PerfMetricJob=demo-default under $JOB_DN already makes PM files: cos-files is not needed"
      JOBS="stream"
    fi
    for job in $JOBS; do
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

  CB_FP=$(openssl s_client -connect "${CB_HOST}:${CB_PORT}" -servername "$CB_HOST" </dev/null 2>/dev/null \
    | openssl x509 -noout -fingerprint -sha256 2>/dev/null | cut -d= -f2)
  echo
  echo "One step on Windows (MiniSMO must trust the connector's lab certificate), either:"
  echo "  A. Import the lab CA (keeps working when the certificate is renewed):"
  echo "     1. In PowerShell:  multipass transfer cos-lab:/home/ubuntu/smo-lab-ca.pem \$HOME\\Downloads\\"
  echo "     2. In MiniSMO:     FCAPS > NF Security > Certificates > IMPORT CA..., trusted for notification receivers"
  echo "  B. Or, with a MiniSMO build that has it: INTEGRATION > Northbound > API & Webhooks,"
  echo "     Receivers waiting for your confirmation, ${CB_HOST}:${CB_PORT}: check the fingerprint, then TRUST..."
  echo "     It is listed once MiniSMO first tries to send (the next alarm change or 5-minute PM period)."
  echo "     Fingerprint: ${CB_FP:-(could not be read; run: openssl s_client -connect ${CB_HOST}:${CB_PORT})}"
  echo "     (confirm again after the certificate is renewed)"
  read -rp "Press Enter when MiniSMO trusts the connector... " _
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
    echo "  the management system reaches $CB_URL (Windows: Test-NetConnection $CB_HOST -Port $CB_PORT)."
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
[ -n "$DEPLOY_COS" ] && { juju run -m "$COS_MODEL" grafana/leader get-admin-password || true; }
if grep -q "BEGIN CERTIFICATE" "$HOME/cos-lab-ca.pem" 2>/dev/null; then
  echo
  echo "To open Grafana over HTTPS without a browser warning, trust the COS lab CA once on Windows (PowerShell):"
  echo "  multipass transfer cos-lab:/home/ubuntu/cos-lab-ca.pem \$HOME\\Downloads\\"
  echo "  Import-Certificate -FilePath \$HOME\\Downloads\\cos-lab-ca.pem -CertStoreLocation Cert:\\CurrentUser\\Root"
  echo "Then use the https:// address above. Remove it later in certmgr.msc (Trusted Root, issued by the lab CA)."
fi
echo
echo "Done. Dashboards: Grafana > Dashboards > 'Kaldrivon SMO Observability'."
