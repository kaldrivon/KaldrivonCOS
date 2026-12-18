"""3GPP TS 28.111 alarm list (Rel-18 onwards), read with the Provisioning MnS (TS 28.532 getMOIAttributes).

From Release 18 the dedicated Fault Supervision MnS (…/FaultSupervisionMnS/{version}/alarms) is no longer in
TS 28.532: alarms are the `alarmRecords` of an AlarmList managed object (TS 28.111 clause 7.3.2), read and changed
with the generic ProvMnS operations. O-RAN R1 uses the same resource for its fault management API (R1AP clause 8.2,
with apiVersion v1).

Reads:  GET {MnSRoot}/ProvMnS/{version}/<DN as path>/AlarmList=<id>
        answer {"id": …, "attributes": {"alarmRecords": {<alarmId>: AlarmRecord, …}, "numOfAlarmRecords": …}}
Never:  PATCH (acknowledge, clear, comments). The connector has no write pattern for this interface.

Counts are computed from the records (the alarm list has no alarmCount resource). Notifications of new and cleared
alarms would come through an NtfSubscriptionControl (TS 28.111 clause 8); the connector polls instead, every
fault.poll_interval_s.
"""
from __future__ import annotations

from ...configuration.settings import Settings
from ...models.alarm import Alarm, from_alarm_record
from ...security.http import GuardedClient
from .provisioning import dn_path

INTERFACE = "3gpp-alarm-list"


def alarm_list_dn(dn: str) -> str:
    """The AlarmList's DN: the configured DN as given when it names an AlarmList, else <DN>,AlarmList=1."""
    parts = [p.strip() for p in dn.split(",") if p.strip()]
    if parts and parts[-1].startswith("AlarmList="):
        return ",".join(parts)
    return ",".join(parts + ["AlarmList=1"])


def records_of(body) -> dict:
    """alarmId -> AlarmRecord from an AlarmList answer (the MOI with `attributes`, or the attributes alone)."""
    if not isinstance(body, dict):
        raise ValueError("alarm list answer is not a JSON object")
    attrs = body.get("attributes") if isinstance(body.get("attributes"), dict) else body
    recs = attrs.get("alarmRecords")
    if recs is None:
        if "numOfAlarmRecords" in attrs or "operationalState" in attrs:
            return {}                                   # an empty list may leave alarmRecords out
        raise ValueError("alarm list answer has no alarmRecords")
    if isinstance(recs, list):                           # a list form keyed by alarmId inside each record
        return {str(r.get("alarmId")): r for r in recs if isinstance(r, dict) and r.get("alarmId") is not None}
    if isinstance(recs, dict):
        return {str(k): v for k, v in recs.items() if isinstance(v, dict)}
    raise ValueError("alarmRecords is neither a JSON object nor an array")


class AlarmListMnS:
    INTERFACE = INTERFACE

    def __init__(self, settings: Settings, client: GuardedClient):
        self.s = settings
        self.c = client
        self.dn = alarm_list_dn(settings.fault.alarm_list_dn or "")
        self.url = f"{settings.source.mns_base('provisioning')}/{dn_path(self.dn)}"
        self.subscription_url = None            # polling only
        self._last: list[Alarm] = []

    @staticmethod
    def write_patterns(settings: Settings) -> list[tuple[str, str]]:
        return []                               # read only

    async def alarms(self) -> list[Alarm]:
        r = await self.c.get(self.url)
        r.raise_for_status()
        recs = records_of(r.json())
        out = [from_alarm_record(self.s.source.id, k, v) for k, v in recs.items()]
        self._last = out
        return out

    async def alarm_count(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for a in self._last:
            if a.severity != "CLEARED":
                counts[a.severity] = counts.get(a.severity, 0) + 1
        return counts

    def owns(self, url: str) -> bool:
        return False

    async def subscribe(self, secret: str) -> str:
        raise NotImplementedError("the alarm list is polled")

    async def unsubscribe(self) -> None:
        return None
