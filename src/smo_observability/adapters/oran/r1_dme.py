"""O-RAN R1 data management and exposure (DME), consumer side (O-RAN.WG2.TS.R1AP, ETSI TS 104 231 clause 7).

The connector takes the role of a data consumer:
  Data discovery 7.2   GET  {apiRoot}/data-discovery/v2/dme-types                 which DME types the SMO offers
  Data access 7.3      POST {apiRoot}/data-access/v2/data-jobs                    a data request (dataDeliveryMode
                                                                                  ONE_TIME, dataDeliveryMethod PULL_HTTP)
  Pull data 7.5        GET  <pullDeliveryDetailsHttp.dataPullUri>                 the data (202: not ready yet)
                       DELETE {apiRoot}/data-access/v2/data-jobs/{dataJobId}      the connector's own job, every time
Only jobs the connector created are deleted; nothing else is written. Configuration and alarms of the SMO are never
changed.

R1 standardizes how data is found and delivered, not what a DME type's items look like: each producer defines its
types and their schemas. The connector takes items that follow a published standard and counts the rest:
  * a 3GPP TS 28.111 / TS 28.532 AlarmRecord (alarmId, perceivedSeverity, objectInstance, …)  -> alarms
  * an ONAP VES 7.x event (commonEventHeader, or {"event": …})                               -> measurements, faults
  * anything else                                                                            -> counted as unrecognized
For alarms, a data request returns the current alarms, so each answer is reconciled as the whole active set.
"""
from __future__ import annotations

import asyncio
from typing import Optional

import httpx

from ...configuration.settings import Settings
from ...security.http import GuardedClient

INTERFACE = "r1-dme"
DISCOVERY = "/data-discovery/v2"
ACCESS = "/data-access/v2"
NOT_READY_TRIES = 3


def type_id_text(t) -> str:
    """DmeTypeId as the string {namespace}:{name}:{version} (R1AP Annex B.4.2) from the string or struct form."""
    if isinstance(t, dict):
        return f"{t.get('namespace', '')}:{t.get('name', '')}:{t.get('version', '')}"
    return str(t or "")


def kind_of(item) -> str:
    if isinstance(item, dict):
        if "alarmId" in item and "perceivedSeverity" in item:
            return "alarm_record"
        if isinstance(item.get("commonEventHeader"), dict) or isinstance(item.get("event"), dict):
            return "ves_event"
    return "unrecognized"


class R1Dme:
    INTERFACE = INTERFACE

    def __init__(self, settings: Settings, client: GuardedClient):
        self.s = settings
        self.c = client
        self.root = str(settings.r1.api_root or "").rstrip("/")
        self.types: dict[str, dict] = {}            # dmeTypeId -> DmeTypeRelatedCapabilities, from discovery

    @staticmethod
    def write_patterns(settings: Settings) -> list[tuple[str, str]]:
        if not settings.r1.enabled or not settings.r1.api_root:
            return []
        import re as _re
        base = _re.escape(httpx.URL(str(settings.r1.api_root)).path.rstrip("/") + ACCESS + "/data-jobs")
        return [("POST", base), ("DELETE", base + r"/[^/]+")]

    def same_origin(self, url: str) -> bool:
        a, b = httpx.URL(url), httpx.URL(self.root)
        return (a.scheme, a.host, a.port) == (b.scheme, b.host, b.port)

    async def discover(self) -> dict[str, dict]:
        r = await self.c.get(f"{self.root}{DISCOVERY}/dme-types")
        r.raise_for_status()
        body = r.json()
        if not isinstance(body, list):
            raise ValueError("dme-types answer is not a JSON array")
        out = {}
        for cap in body:
            d = (cap or {}).get("dmeTypeDefinition") if isinstance(cap, dict) else None
            if isinstance(d, dict) and d.get("dmeTypeId"):
                out[type_id_text(d["dmeTypeId"])] = cap
        self.types = out
        return out

    def _schema_id(self, tid: str) -> Optional[str]:
        d = (self.types.get(tid) or {}).get("dmeTypeDefinition") or {}
        for s in d.get("dataDeliverySchemas") or []:
            if isinstance(s, dict) and s.get("deliverySchemaId"):
                return str(s["deliverySchemaId"])
        return None

    def offers_one_time_pull(self, tid: str) -> bool:
        cap = self.types.get(tid) or {}
        modes = cap.get("dataDeliveryMode") or []
        methods = [m.get("dataDeliveryMethod") for m in (cap.get("dmeTypeDefinition") or {}).get(
            "dataDeliveryMechanisms") or [] if isinstance(m, dict)]
        return "ONE_TIME" in modes and "PULL_HTTP" in methods

    async def request(self, tid: str) -> list:
        """One data request: create the job, pull the data, delete the job (also when pulling fails)."""
        body = {"dmeTypeId": tid, "dataDeliveryMode": "ONE_TIME", "dataDeliveryMethod": "PULL_HTTP",
                "productionJobDefinition": dict(self.s.r1.production_job_definition)}
        sid = self._schema_id(tid)
        if sid:
            body["dataDeliverySchemaId"] = sid
        r = await self.c.request("POST", f"{self.root}{ACCESS}/data-jobs", json=body)
        r.raise_for_status()
        info = r.json() if r.content else {}
        loc = r.headers.get("location") or ""
        jid = (info or {}).get("dataJobId") or loc.rstrip("/").rsplit("/", 1)[-1]
        if not jid:
            raise ValueError("data job created without a dataJobId or Location")
        job_url = f"{self.root}{ACCESS}/data-jobs/{jid}"
        try:
            pull = ((info or {}).get("pullDeliveryDetailsHttp") or {}).get("dataPullUri") or f"{job_url}/data"
            if not self.same_origin(pull):
                raise PermissionError(f"dataPullUri on another host is not followed: {httpx.URL(pull).host}")
            for _ in range(NOT_READY_TRIES):
                d = await self.c.get(pull)
                if d.status_code != 202:
                    break
                ra = d.headers.get("retry-after", "")
                await asyncio.sleep(min(int(ra), 5) if ra.isdigit() else 1)
            d.raise_for_status()
            if d.status_code == 202:
                return []
            data = d.json()
            return data if isinstance(data, list) else [data]
        finally:
            try:
                rd = await self.c.request("DELETE", job_url)
                if rd.status_code not in (200, 204, 404):
                    rd.raise_for_status()
            except Exception:  # noqa: BLE001 - a job left behind is reported, collection goes on
                pass
