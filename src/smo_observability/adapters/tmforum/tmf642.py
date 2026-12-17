"""TM Forum TMF642 Alarm Management API (v4) consumer: an alternative alarm source to the 3GPP Fault MnS.

Reads:   GET {base}/alarm?offset=&limit=            (paged; X-Total-Count when sent). Cleared alarms are dropped
                                                     client-side, so producers that also list history work too.
Writes, only with `fault.subscribe`, only for the connector's own event subscription (TMF630 hub pattern):
         POST   {base}/hub   {"callback": <url>, "query": "eventType=AlarmCreateEvent,AlarmStateChangeEvent,..."}
         DELETE {base}/hub/{id}
Never: PATCH /alarm (ack, clear), POST /ackAlarms, /clearAlarms, /commentAlarms.

Events (TMF642 notification model): {eventId, eventTime, eventType, event: {alarm: {...}}}. They are mapped onto
the same alarm lifecycle as TS 28.532 notifications, so the store, metrics and events are identical whichever
standard the alarms came from.
"""
from __future__ import annotations

import re
from typing import Optional

import httpx

from ...configuration.settings import Settings
from ...models.alarm import SEVERITIES, Alarm, parse_time
from ...security.http import GuardedClient

INTERFACE = "tmf642-alarm-management"
PAGE = 500
MAX_PAGES = 40
EVENT_TYPES = ("AlarmCreateEvent", "AlarmStateChangeEvent", "AlarmAttributeValueChangeEvent", "AlarmDeleteEvent")
# TMF642 alarmType values (ITU-T X.733 event types in lower camel case) to the 3GPP AlarmType spelling the rest of
# the connector uses
_TYPES = {"communicationsAlarm": "COMMUNICATIONS_ALARM", "processingErrorAlarm": "PROCESSING_ERROR_ALARM",
          "environmentalAlarm": "ENVIRONMENTAL_ALARM", "qualityOfServiceAlarm": "QUALITY_OF_SERVICE_ALARM",
          "equipmentAlarm": "EQUIPMENT_ALARM", "integrityViolation": "INTEGRITY_VIOLATION",
          "operationalViolation": "OPERATIONAL_VIOLATION", "physicalViolation": "PHYSICAL_VIOLATION",
          "securityServiceOrMechanismViolation": "SECURITY_SERVICE_OR_MECHANISM_VIOLATION",
          "timeDomainViolation": "TIME_DOMAIN_VIOLATION"}


def to_alarm(source: str, a: dict) -> Optional[Alarm]:
    """TMF642 Alarm resource to the connector's Alarm; None when it has no id."""
    if not isinstance(a, dict) or a.get("id") in (None, ""):
        return None
    sev = str(a.get("perceivedSeverity") or "indeterminate").upper()
    if str(a.get("state") or "").lower() == "cleared":
        sev = "CLEARED"
    if sev not in SEVERITIES:
        sev = "INDETERMINATE"
    obj = a.get("alarmedObject")
    oi = str(obj.get("id") or "") if isinstance(obj, dict) else ""
    ack = "ACKNOWLEDGED" if str(a.get("ackState") or "").lower() == "acknowledged" else "UNACKNOWLEDGED"
    return Alarm(source=source, alarm_id=str(a["id"]), object_instance=oi, severity=sev,
                 alarm_type=_TYPES.get(str(a.get("alarmType") or ""), str(a.get("alarmType") or "")),
                 probable_cause=str(a.get("probableCause") or ""), specific_problem=str(a.get("specificProblem") or ""),
                 additional_text=str(a.get("alarmDetails") or ""), raised=parse_time(a.get("alarmRaisedTime")),
                 changed=parse_time(a.get("alarmChangedTime")) or parse_time(a.get("alarmReportingTime")),
                 cleared=parse_time(a.get("alarmClearedTime")), ack_state=ack)


def event_to_notification(ev: dict) -> Optional[tuple[str, dict]]:
    """A TMF642 event as (TS 28.532 notification type, notification body) for AlarmStore.notify; None if unusable."""
    if not isinstance(ev, dict) or ev.get("eventType") not in EVENT_TYPES:
        return None
    alarm = (ev.get("event") or {}).get("alarm") if isinstance(ev.get("event"), dict) else None
    a = to_alarm("", alarm) if alarm else None
    if a is None:
        return None
    et = ev["eventType"]
    if et == "AlarmDeleteEvent" or a.severity == "CLEARED":
        nt = "notifyClearedAlarm"
    elif et == "AlarmCreateEvent":
        nt = "notifyNewAlarm"
    elif et == "AlarmAttributeValueChangeEvent" and "ackState" in (alarm or {}) and \
            str((alarm or {}).get("ackState")).lower() == "acknowledged":
        nt = "notifyAckStateChanged"
    else:
        nt = "notifyChangedAlarm"
    t = ev.get("eventTime") or (a.changed.isoformat() if a.changed else None)
    body = {"alarmId": a.alarm_id, "notificationType": nt, "notificationId": ev.get("eventId"), "eventTime": t,
            "objectInstance": a.object_instance, "perceivedSeverity": a.severity, "alarmType": a.alarm_type,
            "probableCause": a.probable_cause, "specificProblem": a.specific_problem,
            "additionalText": a.additional_text, "ackState": a.ack_state,
            "alarmRaisedTime": a.raised.isoformat() if a.raised else None,
            "alarmClearedTime": a.cleared.isoformat() if a.cleared else None}
    return nt, body


class Tmf642Alarms:
    INTERFACE = INTERFACE
    CALLBACK = "/notifications/tmf642"

    def __init__(self, settings: Settings, client: GuardedClient):
        self.s = settings
        self.c = client
        self.base = str(settings.source.tmf642_base).rstrip("/")
        self.subscription_url: Optional[str] = None

    @staticmethod
    def write_patterns(settings: Settings) -> list[tuple[str, str]]:
        if not settings.fault.subscribe or not settings.source.tmf642_base:
            return []
        base = re.escape(httpx.URL(str(settings.source.tmf642_base)).path.rstrip("/") + "/hub")
        return [("POST", base), ("DELETE", base + r"/[^/]+")]

    async def alarms(self) -> list[Alarm]:
        out: list[Alarm] = []
        for page in range(MAX_PAGES):
            r = await self.c.get(f"{self.base}/alarm", params={"offset": page * PAGE, "limit": PAGE})
            r.raise_for_status()
            items = r.json()
            if not isinstance(items, list):
                raise ValueError("TMF642 /alarm did not return a list")
            for it in items:
                a = to_alarm(self.s.source.id, it)
                if a is not None and a.active:
                    out.append(a)
            total = r.headers.get("x-total-count")
            if len(items) < PAGE or (total and total.isdigit() and (page + 1) * PAGE >= int(total)):
                break
        return out

    async def alarm_count(self) -> dict[str, int]:
        return {}                       # TMF642 has no count resource; the exporter counts the list

    async def subscribe(self, secret: str) -> str:
        cb = str(self.s.fault.callback_base_url).rstrip("/") + f"{self.CALLBACK}/{secret}"
        r = await self.c.request("POST", f"{self.base}/hub",
                                 json={"callback": cb, "query": "eventType=" + ",".join(EVENT_TYPES[:3])})
        r.raise_for_status()
        loc = r.headers.get("location")
        hid = (r.json() or {}).get("id") if r.content else None
        if loc:
            self.subscription_url = loc if loc.startswith("http") else str(r.url.copy_with(path=loc, query=None))
        elif hid is not None:
            self.subscription_url = f"{self.base}/hub/{hid}"
        else:
            raise ValueError("hub subscription created without Location header or id")
        return self.subscription_url

    def owns(self, url: str) -> bool:
        return url.startswith(self.base + "/hub/")

    async def unsubscribe(self) -> None:
        if not self.subscription_url:
            return
        r = await self.c.request("DELETE", self.subscription_url)
        if r.status_code not in (200, 204, 404):
            r.raise_for_status()
        self.subscription_url = None
