"""In-memory state the exporter reads: PM values, inventory, intents. Bounded by configuration.

Nothing here is persisted. After a restart the state is rebuilt from the producer (alarm list, inventory reads,
the PM files still listed in the lookback window).
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime
from typing import Optional

from ..collection.pm_xml import PmSample
from ..configuration.settings import CardinalityConfig


@dataclass
class PmPoint:
    value: float
    end_time: Optional[datetime]
    suspect: bool
    seen: float


def _relative(obj: str, me: str) -> str:
    """measObjLdn relative to its managed element (shorter, bounded label)."""
    if obj == me or not obj:
        return ""
    if obj.startswith(me + ","):
        return obj[len(me) + 1:]
    return obj


class PmStore:
    def __init__(self, card: CardinalityConfig, max_age_s: int):
        self.card = card
        self.max_age_s = max_age_s
        self.points: dict[tuple[str, str, str, int], PmPoint] = {}
        self.dropped_series = 0
        self.filtered = 0
        self.unavailable = 0
        self.last_end: dict[str, datetime] = {}
        self.suspect: dict[str, int] = {}

    def _allowed(self, name: str) -> bool:
        al = self.card.measurement_allowlist
        if not al:
            return True
        return any(name == a or (a.endswith("*") and name.startswith(a[:-1])) for a in al)

    def add(self, samples: list[PmSample]) -> int:
        kept = 0
        now = time.time()
        for s in samples:
            if not self._allowed(s.measurement):
                self.filtered += 1
                continue
            if s.value is None:
                self.unavailable += 1          # missing is missing: no series, never a zero
                continue
            obj = _relative(s.meas_obj, s.managed_element)
            if not self.card.pm_per_object and obj:
                self.filtered += 1             # per-object off: only NF-level objects; no invented aggregation
                continue
            key = (s.managed_element, s.measurement, obj, s.granularity_s or 0)
            cur = self.points.get(key)
            if cur is None and len(self.points) >= self.card.max_pm_series:
                self.dropped_series += 1
                continue
            if cur is not None and cur.end_time and s.end_time and s.end_time < cur.end_time:
                continue                       # an older period than the one we show: ignore
            self.points[key] = PmPoint(s.value, s.end_time, s.suspect, now)
            if s.end_time and (s.managed_element not in self.last_end or s.end_time > self.last_end[s.managed_element]):
                self.last_end[s.managed_element] = s.end_time
            if s.suspect:
                self.suspect[s.managed_element] = self.suspect.get(s.managed_element, 0) + 1
            kept += 1
        return kept

    def expire(self) -> int:
        """Remove values not refreshed within max(3 granularity periods, max_age_s)."""
        now = time.time()
        gone = [k for k, p in self.points.items() if now - p.seen > max(3 * k[3], self.max_age_s)]
        for k in gone:
            del self.points[k]
        return len(gone)


@dataclass
class ManagedElement:
    dn: str
    name: str
    nf_type: str = ""
    vendor: str = ""
    sw_version: str = ""
    operational_state: str = ""
    administrative_state: str = ""
    site: str = ""
    origin: str = ""
    attributes: Optional[dict] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None


class InventoryStore:
    def __init__(self):
        self.elements: dict[str, ManagedElement] = {}
        self.last_sync: Optional[float] = None

    def replace(self, elements: list[ManagedElement]) -> tuple[list[str], list[str]]:
        new = {e.dn: e for e in elements}
        added = sorted(set(new) - set(self.elements))
        removed = sorted(set(self.elements) - set(new))
        self.elements = new
        self.last_sync = time.time()
        return added, removed

    def dn_for_name(self, name: str) -> Optional[str]:
        """The DN of the one managed element with this name, for sources that only give a name (VES sourceName);
        None when no element or several carry it."""
        hits = [e.dn for e in self.elements.values() if e.name == name]
        return hits[0] if len(hits) == 1 else None
