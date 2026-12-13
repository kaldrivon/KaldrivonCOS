# Installation

| Path | Guide |
|---|---|
| Lab: one VM with Canonical Kubernetes, Juju, COS Lite and the charm | [LAB-QUICKSTART.md](LAB-QUICKSTART.md) |
| Juju reference (relations, secrets, actions, upgrade) | [JUJU-DEPLOYMENT.md](JUJU-DEPLOYMENT.md) |
| Plain Kubernetes manifests | [CANONICAL-KUBERNETES.md](CANONICAL-KUBERNETES.md) |
| Local process, no Kubernetes (development, quick checks) | below |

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
