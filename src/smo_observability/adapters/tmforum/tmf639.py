"""TM Forum TMF639 Resource Inventory Management (v4) consumer, read only.

GET {base}/resource?@type=LogicalResource&offset=..&limit=..  (paged; X-Total-Count when the producer sends it)
Used to enumerate network functions: a LogicalResource whose resourceCharacteristic carries `distinguishedName`
(and optionally nfType, vendor) is a managed element the ProvMnS reads can then address.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from ...configuration.settings import Settings
from ...security.http import GuardedClient

INTERFACE = "tmf639-resource-inventory"
PAGE = 200
MAX_PAGES = 50


@dataclass
class Resource:
    id: str
    name: str
    category: str
    dn: Optional[str]
    nf_type: str
    vendor: str
    sw_version: str
    operational_state: str
    administrative_state: str
    place: str


def _chars(r: dict) -> dict:
    out = {}
    for c in r.get("resourceCharacteristic") or []:
        if isinstance(c, dict) and c.get("name"):
            out[str(c["name"])] = c.get("value")
    return out


def _place(r: dict) -> str:
    p = r.get("place")
    if isinstance(p, list):
        p = p[0] if p else None
    if isinstance(p, dict):
        return str(p.get("name") or p.get("id") or "")
    return ""


class Tmf639:
    def __init__(self, settings: Settings, client: GuardedClient):
        self.s = settings
        self.c = client
        self.base = str(settings.source.tmf639_base).rstrip("/")

    async def logical_resources(self) -> list[Resource]:
        out: list[Resource] = []
        for page in range(MAX_PAGES):
            r = await self.c.get(f"{self.base}/resource",
                                 params={"@type": "LogicalResource", "offset": page * PAGE, "limit": PAGE})
            r.raise_for_status()
            items = r.json()
            if not isinstance(items, list):
                raise ValueError("TMF639 /resource did not return a list")
            for it in items:
                if not isinstance(it, dict) or it.get("@type", "LogicalResource") != "LogicalResource":
                    continue
                ch = _chars(it)
                out.append(Resource(id=str(it.get("id")), name=str(it.get("name") or it.get("id")),
                                    category=str(it.get("category") or ""), dn=ch.get("distinguishedName"),
                                    nf_type=str(ch.get("nfType") or it.get("category") or ""),
                                    vendor=str(ch.get("vendor") or ""), sw_version=str(it.get("resourceVersion") or ""),
                                    operational_state=str(it.get("operationalState") or ""),
                                    administrative_state=str(it.get("administrativeState") or ""), place=_place(it)))
            total = r.headers.get("x-total-count")
            if len(items) < PAGE or (total and total.isdigit() and (page + 1) * PAGE >= int(total)):
                break
        return out
