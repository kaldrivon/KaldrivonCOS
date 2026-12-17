# Security policy

This policy covers everything in this repository: the connector (`src/`), its OCI image (`containers/`), the Juju
charm `kaldrivon-smo-observability-k8s` (`charm/`), the Grafana dashboards and the Prometheus alert rules.
`charm/SECURITY.md` is the same file.

## Reporting a vulnerability

Report vulnerabilities privately through GitHub: open the repository's **Security** tab and choose
**Report a vulnerability** (GitHub private vulnerability reporting). Do not open a public issue or pull request for
a vulnerability.

Include:

- the version (charm revision and channel from `juju status`, or the image tag),
- what an attacker can do and what they need for it,
- steps to reproduce, with configuration but **without** tokens, passwords, keys or certificates' private keys.

The report and its discussion stay private until a fix is released. Fixes are published as a new charm revision
and image, with a GitHub security advisory that credits the reporter unless they ask otherwise.

## Supported versions

| Version | Supported |
|---|---|
| Latest released revision in each channel of the `latest` track on Charmhub, and the matching image | yes |
| Older revisions and images | no: refresh to the latest revision |

Fixes are made on `main` and released as new revisions; older revisions are not patched.

## Security model

The connector is read-only toward the managed network, verifies TLS on every connection, keeps credentials in Juju
secrets and never writes them to logs, metrics, status messages or action results. Details, threats and controls:
`docs/SECURITY.md`. Dependencies are pinned with hashes (`requirements.lock`, `charm/uv.lock`) and checked for known
vulnerabilities in CI on every change and weekly.
