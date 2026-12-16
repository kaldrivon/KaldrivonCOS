# Installation

| Path | Guide |
|---|---|
| Lab: one VM with Canonical Kubernetes, Juju, COS Lite and the charm | [LAB-QUICKSTART.md](LAB-QUICKSTART.md) (`deployment/lab/install-lab.sh`) |
| Existing Juju controller and Kubernetes: only the charm | `bash deployment/lab/install-lab.sh --charm-only` (below) |
| Juju reference (relations, secrets, actions, upgrade) | [JUJU-DEPLOYMENT.md](JUJU-DEPLOYMENT.md) |
| Plain Kubernetes manifests | [CANONICAL-KUBERNETES.md](CANONICAL-KUBERNETES.md) |
| Local process, no Kubernetes (development, quick checks) | below |

## Only the charm, on an existing Juju and Kubernetes

```bash
bash deployment/lab/install-lab.sh --charm-only
```

Uses the current Juju controller (`juju switch` to choose another), creates the model `smo` if it is missing
(`SMO_MODEL`, `SMO_CLOUD` to change), deploys the charm from Charmhub, stores the token as a Juju secret, sets
`smo-url`, connects to COS through the offers the controller has (`prometheus_scrape`, `grafana_dashboard`,
`loki_push_api`, and `certificate_transfer` for the CA behind COS's HTTPS addresses; or give `COS_PROMETHEUS_OFFER`,
`COS_GRAFANA_OFFER`, `COS_LOKI_OFFER`, `COS_CA_OFFER`), and asks you to confirm the
management system's certificate. Nothing else on the cluster is installed or changed. Without any COS offers the
connector still runs; run the script again once COS is offered.

Without `--charm-only`, on a machine that already has a Juju controller, the script asks whether to use that
controller, and then also offers to deploy COS Lite if no COS offers exist.

Live notifications (`--notifications`) need a NodePort on the connector's cluster: `kubectl` must be configured for
it, and `CB_HOST` (asked when not set) is a node address the management system can reach.

## Local process

Requirements: Python 3.10+ (tested 3.13), network access to the SMO's northbound port, its CA certificate, a
read token.

```bash
git clone https://github.com/kaldrivon/KaldrivonCOS.git && cd KaldrivonCOS
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.lock && pip install --no-deps .
mkdir -p secrets && printf '%s' '<TOKEN>' > secrets/token && chmod 600 secrets/token
cp <SMO_CERT>.pem secrets/smo-ca.pem
cp deployment/examples/config.example.yaml config.yaml      # edit <SMO_HOST>
smo-observability validate --config config.yaml
smo-observability check --config config.yaml
smo-observability run --config config.yaml                 # Ctrl+C stops cleanly
curl -s localhost:8080/metrics | grep '^smo_'
```

Container (where Docker/Podman is available): `docker build -f containers/Dockerfile -t smo-observability:0.1.0 .`
then `docker run --rm -p 8080:8080 -v $PWD/config.yaml:/etc/smo-observability/config.yaml:ro -v $PWD/secrets:/secrets:ro smo-observability:0.1.0`
(set `token_file: /secrets/token`, `ca_file: /secrets/smo-ca.pem`). Not built in the development environment.
