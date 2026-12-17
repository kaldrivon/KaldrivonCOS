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
    latitude: Optional[float] = None
    longitude: Optional[float] = None


def _chars(r: dict) -> dict:
    out = {}
    for c in r.get("resourceCharacteristic") or []:
        if isinstance(c, dict) and c.get("name"):
            out[str(c["name"])] = c.get("value")
    return out


def _places(r: dict) -> list:
    p = r.get("place")
    return p if isinstance(p, list) else [p] if isinstance(p, dict) else []


def _locations(r: dict) -> list:
    """The resource's places, plus the places of a GeographicSite given as a value (TMF674 GeographicSite.place):
    TMF639 v4 Resource.place holds one RelatedPlaceRefOrValue, so a site with known coordinates nests them."""
    out = []
    for p in _places(r):
        out.append(p)
        if isinstance(p, dict) and p.get("@type") == "GeographicSite":
            out.extend(_places(p))
    return out


def _point(r: dict) -> tuple[Optional[float], Optional[float]]:
    """WGS 84 point from a TMF675 GeographicLocation in `place`, directly or inside a GeographicSite value
    (GeographicPoint x = latitude, y = longitude)."""
    for p in _locations(r):
        if not isinstance(p, dict) or p.get("@type") != "GeographicLocation":
            continue
        if str(p.get("geometryType") or "point").lower() != "point":
            continue
        if str(p.get("spatialRef") or "WGS84").replace(" ", "").upper() not in ("WGS84", "EPSG:4326"):
            continue
        g = p.get("geometry")
        g = g[0] if isinstance(g, list) and g else g
        try:
            lat, lon = float(g["x"]), float(g["y"])
        except (TypeError, KeyError, ValueError):
            continue
        if -90 <= lat <= 90 and -180 <= lon <= 180:
            return lat, lon
    return None, None


def _place(r: dict) -> str:
    for p in _places(r):
        if isinstance(p, dict) and p.get("@type") != "GeographicLocation":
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
                lat, lon = _point(it)
                out.append(Resource(id=str(it.get("id")), name=str(it.get("name") or it.get("id")),
                                    category=str(it.get("category") or ""), dn=ch.get("distinguishedName"),
                                    nf_type=str(ch.get("nfType") or it.get("category") or ""),
                                    vendor=str(ch.get("vendor") or ""), sw_version=str(it.get("resourceVersion") or ""),
                                    operational_state=str(it.get("operationalState") or ""),
                                    administrative_state=str(it.get("administrativeState") or ""), place=_place(it),
                                    latitude=lat, longitude=lon))
            total = r.headers.get("x-total-count")
            if len(items) < PAGE or (total and total.isdigit() and (page + 1) * PAGE >= int(total)):
                break
        return out
