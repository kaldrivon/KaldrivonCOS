# Configuration

One YAML file (`--config`). Validated strictly: unknown keys are errors. Secrets never go in it: they are read
from files (mounted Kubernetes / Juju secrets). Check a file with `smo-observability validate --config <file>`.
Under Juju the charm writes this file from `juju config` options (charm option names in brackets).

## `source` — the management system

| Key | Default | Meaning |
|---|---|---|
| `id` [source-id] | required | Short name, becomes the `source` label |
| `mns_root` [mns-root] | — | 3GPP MnSRoot, https only, e.g. `https://smo:8770/3GPPManagement` |
| `mns_version` [mns-version] | `v1800` | MnS version path segment the producer uses |
| `paths.fault` [fault-mns-name] | `FaultSupervisionMnS` | Fault MnS resource name |
| `paths.provisioning` | `ProvMnS` | |
| `paths.file_data_reporting` | `fileDataReportingMnS` | |
| `paths.*_version` | `mns_version` | Per-service version when they differ |
| `tmf639_base` [tmf639-base] | — | TMF639 base URL, https only |
| `token_file` / `token_env` | — | Bearer token location (file preferred) |
| `ca_file` [trusted-ca] | system CAs | CA that signs the producer's certificate. Verification cannot be disabled |
| `client_cert_file`, `client_key_file` | — | Mutual TLS toward the producer |
| `timeout_s` | 10 | Per request |
| `max_concurrency` | 4 | Parallel requests to the producer |

At least one of `mns_root` / `tmf639_base` is required.

## Adapters

| Key | Default | Meaning |
|---|---|---|
| `fault.enabled` | true | |
| `fault.poll_interval_s` [fault-poll-interval] | 60 | Full alarm-list reconciliation |
| `fault.subscribe` [fault-subscribe] | false | Own FaultMnS subscription (opt-in) |
| `fault.callback_base_url` [callback-base-url] | — | How the producer reaches `:8443` |
| `fault.nf_label` | true | Per-NF alarm counts |
| `inventory.enabled` | true | |
| `inventory.interval_s` [inventory-interval] | 300 | |
| `inventory.use_tmf639` | true | Enumerate NFs from TMF639 |
| `inventory.dns` [inventory-dns] | [] | Extra DNs for ProvMnS reads |
| `inventory.attribute_allowlist` | administrativeState, operationalState, availabilityStatus, userLabel, vendorName, swVersion, managedElementTypeList, locationName | Only these attributes are requested and kept |
| `pm_files.enabled` | true | |
| `pm_files.interval_s` [pm-interval] | 300 | |
| `pm_files.lookback_s` | 3600 | Listing window |
| `pm_files.max_file_bytes` | 20 MB | Also bounds decompression |
| `pm_files.allowed_file_hosts` | [] | Extra hosts `fileLocation` may name |
| `pm_files.rewrite_file_hosts` [pm-rewrite-file-hosts] | [] | Fetch these hosts' files through the MnSRoot host (NAT, certificate mismatch) |
| `ves.enabled` [ves-enabled] | false | VES receiver on `:8443` |
| `ves.basic_auth_user` [ves-user], `ves.basic_auth_password_file` | — | Expected sender credentials |
| `ves.accept_fault` | false | Also keep VES fault events (separate `<id>-ves` source) |
| `intent.enabled`, `intent.report_dns` [intent-report-dns], `intent.interval_s` | off | TS 28.312 IntentReport DNs |

## Cardinality

| Key | Default | Meaning |
|---|---|---|
| `cardinality.max_pm_series` [max-pm-series] | 20000 | Hard cap; extra samples dropped and counted |
| `cardinality.pm_per_object` [pm-per-object] | true | Keep measured object as `object` label; off keeps NF-level objects only (no invented aggregation) |
| `cardinality.measurement_allowlist` [measurement-allowlist] | [] (all) | Names or prefixes ending in `*` |

## Server, coordination, misc

| Key | Default | Meaning |
|---|---|---|
| `server.port` | 8080 | HTTP: metrics, health |
| `server.tls_port` | 8443 | HTTPS: callbacks (only with a certificate) |
| `server.tls_cert_file`, `server.tls_key_file` | — | Without them callbacks are plain HTTP on `port` (lab only; warning event) |
| `server.max_body_bytes` | 2 MB | Callback body limit |
| `coordination.mode` [ha-mode] | `single` | `kubernetes-lease` for active-standby |
| `coordination.lease_name`, `namespace`, `lease_duration_s` | `smo-observability`, pod namespace, 15 | |
| `state_dir` | — | Keeps the own subscription URL so a crash leaves no orphan |
| `stale_after_s` [stale-after] | 900 | |
| `log_level` [log-level] | INFO | |

Example: `deployment/examples/config.example.yaml`.
