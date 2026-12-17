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

    async def managed_elements(self, container_dn: str) -> dict[str, dict]:
        """ManagedElements below a SubNetwork / MeContext, with their allowlisted attributes, from one scoped read
        (scopeType BASE_NTH_LEVEL). The answer nests contained objects under their class name (TS 28.532 JSON
        representation), so the tree is walked and every ManagedElement's DN is rebuilt from the RDNs."""
        allow = self.s.inventory.attribute_allowlist
        r = await self.c.get(f"{self.base}/{dn_path(container_dn)}",
                             params={"scopeType": "BASE_NTH_LEVEL", "scopeLevel": self.s.inventory.container_scope_level,
                                     "attributes": ",".join(allow)})
        r.raise_for_status()
        out: dict[str, dict] = {}

        def walk(node: dict, dn: str) -> None:
            for cls, val in node.items():
                if cls in ("id", "attributes", "objectClass", "href") or not isinstance(val, list):
                    continue
                for child in val:
                    if not isinstance(child, dict) or "id" not in child:
                        continue
                    cdn = f"{dn},{cls}={child['id']}"
                    if cls == "ManagedElement":
                        attrs = child.get("attributes") if isinstance(child.get("attributes"), dict) else {}
                        out[cdn] = {k: v for k, v in attrs.items() if k in allow}
                    walk(child, cdn)
        body = r.json()
        if isinstance(body, dict):
            walk(body, container_dn)
        return out

    async def attributes(self, dn: str) -> dict:
        """Allowlisted attributes of one MOI; anything else in the answer is dropped."""
        allow = self.s.inventory.attribute_allowlist
        body = await self.read(dn, allow)
        attrs = body.get("attributes") if isinstance(body, dict) else None
        if not isinstance(attrs, dict):
            return {}
        return {k: v for k, v in attrs.items() if k in allow}
