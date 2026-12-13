"""3GPP Provisioning MnS reads (TS 28.532 getMOIAttributes over the REST solution set, TS 32.158).

GET {MnSRoot}/ProvMnS/{version}/<DN with ',' replaced by '/'>?scopeType=BASE_ONLY&attributes=a,b,c
Only attributes on the configured allowlist are requested and kept.
"""
from __future__ import annotations

from urllib.parse import quote

from ...configuration.settings import Settings
from ...security.http import GuardedClient

INTERFACE = "3gpp-prov-mns"


def dn_path(dn: str) -> str:
    return "/".join(quote(p.strip(), safe="=") for p in dn.split(",") if p.strip())


class ProvMnS:
    def __init__(self, settings: Settings, client: GuardedClient):
        self.s = settings
        self.c = client
        self.base = settings.source.mns_base("provisioning")

    async def read(self, dn: str, attributes: list[str] | None = None) -> dict:
        params = {"scopeType": "BASE_ONLY"}
        if attributes:
            params["attributes"] = ",".join(attributes)
        r = await self.c.get(f"{self.base}/{dn_path(dn)}", params=params)
        r.raise_for_status()
        return r.json()

    async def attributes(self, dn: str) -> dict:
        """Allowlisted attributes of one MOI; anything else in the answer is dropped."""
        allow = self.s.inventory.attribute_allowlist
        body = await self.read(dn, allow)
        attrs = body.get("attributes") if isinstance(body, dict) else None
        if not isinstance(attrs, dict):
            return {}
        return {k: v for k, v in attrs.items() if k in allow}
