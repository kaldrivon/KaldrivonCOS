# Configuration

One YAML file (`--config`). Validated strictly: unknown keys are errors. Secrets never go in it: they are read
from files (mounted Kubernetes / Juju secrets). Check a file with `smo-observability validate --config <file>`.
Under Juju the charm writes this file from `juju config` options (charm option names in brackets).

## `source` — the management system

| Key | Default | Meaning |
|---|---|---|
| `id` [source-id] | required | Short name, becomes the `source` label |
| `url` [smo-url] | — | The system's https address, e.g. `https://smo:8770`. Fills in `mns_root` (`/3GPPManagement`), `tmf639_base` (`/tmf-api/resourceInventoryManagement/v4`) and `tmf642_base` (`/tmf-api/alarm/v4`) where they are not given. At start-up each filled-in location is asked once (read-only); the ones that answer "not offered" (404/405/501) are dropped |
| `mns_root` [mns-root] | — | 3GPP MnSRoot, https only, e.g. `https://smo:8770/3GPPManagement` |
| `mns_version` [mns-version] | `v1800` | MnS version path segment the producer uses |
| `paths.fault` [fault-mns-name] | `FaultSupervisionMnS` | Fault MnS resource name |
| `paths.provisioning` | `ProvMnS` | |
| `paths.file_data_reporting` | `fileDataReportingMnS` | |
| `paths.*_version` | `mns_version` | Per-service version when they differ |
| `tmf639_base` [tmf639-base] | — | TMF639 base URL, https only |
| `tmf642_base` [tmf642-base] | — | TMF642 base URL, https only (alarm source alternative) |
| `token_file` / `token_env` | — | Static bearer token location (file preferred) |
| `oauth2.token_url` [oauth2-token-url] | — | OAuth 2.0 token endpoint (https). Replaces the static token |
| `oauth2.client_id` [oauth2-client-id] | — | |
| `oauth2.client_secret_file` | — | File with the client secret (charm: secret key `client-secret`) |
| `oauth2.scope` [oauth2-scope] | — | Space-separated scopes |
| `oauth2.auth_method` [oauth2-auth-method] | `client_secret_basic` | or `client_secret_post` (RFC 6749 2.3.1) |
| `ca_file` [trusted-ca] | system CAs | CA or pinned server certificate that the producer's certificate must chain to. Verification (chain, validity, host name) cannot be disabled. Under Juju, the `trust-producer-certificate` action fills this in |
| `client_cert_file`, `client_key_file` | — | Mutual TLS toward the producer |
| `timeout_s` | 10 | Per request |
| `max_concurrency` | 4 | Parallel requests to the producer |

`url`, or at least one of `mns_root` / `tmf639_base` / `tmf642_base`, is required. Locations given explicitly are
never dropped. With `oauth2`, tokens are fetched with
the client credentials grant (RFC 6749 4.4), cached until 30 s before `expires_in`, and refreshed once after a 401.

## Adapters

| Key | Default | Meaning |
|---|---|---|
| `fault.enabled` | true | |
| `fault.interface` [fault-interface] | `auto` | Alarm source standard: `auto` (the 3GPP Fault MnS when the system offers it, else the TS 28.111 alarm list when `alarm_list_dn` is set and offered, else TMF642; decided at start-up), `3gpp-fault-mns`, `3gpp-alarm-list` or `tmf642-alarm-management` |
| `fault.alarm_list_dn` [alarm-list-dn] | — | DN whose TS 28.111 AlarmList is read with the Provisioning MnS (3GPP Release 18 onwards, where the Fault Supervision MnS was moved out of TS 28.532; also O-RAN R1 fault management, with `source.paths.provisioning_version: v1`). `,AlarmList=1` is added unless the DN names an AlarmList. Polled every `poll_interval_s`; `fault.subscribe` does not apply |
| `fault.poll_interval_s` [fault-poll-interval] | 60 | Full alarm-list reconciliation |
| `fault.subscribe` [fault-subscribe] | false | Own subscription (opt-in): TS 28.532 `/subscriptions` or TMF642 `/hub` |
| `fault.callback_base_url` [callback-base-url] | — | How the producer reaches `:8443` |
| `fault.nf_label` | true | Per-NF alarm counts |
| `inventory.enabled` | true | |
| `inventory.interval_s` [inventory-interval] | 300 | |
| `inventory.use_tmf639` | true | Enumerate NFs from TMF639 |
| `inventory.dns` [inventory-dns] | [] | Extra DNs for ProvMnS reads |
| `inventory.container_dns` [inventory-container-dns] | [] | SubNetwork / MeContext DNs: one scoped ProvMnS read lists their ManagedElements (no TMF639 needed) |
| `inventory.container_scope_level` | 3 | scopeLevel of that read (nesting depth) |
| `inventory.attribute_allowlist` | administrativeState, operationalState, availabilityStatus, userLabel, vendorName, swVersion, managedElementTypeList, locationName | Only these attributes are requested and kept |
| `pm_files.enabled` | true | |
| `pm_files.interval_s` [pm-interval] | 300 | |
| `pm_files.subscribe` [pm-subscribe] | false | Own notifyFileReady subscription (TS 28.532): a file is fetched as soon as it is announced; listing stays as the safety net. Needs `fault.callback_base_url` and a token the producer lets subscribe |
| `pm_files.lookback_s` | 3600 | Listing window |
| `pm_files.max_file_bytes` | 20 MB | Also bounds decompression |
| `pm_files.allowed_file_hosts` [pm-allowed-file-hosts] | [] | Extra hosts `fileLocation` may name (their certificate must verify; the token is sent to them) |
| `pm_files.rewrite_file_hosts` [pm-rewrite-file-hosts] | [] | Fetch these hosts' files through the MnSRoot host (NAT, certificate mismatch) |
| `pm_files.sftp.enabled` [pm-sftp-host set] | false | Read TS 32.435 files (`.xml`, `.xml.gz`) that the system exports to an SFTP directory. Read only: list and read, never write, rename or delete |
| `pm_files.sftp.host`, `.port` [pm-sftp-host, pm-sftp-port] | —, 22 | SFTP server |
| `pm_files.sftp.username` [pm-sftp-user] | — | |
| `pm_files.sftp.password_file` / `.private_key_file` [secret keys `sftp-password` / `sftp-private-key`] | — | One of the two |
| `pm_files.sftp.host_key_sha256` [pm-sftp-host-key] | — | Required: the server's host key fingerprint, `SHA256:<base64>` (`ssh-keyscan <host> \| ssh-keygen -lf -`). Another key is refused (status `host_key_mismatch`) |
| `pm_files.sftp.directory` [pm-sftp-directory], `.patterns` [pm-sftp-patterns] | `.`, `*.xml`, `*.xml.gz` | Where and which files. Files older than `pm_files.lookback_s` are skipped; each file is read once |
| `pm_files.sftp.interval_s` [pm-interval] | 300 | |
| `r1.enabled` [r1-dme-types set] | false | O-RAN R1 data management and exposure, consumer side (R1AP clause 7) |
| `r1.api_root` [r1-api-root] | `source.url` | R1 apiRoot (https) |
| `r1.dme_type_ids` [r1-dme-types] | [] | DME types to request, `{namespace}:{name}:{version}`. Each interval: one data request per type (ONE_TIME, PULL_HTTP); the connector creates its own data job, pulls the data and deletes the job. Items that are TS 28.111 alarm records (alarms, source `<id>-r1`, the whole active set) or VES 7.x events (measurements, faults; each event used once, also when a later answer repeats it, and faults only when no alarm-record type answers) are used; others are counted in `smo_r1_items_total{kind="unrecognized"}`. `show-standards-coverage` lists the types the system offers |
| `r1.production_job_definition` | {} | productionJobDefinition sent with each request |
| `r1.interval_s` [r1-interval] | 300 | |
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
| `streaming.enabled` [pm-streaming] | false | Accept TS 28.532 performance data streams (PerfMetricJob with `reportingCtrl.streamTarget`). The connector never creates the job; `smo-observability stream-target` (Juju: `show-stream-target` action) prints the value to put in it |
| `streaming.path_token_file` | — | Random path segment of the stream target; must stay the same across restarts. Unset: created in `state_dir` (Juju: kept in the peer relation) |
| `streaming.max_streams`, `streaming.max_frame_bytes` | 5000, 1 MB | Per-connection limits |
| `server.port` | 8080 | HTTP: metrics, health |
| `server.tls_port` | 8443 | HTTPS: callbacks (only with a certificate) |
| `server.tls_cert_file`, `server.tls_key_file` | — | Without them callbacks are plain HTTP on `port` (lab only; warning event) |
| `server.max_body_bytes` | 2 MB | Callback body limit |
| `coordination.mode` [ha-mode] | `single` | `kubernetes-lease` for active-standby |
| `coordination.lease_name`, `namespace`, `lease_duration_s` | `smo-observability`, pod namespace, 15 | |
| `state_dir` | — | Keeps the own subscription URL so a crash leaves no orphan |
| `stale_after_s` [stale-after] | 900 | |
| `log_level` [log-level] | INFO | |
| — [use-juju-proxy] | false | Charm only. When true, the charm gives the connector the model's `juju-https-proxy`, `juju-http-proxy` and `juju-no-proxy` (as `HTTPS_PROXY`, `HTTP_PROXY`, `NO_PROXY`), always adding `localhost`, `127.0.0.1`, `.svc`, `.cluster.local` and the Kubernetes API address to `NO_PROXY`. Standalone: set those variables in the process environment yourself |

Example: `deployment/examples/config.example.yaml`.
