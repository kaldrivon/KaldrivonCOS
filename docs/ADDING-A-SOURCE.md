# Connecting another vendor's SMO, OSS or NMS

The connector reads **standards**, not products. A system from another vendor works without code changes when it
offers one or more of the interfaces below. This page is how to check and configure that.

## 1. Find out what the system offers

Ask the vendor (or read their northbound interface documentation) for:

| Need | Standard to ask for | What to collect |
|---|---|---|
| Alarms | 3GPP TS 28.532 Fault Supervision MnS (REST / OpenAPI solution set), or TM Forum TMF642 | MnSRoot URL or TMF642 base, MnS name and version in the path, auth method |
| Inventory | TM Forum TMF639 Resource Inventory, and/or 3GPP ProvMnS reads | base URL; whether resources carry a 3GPP DN |
| PM files | TS 28.532 file data reporting MnS + TS 32.435 XML | whether files are produced periodically |
| PM push | ONAP VES 7.x measurement events | whether the system can send to an external collector |
| Intents | TS 28.312 IntentReport over ProvMnS | IntentReport DNs |

Be careful with claims like "we support RESTCONF" or "we have a REST API": the protocol alone is not enough.
Ask which **information model** it carries (3GPP NRM, O-RAN, TM Forum, or the vendor's own YANG/JSON).
A vendor-specific model over a standard protocol is not supported by design.

## 2. Write a configuration

Usually the address is enough: `url` fills in the standard locations (`/3GPPManagement`,
`/tmf-api/resourceInventoryManagement/v4`, `/tmf-api/alarm/v4`) and drops those the system does not offer. Give a
location explicitly only when the system publishes it elsewhere:

```yaml
source:
  id: vendor-nms-east               # becomes the `source` label
  url: https://nms.example.net:9443
  mns_root: https://nms.example.net:9443/oss/3GPPManagement   # theirs is not at /3GPPManagement
  mns_version: v1700                # whatever their path uses
  paths:                            # only if their names differ from TS 28.532's
    fault: FaultSupervisionMnS
    fault_version: v1700
  tmf639_base: https://nms.example.net:9443/tmf-api/resourceInventoryManagement/v4
  token_file: /etc/smo-observability/secrets/token
  ca_file: /etc/smo-observability/ca/vendor-ca.pem
fault:
  poll_interval_s: 60
```

Then `smo-observability check --config vendor.yaml` and read the result: `supported`, `not_offered`
(HTTP 404/405/501), `unauthorized` (401/403), `unreachable`, `invalid` (answered, but not in the standard's
shape). Every adapter that is not `supported` is skipped at run time; the rest keep working.

## 3. Authentication beyond bearer tokens

Supported: a static RFC 6750 bearer token from a file, OAuth 2.0 client credentials (RFC 6749 4.4: `source.oauth2`
with token URL, client id, secret file, scope, Basic or POST client authentication), and mutual TLS. Never disable
TLS verification; give the system's CA in `ca_file`. Example for a TMF642-only system with OAuth:

```yaml
source:
  id: vendor-oss
  tmf642_base: https://oss.example.net/tmf-api/alarm/v4
  tmf639_base: https://oss.example.net/tmf-api/resourceInventoryManagement/v4
  oauth2:
    token_url: https://idp.example.net/oauth2/token
    client_id: cos-connector
    client_secret_file: /etc/smo-observability/secrets/client-secret
    scope: "alarm.read inventory.read"
  ca_file: /etc/smo-observability/ca/vendor-ca.pem
fault:
  interface: tmf642-alarm-management   # or leave the default `auto`
```

## 4. Several systems at once

Run one connector per system (one Juju application each, with its own `source-id`). Dashboards have a `source`
variable, so several systems show side by side.

## 5. When a vendor deviates from the standard

Typical cases and what to do:

| Symptom | Likely cause | Action |
|---|---|---|
| `invalid` on discovery | Different JSON shape | Capture a sanitized response and compare with the OpenAPI; if it is a real deviation, report it to the vendor. Do not add vendor branches to the core. |
| Files skipped `skipped_foreign_host` | fileLocation names another host | `pm_files.allowed_file_hosts` or `rewrite_file_hosts` |
| Notifications rejected | Callback certificate not trusted by the vendor system | Install the connector's CA there |
| Alarms without NF | objectInstance missing in notifications | Normal: the next list read fills it in |

## 6. Adding a new standard adapter (developer)

1. New module under `adapters/<body>/` with an `INTERFACE` name and read methods that return the normalized
   models (`models/alarm.py`, `collection/pm_xml.PmSample`, `models/state.ManagedElement`).
2. A discovery probe in `discovery/capabilities.py` (one GET, checks the standard's shape).
3. A loop in `runtime.py` with `_timed()` and `_ok()/_fail()`.
4. Mock producer routes in `tests/mock_producer.py` from the specification, and tests.
5. Update the gap analysis documents and `docs/STANDARDS-MATRIX.md`.
