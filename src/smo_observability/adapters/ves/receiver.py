"""ONAP VES Event Listener 7.x receiver (open-source interoperability specification, not a 3GPP standard).

Accepted:  POST /eventListener/v7            {"event": {...}}
           POST /eventListener/v7/eventBatch {"eventList": [{...}, ...]}
Domains handled: `measurement` (additionalMeasurements name + hashMap object -> value) and `fault`
(faultFields). Other domains are counted and ignored. The connector does not branch on eventName or on the sending
product; measurement names are passed through and filtered by the configured allowlist.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from ...collection.pm_xml import PmSample
from ...models.alarm import SEVERITIES, Alarm

INTERFACE = "ves-event-listener"


class VesError(ValueError):
    pass


def events_of(body) -> list[dict]:
    if not isinstance(body, dict):
        raise VesError("body is not a JSON object")
    if "eventList" in body:
        lst = body["eventList"]
        if not isinstance(lst, list) or not all(isinstance(e, dict) for e in lst):
            raise VesError("eventList is not a list of events")
        return lst
    ev = body.get("event")
    if not isinstance(ev, dict):
        raise VesError("no event")
    return [ev]


def _hdr(ev: dict) -> dict:
    h = ev.get("commonEventHeader")
    if not isinstance(h, dict) or not h.get("domain") or not h.get("sourceName"):
        raise VesError("commonEventHeader with domain and sourceName is required")
    return h


def _t(us) -> Optional[datetime]:
    return datetime.fromtimestamp(us / 1e6, timezone.utc) if isinstance(us, (int, float)) and us > 0 else None


def measurement_samples(ev: dict) -> list[PmSample]:
    h = _hdr(ev)
    mf = ev.get("measurementFields") or {}
    if h["domain"] != "measurement" or not isinstance(mf, dict):
        return []
    gran = mf.get("measurementInterval")
    gran = int(gran) if isinstance(gran, (int, float)) and gran > 0 else None
    end = _t(h.get("lastEpochMicrosec"))
    out = []
    for am in mf.get("additionalMeasurements") or []:
        if not isinstance(am, dict) or not am.get("name") or not isinstance(am.get("hashMap"), dict):
            continue
        for obj, v in am["hashMap"].items():
            try:
                val = float(v)
            except (TypeError, ValueError):
                val = None
            out.append(PmSample(str(h["sourceName"]), "ves", str(am["name"]), str(obj), val, gran, end, False))
    return out


def fault_alarm(source: str, ev: dict) -> Optional[tuple[str, Alarm]]:
    """(notification type in TS 28.532 terms, Alarm) for a VES fault event, or None for other domains."""
    h = _hdr(ev)
    ff = ev.get("faultFields")
    if h["domain"] != "fault" or not isinstance(ff, dict):
        return None
    sev = str(ff.get("eventSeverity") or "INDETERMINATE").upper()
    sev = "CLEARED" if sev == "NORMAL" else sev if sev in SEVERITIES else "INDETERMINATE"
    t = _t(h.get("lastEpochMicrosec")) or _t(h.get("startEpochMicrosec"))
    aid = f"ves:{h['sourceName']}:{ff.get('alarmCondition', '')}:{ff.get('alarmInterfaceA', '')}"
    a = Alarm(source=source, alarm_id=aid, object_instance=str(h["sourceName"]),
              severity=sev, alarm_type=str(ff.get("eventCategory") or ""), probable_cause=str(ff.get("alarmCondition") or ""),
              specific_problem=str(ff.get("specificProblem") or ""), raised=t, changed=t,
              cleared=t if sev == "CLEARED" else None, origin="notification")
    return ("notifyClearedAlarm" if sev == "CLEARED" else "notifyNewAlarm"), a
