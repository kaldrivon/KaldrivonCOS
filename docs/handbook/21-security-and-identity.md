# Chapter 21 — Security and identity

**Learning objectives.** Explain the connector's threat model; describe how it authenticates to a management
system (bearer token, OAuth 2.0 client credentials, mutual TLS) and how it verifies the system (TLS, CA, pinned
certificate); show where the "read-only" promise is enforced in code; handle secrets in Juju and Kubernetes; and
review the supply chain of the image.

**Key terms:** threat model, least privilege, authentication, authorization, bearer token, OAuth 2.0, client
credentials grant, scope, TLS, certificate, CA, trust anchor, certificate pinning, fingerprint, host name
verification, mutual TLS, secret, redaction, SBOM, hash pinning, non-root container.

---

## 21.1 Why an observability tool is a security risk

A connector that watches an SMO holds a credential for that SMO and runs next to it for years. If it is
compromised, an attacker gets whatever that credential allows. If it is careless, it can leak the credential into
logs that hundreds of people can read. And if it can write, a bug can acknowledge or clear alarms that an operator
needed to see. The design therefore starts from three promises:

1. **It never changes the managed system.** No alarm acknowledgement, no clear, no configuration write, no A1
   policy. The only writes are creating and deleting its own notification subscription, and only when the operator
   turned that on.
2. **It never weakens transport security.** TLS verification cannot be switched off.
3. **It never shows a secret.** Not in configuration files, logs, events, dashboards, `juju config` or diagnostic
   reports.

## 21.2 Threat model in one table

| Threat | Example | Control | Where |
|---|---|---|---|
| Connector changes the network | a code path sends `PATCH /alarms/{id}` | HTTP guard: GET only, plus the registered subscription POST/DELETE | `security/http.py` |
| Stolen or over-powered token | token can also acknowledge alarms | ask the SMO for a read-only (or SUBSCRIBE-only) token; the connector cannot use more than it is allowed, but it also never tries | MiniSMO SUBSCRIBE scope (L28) |
| Man in the middle | attacker presents own certificate | TLS 1.2+, chain and host name always verified | `ssl_context()` |
| Token sent to the wrong host | PM `fileLocation` names another server | files fetched only from the MnSRoot host or hosts the operator lists | `adapters/threegpp/filedata.py` |
| Hostile file | gzip bomb, XML entity expansion | size limit before and after decompression; `defusedxml` | `filedata.py`, `collection/pm_xml.py` |
| Forged notifications | someone POSTs fake alarms to the callback | random secret in the callback path, compared in constant time | `server/app.py` |
| Secret in logs | exception text contains `Authorization: Bearer ...` | every log line and event passes the redactor | `security/redact.py` |
| Admin endpoint abused | remote client triggers reconcile loops | `/admin/reconcile` accepts only loopback clients | `server/app.py` |
| Compromised dependency | a PyPI package replaced | every dependency pinned with a SHA-256 hash; SBOM published | `requirements.lock`, `sbom/` |
| Container escape impact | process runs as root | rock runs as `_daemon_` (uid 584792), no shell needed | `containers/rockcraft.yaml` |

## 21.3 Enforcing "read-only" in code, not in documentation

Documentation that says "read-only" is a hope. The connector has one HTTP client, `GuardedClient`, and every adapter
must use it. Its check runs before any request leaves the process:

```python
def _check(self, method: str, url: str) -> None:
    if method == "GET":
        return
    path = httpx.URL(url).path
    if method in ("PATCH", "PUT"):
        raise WriteRefused(f"{method} is never sent by this connector")
    if not any(m == method and rx.fullmatch(path) for m, rx in self._allow):
        raise WriteRefused(f"{method} {path} is not one of the connector's own subscription operations")
```

The allowed writes are registered by the adapter, and only when `fault.subscribe` is on:

```python
base = re.escape(httpx.URL(settings.source.mns_base("fault")).path.rstrip("/") + "/subscriptions")
return [("POST", base), ("DELETE", base + r"/[^/]+")]
```

`fullmatch` with an escaped path means "exactly this path", so `POST .../alarms` or `DELETE .../alarms/7` can never
match. `tests/unit/test_security.py` sends each forbidden method (PATCH, PUT, POST of a comment, DELETE of an alarm)
and expects `WriteRefused`. On top of that, the connector deletes
only subscriptions it created: it remembers their URLs (`state_dir`) and checks `owns(url)` before cleaning up an
orphan after a crash.

Defence in depth: the token should not allow writes either. MiniSMO 0.7.2 added a SUBSCRIBE scope for exactly
this; the live test L28 confirmed that such a token can delete its own subscription and gets HTTP 403 for
`PATCH /alarms/18`.

## 21.4 Authenticating to the management system

**Static bearer token (RFC 6750).** The simplest option. The token is a file (mounted secret), read on use, sent as
`Authorization: Bearer <token>`. Rotation: update the secret; the charm restarts the service.

**OAuth 2.0 client credentials (RFC 6749 section 4.4).** For SMOs behind an identity provider. The connector sends
its client id and secret to the token endpoint and receives a short-lived access token:

```text
POST https://idp.example/oauth2/token
Authorization: Basic base64(client_id:client_secret)        (client_secret_basic)
grant_type=client_credentials&scope=fm.read

200 {"access_token": "...", "token_type": "Bearer", "expires_in": 300}
```

`security/oauth.py` caches the token until 30 seconds before `expires_in`, and after a 401 from the SMO it fetches a
fresh token once and retries once (a revoked token must not cause a retry storm). The token endpoint must be https.

**Mutual TLS.** When the SMO wants a client certificate, `client_cert_file` and `client_key_file` are set together
(validation refuses one without the other). The private key is a secret like the token.

## 21.5 Verifying the management system

TLS proves two things: the data is encrypted, and the server is who the URL says it is. The second part needs a
**trust anchor**: a certificate the connector already trusts, to which the server's certificate must chain.

```python
ctx = ssl.create_default_context(cafile=str(src.ca_file) if src.ca_file else None)
ctx.minimum_version = ssl.TLSVersion.TLSv1_2
ctx.check_hostname = True
ctx.verify_mode = ssl.CERT_REQUIRED
```

There is no configuration option to change the last two lines. A failed check shows as status `tls_error` with a
hint, never as a silent fallback.

Where the anchor comes from:

- A public or corporate CA: the system trust store, or `ca_file` / the charm's `trusted-ca` with your PKI's CA.
- A lab system with a self-signed certificate (MiniSMO by default): **trust on first use with confirmation.**

### Trust on first use, done properly

`smo-observability fetch-certificate --url https://smo:8770` (the charm action `trust-producer-certificate` runs it)
opens a TLS connection **without** verification, reads only the certificate, sends no request and no token, and
prints its subject, validity, names and SHA-256 fingerprint. Real output against MiniSMO 0.7.2:

```text
subject:            commonName=MiniSMO northbound API (vm), organizationName=Kaldrivon MiniSMO (self-signed)
subject_alt_names:  IP Address:127.0.0.1, IP Address:192.0.2.2, DNS:localhost, DNS:vm
sha256_fingerprint: C9:29:64:0E:99:0C:B7:7B:6B:FB:16:24:18:D4:E5:34:8F:42:54:69:14:07:8A:A4:1C:34:DB:DF:B2:BC:BC:06
host_name_matches:  true
```

and `openssl x509 -noout -fingerprint -sha256` on MiniSMO's own `northbound.crt` printed the same value. The
operator compares the fingerprint with the one the SMO shows through a channel the attacker does not control (the
SMO's own screen). Only when they match does the second run store the certificate. If the server sent its CA, the
CA is stored; otherwise the server certificate itself is **pinned** (the connector enables OpenSSL's partial-chain
mode for anchors in `ca_file`, so a pinned non-CA certificate works) and must be confirmed again after renewal.
Host name verification stays on in both cases.

Why not "just accept the certificate the first time"? Because then the first connection is exactly where an
attacker would sit. The fingerprint comparison is what turns "first use" into "verified first use".

## 21.6 Secrets in Juju and Kubernetes

```bash
juju add-secret smo-credentials token=<TOKEN>                # or client-secret=<...> for OAuth, ves-password=<...>
juju grant-secret smo-credentials kaldrivon-smo-observability-k8s
juju config kaldrivon-smo-observability-k8s credentials-secret=<secret URI>
```

The charm reads the secret, writes each value to `/etc/smo-observability/secrets/<key>` in the workload container
with mode 0600 and owner `_daemon_`, and writes only the file *path* into the configuration. `juju config` shows the
secret URI, never the value. `install-lab.sh` passes the token through a temporary 0600 file (`token#file=...`) so
it never appears in the process list. Plain Kubernetes: a `Secret` mounted read-only (see
`deployment/kubernetes/`).

The redactor masks values of keys that look secret (`token`, `password`, `secret`, `authorization`, ...), bearer and
basic credentials inside text, and PEM private keys. It keeps keys ending in `_file` or `_env`, because a path is not
a secret and is useful when troubleshooting.

## 21.7 Inbound interfaces

The connector also listens:

| Port | What | Protection |
|---|---|---|
| 8080 | `/metrics`, `/healthz`, `/readyz`, `/capabilities` | cluster-internal; no secrets in any answer |
| 8443 | TS 28.532 / TMF642 notifications, VES events | TLS (certificate from the `tls-certificates` relation); random path secret per subscription, compared with `hmac.compare_digest`; VES: HTTP Basic, compared in constant time |
| loopback | `/admin/reconcile` | only 127.0.0.1 / ::1 |

Constant-time comparison matters because a normal `==` stops at the first different character, and the time it takes
leaks how many characters were right.

### The other direction: how the management system trusts the connector

For notifications and streams, MiniSMO is the TLS client and the connector the server. MiniSMO must trust the
connector's certificate, which in the lab is issued by a lab CA (`smo-ca`, the `self-signed-certificates` charm) for
the address MiniSMO connects to (`https://<VM_IP>:30443`; the charm puts that address into the certificate request).
Two ways were tested:

| Way | How | Survives certificate renewal | Tested |
|---|---|---|---|
| Import the CA | MiniSMO: FCAPS > NF Security > Certificates > IMPORT CA..., purpose "notification receivers" | yes: any certificate from that CA is trusted | lab, revision 8 |
| Confirm on first use | MiniSMO lists the receiver with subject, names, issuer, expiry and SHA-256 fingerprint; you compare and press TRUST... | no: a renewed certificate must be confirmed again | development, MiniSMO 5dfe896 |

Confirmation on first use is safe only because of two rules MiniSMO keeps: nothing is sent to the receiver until a
person confirms, and the host name check stays on (a certificate that does not name the address is shown without a
TRUST button). In the development test, a confirmation without the explicit confirm flag and one with a wrong
fingerprint were both refused.

A detail worth knowing: when the trusted certificate is a **leaf** (not a CA), an OpenSSL client must be told to
accept a chain that ends at a non-root certificate (the "partial chain" flag). Python 3.13 sets that flag by default;
Python 3.12 does not. Tested with the connector's kind of certificate (a leaf issued by a test CA): with the flag,
3.12.3 / OpenSSL 3.0.13 verified it; without the flag it failed; a wrong host name failed either way. The connector's
own `trust-producer-certificate` relies on the same flag in the other direction (`security/http.py`).

### Trust inside COS: the received CA

The connector also *pushes* logs to Loki. When COS's addresses are served over HTTPS with a private CA, the workload
container must trust that CA, and it receives it through the standard `certificate_transfer` interface
(`receive-ca-cert`, chapters 12 and 17). Only certificates are transferred, never keys.

## 21.8 Supply chain

- `requirements.lock`: every package, every version, every file hash. `pip install --require-hashes` refuses
  anything else (Dockerfile; the rock installs from the same lock).
- `sbom/smo-observability.cdx.json`: CycloneDX bill of materials, regenerated in CI (`tools/gen_sbom.py`).
- The rock is built from Ubuntu 24.04 packages and runs as a non-root user.
- The charm packs compiled packages (cryptography, pydantic-core, ...) from published wheels; their hashes are
  checked by pip during the pack.

## 21.9 Reporting a vulnerability

See `SECURITY.md` in the repository root: report privately to the repository owner, never in a public issue, with
the version, the configuration without secrets and the steps to reproduce.

## 21.10 Exercises

1. Read `tests/unit/test_security.py`. Add a case for `POST .../alarms/7/acknowledge` with `fault.subscribe` on, and
   check that it is refused.
2. Run `fetch-certificate` against any public https site and compare the fingerprint with your browser's
   certificate viewer.
3. Put a fake token into an exception message and pass it through `redact.text`. What comes out?
4. Why does the PM file fetch refuse a `fileLocation` on another host even when TLS would verify it?

## 21.11 Summary

Read-only is enforced by one guarded HTTP client; TLS verification is not optional; trust in a self-signed system
is established by comparing fingerprints, not by turning checks off; secrets live in files with tight permissions
and never in anything a human reads. The same rules apply to every source a future adapter adds (chapter 25).
