# Security model

| Area | Control | Where |
|---|---|---|
| Least privilege toward the network | Read-only HTTP guard: GET only, plus POST/DELETE of the connector's own subscription when enabled; PATCH/PUT never | `security/http.py`, unit tests |
| Transport | TLS 1.2+ with certificate and host name verification always on; customer CA or operator-confirmed pinned certificate via `ca_file`; optional mutual TLS | `security/http.py` |
| Certificate bootstrap | `fetch-certificate` / `trust-producer-certificate` read the server certificate without verifying it, send no request and no token, and trust it only after the operator confirms its SHA-256 fingerprint | `security/fetchcert.py`, charm action |
| Credentials | Bearer token read from a file (Juju secret / Kubernetes Secret), never in config, logs, dashboards or Git | charm `_reconcile`, `security/redact.py` |
| Notification callbacks | HTTPS on a separate port; 256-bit random path secret per process (TS 28.532 has no consumer credential field); constant-time compare; body size limit | `server/app.py` |
| VES receiver | Off by default; optional HTTP Basic (password from a secret file) | `server/app.py` |
| Data minimisation | Attribute allowlist for ProvMnS; no configuration trees stored; alarm text truncated in events | `adapters/threegpp/provisioning.py`, `models/alarm.py` |
| XML | defusedxml, DTDs forbidden, bounded size and bounded decompression | `collection/pm_xml.py`, `adapters/threegpp/filedata.py` |
| File locations | Not followed to hosts other than the MnSRoot host unless listed by the operator; https only | `filedata.py` |
| Logs | JSON, redaction of token-like values, PEM keys, password/secret keys | `security/redact.py` |
| Admin endpoint | `POST /admin/reconcile` loopback only, read-only toward the producer | `server/app.py` |
| Container | Non-root uid 584792, read-only root filesystem, all capabilities dropped, seccomp RuntimeDefault | `deployment/kubernetes/40-deployment.yaml`, rock `run-user` |
| Kubernetes RBAC | Leases get/create/update and pods patch in its own namespace only | `10-rbac.yaml` |
| Supply chain | Exact pins with sha256 hashes in `requirements.lock` (image) and `charm/uv.lock` (charm; packages with compiled parts as binary wheels only); CycloneDX SBOM `sbom/smo-observability.cdx.json`; charm libraries pinned to recorded upstream commits (`charm/lib/SOURCES.txt`); pip-audit of both locks in CI on every change and weekly; Dependabot pull requests for Python, charm, GitHub Actions and Dockerfile dependencies | `tools/gen_lock_hashes.py`, `tools/gen_sbom.py`, `.github/workflows/ci.yaml`, `.github/dependabot.yaml` |
| Proxy | Off by default; `use-juju-proxy` passes the model's proxy settings to the connector only, with cluster addresses always excluded; proxy values (which may hold credentials) never appear in logs, status or action results (unit test) | charm `_proxy_env` |
| Development | No live production systems; tests use synthetic fixtures and a local MiniSMO | |

Also: OAuth 2.0 client credentials with cached, auto-refreshed tokens (secret read from a file); hashes in
`requirements.lock` enforced at image build (`--require-hashes`); CycloneDX SBOM in `sbom/` checked in CI.
Not yet: image signing, SBOM of the OS layer. See ROADMAP. Report security issues privately (see `/SECURITY.md`).

Never put in logs, dashboards or source: tokens, passwords, private keys, full configuration trees, personal data
from alarm text beyond what operations needs.
