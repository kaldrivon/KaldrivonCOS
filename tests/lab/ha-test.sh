#!/usr/bin/env bash
# Active-standby (HA) test for the connector in the lab, on one machine.
#
#   bash ha-test.sh          run the test, then put the lab back to one unit, ha-mode single
#   bash ha-test.sh --keep   run the test and leave two units in HA mode
#
# What it checks, each as PASS or FAIL:
#   1. two units with ha-mode=kubernetes-lease come up active
#   2. exactly one pod is labelled leader, the other standby
#   3. only the leader collects (smo_leader 1 on one unit, 0 on the other)
#   4. the notification Service (smo-callbacks, if it exists) sends traffic to the leader only
#   5. after the leader pod is deleted, the other pod takes over within 60 s
#   6. the new leader collects: the interfaces it has read since taking over are up
#   7. the deleted pod comes back as standby
# It changes only the connector application (unit count, ha-mode) and the smo-callbacks Service selector, and
# restores both unless --keep is given. Node failure cannot be shown on one machine.
set -uo pipefail
APP=${APP:-$(juju status --format=json 2>/dev/null | grep -q '"kaldrivon-smo-observability-k8s"' && echo kaldrivon-smo-observability-k8s || echo smo-observability-k8s)}   # labs from before the rename keep the old application name
M=${SMO_MODEL:-smo}
KEEP=0; [ "${1:-}" = "--keep" ] && KEEP=1
KC=(sudo k8s kubectl -n "$M")
P=0; F=0
pass() { echo "PASS  $*"; P=$((P + 1)); }
fail() { echo "FAIL  $*"; F=$((F + 1)); }
say()  { printf '\n==> %s\n' "$*"; }

active_units() {      # number of units whose workload is active
  juju status -m "$M" "$APP" --format=json | python3 -c '
import json, sys
d = json.load(sys.stdin)["applications"]["'"$APP"'"].get("units", {})
print(sum(1 for u in d.values() if u["workload-status"]["current"] == "active"))'
}
wait_active() {       # wait_active <count> <seconds>
  local end=$((SECONDS + $2))
  while [ $SECONDS -lt $end ]; do [ "$(active_units)" -ge "$1" ] && return 0; sleep 5; done
  return 1
}
roles() {             # "<pod> <role>" per pod, role "-" when the label is missing
  "${KC[@]}" get pods -l "app.kubernetes.io/name=$APP" -o json | python3 -c '
import json, sys
for p in json.load(sys.stdin)["items"]:
    if p["metadata"].get("deletionTimestamp"):
        continue
    print(p["metadata"]["name"], p["metadata"].get("labels", {}).get("smo-observability/role", "-"))'
}
leader_pod() { roles | awk '$2 == "leader" {print $1}'; }
stat_of() {           # stat_of <unit> <metric prefix>: the action output lines for that metric
  juju run -m "$M" "$1" show-collection-statistics 2>/dev/null | grep -E "^\s*$2" || true
}
unit_of() { echo "$1" | sed -E 's/-([0-9]+)$/\/\1/'; }       # pod name -> unit name

say "Starting point"
juju status -m "$M" "$APP" | sed -n '/^App/,$p'
START_UNITS=$(juju status -m "$M" "$APP" --format=json | python3 -c 'import json,sys; print(len(json.load(sys.stdin)["applications"]["'"$APP"'"].get("units",{})))')
START_MODE=$(juju config -m "$M" "$APP" ha-mode)
HAS_SVC=0; "${KC[@]}" get svc smo-callbacks >/dev/null 2>&1 && HAS_SVC=1
echo "units: $START_UNITS, ha-mode: $START_MODE, smo-callbacks Service: $([ $HAS_SVC = 1 ] && echo yes || echo no)"

say "1. Two units in kubernetes-lease mode"
juju config -m "$M" "$APP" ha-mode=kubernetes-lease
[ "$START_UNITS" -lt 2 ] && juju scale-application -m "$M" "$APP" 2
if wait_active 2 600; then pass "two units active"; else fail "two units not active after 10 minutes"; fi
sleep 20                                            # one lease period for the roles to settle

say "2. Pod roles"
roles | sed 's/^/  /'
NL=$(roles | awk '$2 == "leader"' | wc -l); NS=$(roles | awk '$2 == "standby"' | wc -l)
if [ "$NL" = 1 ] && [ "$NS" = 1 ]; then pass "one leader, one standby"
else fail "expected one leader and one standby, got $NL leader(s), $NS standby"; fi
LEADER=$(leader_pod)

say "3. Only the leader collects"
for pod in $(roles | awk '{print $1}'); do
  v=$(stat_of "$(unit_of "$pod")" "smo_leader " | awk '{print $NF}')
  echo "  $pod: smo_leader ${v:-?}"
  if [ "$pod" = "$LEADER" ]; then [ "${v%.*}" = 1 ] && pass "$pod collects" || fail "$pod is labelled leader but smo_leader=${v:-?}"
  else [ "${v%.*}" = 0 ] && pass "$pod stands by" || fail "$pod is standby but smo_leader=${v:-?}"; fi
done

SEL_ADDED=0
if [ $HAS_SVC = 1 ]; then
  say "4. Notification Service points at the leader only"
  if ! "${KC[@]}" get svc smo-callbacks -o jsonpath='{.spec.selector}' | grep -q 'smo-observability/role'; then
    "${KC[@]}" patch svc smo-callbacks --type merge -p '{"spec":{"selector":{"smo-observability/role":"leader"}}}' >/dev/null
    SEL_ADDED=1
  fi
  sleep 3
  EP=$("${KC[@]}" get endpointslices -l kubernetes.io/service-name=smo-callbacks -o jsonpath='{.items[*].endpoints[*].targetRef.name}')
  echo "  endpoints: $EP"
  [ "$EP" = "$LEADER" ] && pass "smo-callbacks -> $LEADER only" || fail "smo-callbacks -> '$EP', expected $LEADER"
fi

say "5. Failover: deleting the leader pod $LEADER"
T0=$SECONDS
"${KC[@]}" delete pod "$LEADER" --wait=false >/dev/null
NEW=""
while [ $((SECONDS - T0)) -lt 90 ]; do
  NEW=$(leader_pod); [ -n "$NEW" ] && [ "$NEW" != "$LEADER" ] && break; NEW=""; sleep 2
done
TOOK=$((SECONDS - T0))
if [ -n "$NEW" ] && [ $TOOK -le 60 ]; then pass "$NEW took over after ${TOOK} s"
elif [ -n "$NEW" ]; then fail "$NEW took over, but only after ${TOOK} s"
else fail "no other pod became leader within 90 s"; fi

say "6. The new leader collects"
sleep 30
if [ -n "$NEW" ]; then
  UP=$(stat_of "$(unit_of "$NEW")" "smo_interface_up")
  echo "$UP" | sed 's/^/  /'
  if [ -n "$UP" ] && ! echo "$UP" | grep -q ' 0\.0$'; then pass "interfaces collected so far are up on $NEW"
  else fail "no interface up on $NEW"; fi
  if [ $HAS_SVC = 1 ]; then
    EP=$("${KC[@]}" get endpointslices -l kubernetes.io/service-name=smo-callbacks -o jsonpath='{.items[*].endpoints[*].targetRef.name}')
    [ "$EP" = "$NEW" ] && pass "smo-callbacks follows to $NEW" || fail "smo-callbacks -> '$EP', expected $NEW"
  fi
fi

say "7. The deleted pod comes back as standby"
if wait_active 2 300; then
  sleep 10
  R=$(roles | awk -v p="$LEADER" '$1 == p {print $2}')
  [ "$R" = standby ] && pass "$LEADER is back as standby" || fail "$LEADER is back with role '${R:-none}'"
else fail "$LEADER did not come back within 5 minutes"; fi
roles | sed 's/^/  /'

if [ $KEEP = 0 ]; then
  say "Restoring the lab"
  [ $SEL_ADDED = 1 ] && "${KC[@]}" patch svc smo-callbacks --type json \
      -p '[{"op":"remove","path":"/spec/selector/smo-observability~1role"}]' >/dev/null
  juju scale-application -m "$M" "$APP" "$START_UNITS"
  juju config -m "$M" "$APP" ha-mode="$START_MODE"
  wait_active "$START_UNITS" 300 && echo "  back to $START_UNITS unit(s), ha-mode $START_MODE"
fi

say "Result: $P passed, $F failed"
[ $F = 0 ]
