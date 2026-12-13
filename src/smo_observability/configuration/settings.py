"""Connector configuration.

One YAML file describes the source (where the standardized interfaces are) and which adapters run. Secrets are
never in that file: the bearer token is read from a file path (a mounted Kubernetes or Juju secret) or from the
environment variable named in `token_env`.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Literal, Optional

import yaml
from pydantic import BaseModel, Field, HttpUrl, field_validator, model_validator


class Strict(BaseModel):
    model_config = {"extra": "forbid"}


class PathsConfig(Strict):
    """Resource names below MnSRoot. The defaults are the TS 28.532 names; a producer that publishes another
    MnS name or version for the same standard service can be followed here without code changes."""

    fault: str = Field("FaultSupervisionMnS", pattern=r"^[A-Za-z0-9_.-]+$")
    provisioning: str = Field("ProvMnS", pattern=r"^[A-Za-z0-9_.-]+$")
    file_data_reporting: str = Field("fileDataReportingMnS", pattern=r"^[A-Za-z0-9_.-]+$")
    fault_version: Optional[str] = Field(None, pattern=r"^v[0-9]{1,4}$")
    provisioning_version: Optional[str] = Field(None, pattern=r"^v[0-9]{1,4}$")
    file_data_reporting_version: Optional[str] = Field(None, pattern=r"^v[0-9]{1,4}$")


class SourceConfig(Strict):
    """One standards-based management system (an SMO, OSS or NMS)."""

    id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_.-]+$",
                    description="Short name used as the `source` label on every metric and event.")
    mns_root: Optional[HttpUrl] = Field(None, description="3GPP MnSRoot, e.g. https://smo:8443/3GPPManagement")
    mns_version: str = Field("v1800", pattern=r"^v[0-9]{3,4}$",
                             description="MnS version path segment (TS 32.158); the producer decides it.")
    paths: PathsConfig = Field(default_factory=PathsConfig)
    tmf639_base: Optional[HttpUrl] = Field(None, description="TMF639 base, e.g. https://smo:8443/tmf-api/resourceInventoryManagement/v4")
    token_file: Optional[Path] = None
    token_env: Optional[str] = None
    ca_file: Optional[Path] = Field(None, description="CA bundle used to verify the producer. System CAs when unset.")
    client_cert_file: Optional[Path] = None
    client_key_file: Optional[Path] = None
    timeout_s: float = Field(10.0, gt=0, le=120)
    max_concurrency: int = Field(4, ge=1, le=64)

    @field_validator("mns_root", "tmf639_base")
    @classmethod
    def _https(cls, v):
        if v is not None and v.scheme != "https":
            raise ValueError("management interfaces must use https")
        return v

    @model_validator(mode="after")
    def _pair(self):
        if bool(self.client_cert_file) != bool(self.client_key_file):
            raise ValueError("client_cert_file and client_key_file are set together")
        if not self.mns_root and not self.tmf639_base:
            raise ValueError("give at least one of mns_root or tmf639_base")
        return self

    def mns_base(self, kind: str) -> str:
        """{MnSRoot}/{MnS name}/{MnS version} for kind fault | provisioning | file_data_reporting."""
        name = getattr(self.paths, kind)
        ver = getattr(self.paths, f"{kind}_version") or self.mns_version
        return f"{str(self.mns_root).rstrip('/')}/{name}/{ver}"

    def token(self) -> Optional[str]:
        if self.token_file:
            return self.token_file.read_text(encoding="utf-8").strip() or None
        if self.token_env:
            return (os.environ.get(self.token_env) or "").strip() or None
        return None


class FaultConfig(Strict):
    enabled: bool = True
    poll_interval_s: int = Field(60, ge=10, le=3600, description="Full alarm-list reconciliation period.")
    subscribe: bool = Field(False, description="Create the connector's own FaultMnS subscription (needs a token "
                                               "the producer allows to subscribe). Off by default.")
    callback_base_url: Optional[HttpUrl] = Field(None, description="How the producer reaches this connector.")
    nf_label: bool = Field(True, description="Add the ManagedElement DN as `nf` label on alarm counts.")

    @model_validator(mode="after")
    def _cb(self):
        if self.subscribe and not self.callback_base_url:
            raise ValueError("fault.subscribe needs fault.callback_base_url")
        return self


class InventoryConfig(Strict):
    enabled: bool = True
    interval_s: int = Field(300, ge=30, le=86400)
    use_tmf639: bool = True
    dns: list[str] = Field(default_factory=list, description="Extra ManagedElement DNs to read over ProvMnS.")
    attribute_allowlist: list[str] = Field(
        default_factory=lambda: ["administrativeState", "operationalState", "availabilityStatus", "userLabel",
                                 "vendorName", "swVersion", "managedElementTypeList", "locationName"])


class PmFilesConfig(Strict):
    enabled: bool = True
    interval_s: int = Field(300, ge=30, le=86400)
    lookback_s: int = Field(3600, ge=300, le=7 * 86400)
    max_file_bytes: int = Field(20_000_000, ge=10_000, le=200_000_000)
    allowed_file_hosts: list[str] = Field(default_factory=list,
                                          description="Hosts besides the MnSRoot host that fileLocation may point to "
                                                      "(same TLS trust and token are used).")
    rewrite_file_hosts: list[str] = Field(default_factory=list,
                                          description="Hosts in fileLocation that are fetched through the MnSRoot "
                                                      "host and port instead (NAT, proxies, or a producer that names "
                                                      "itself by an address its certificate does not cover). Only "
                                                      "the path of the location is kept.")


class VesConfig(Strict):
    enabled: bool = False
    accept_fault: bool = Field(False, description="Also keep VES fault events as alarms (a separate alarm set, "
                                                  "source label '<id>-ves'). Off: avoids counting alarms the "
                                                  "Fault Supervision MnS already reports.")
    basic_auth_user: Optional[str] = None
    basic_auth_password_file: Optional[Path] = None


class IntentConfig(Strict):
    enabled: bool = False
    interval_s: int = Field(300, ge=30, le=86400)
    report_dns: list[str] = Field(default_factory=list,
                                  description="IntentReport DNs, e.g. SubNetwork=1,IntentHandlingFunction=1,IntentReport=7")


class CardinalityConfig(Strict):
    max_pm_series: int = Field(20000, ge=100, le=2_000_000)
    pm_per_object: bool = Field(True, description="Keep the measured object (cell etc.) as the `object` label. "
                                                  "Off: only NF-level measurements are kept; nothing is aggregated, "
                                                  "because an aggregation rule is not known for every measurement.")
    measurement_allowlist: list[str] = Field(default_factory=list,
                                             description="Measurement names or prefixes ending in '*'. Empty: all.")


class ServerConfig(Strict):
    """`port`: plain HTTP for /metrics, /healthz, /readyz, /capabilities (cluster-internal scraping).
    `tls_port`: HTTPS for notification callbacks (and health), used when a certificate is configured. Without a
    certificate the callbacks are served on `port` too, which is only acceptable in a closed lab."""

    host: str = "0.0.0.0"
    port: int = Field(8080, ge=1, le=65535)
    tls_port: int = Field(8443, ge=1, le=65535)
    tls_cert_file: Optional[Path] = None
    tls_key_file: Optional[Path] = None
    max_body_bytes: int = Field(2_000_000, ge=10_000, le=50_000_000)


class CoordinationConfig(Strict):
    mode: Literal["single", "kubernetes-lease"] = "single"
    lease_name: str = "smo-observability"
    namespace: Optional[str] = None
    lease_duration_s: int = Field(15, ge=5, le=300)


class Settings(Strict):
    source: SourceConfig
    fault: FaultConfig = Field(default_factory=FaultConfig)
    inventory: InventoryConfig = Field(default_factory=InventoryConfig)
    pm_files: PmFilesConfig = Field(default_factory=PmFilesConfig)
    ves: VesConfig = Field(default_factory=VesConfig)
    intent: IntentConfig = Field(default_factory=IntentConfig)
    cardinality: CardinalityConfig = Field(default_factory=CardinalityConfig)
    server: ServerConfig = Field(default_factory=ServerConfig)
    coordination: CoordinationConfig = Field(default_factory=CoordinationConfig)
    state_dir: Optional[Path] = Field(None, description="Small state kept across process restarts (the connector's "
                                                       "own subscription URL, so an orphan left by a crash is "
                                                       "deleted at the next start). Unset: nothing persisted.")
    stale_after_s: int = Field(900, ge=60, le=86400)
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"


def load(path: str | Path) -> Settings:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    return Settings.model_validate(data)
