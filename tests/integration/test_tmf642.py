"""TMF642 alarm source against the MOCK producer (synthetic data; not live)."""
import httpx

from smo_observability.adapters.tmforum.tmf642 import event_to_notification, to_alarm
from smo_observability.server.app import build

TMF = {"source": {"tmf642_base": "https://smo.test/tmf-api/alarm/v4"}, "fault": {"interface": "tmf642-alarm-management"}}


def test_mapping():
    a = to_alarm("lab", {"id": 5, "perceivedSeverity": "major", "state": "raised", "ackState": "acknowledged",
                         "alarmType": "equipmentAlarm", "alarmedObject": {"id": "ManagedElement=A,X=1"},
                         "alarmRaisedTime": "2026-12-13T10:00:00Z"})
    assert (a.alarm_id, a.severity, a.ack_state, a.alarm_type, a.nf) == ("5", "MAJOR", "ACKNOWLEDGED", "EQUIPMENT_ALARM",
                                                                         "ManagedElement=A")
    assert to_alarm("lab", {"id": "6", "perceivedSeverity": "major", "state": "cleared"}).severity == "CLEARED"
    assert to_alarm("lab", {"perceivedSeverity": "major"}) is None


def test_event_mapping():
    alarm = {"id": "7", "perceivedSeverity": "minor", "state": "raised", "ackState": "unacknowledged",
             "alarmedObject": {"id": "ManagedElement=B"}}
    nt, b = event_to_notification({"eventId": "e1", "eventTime": "2026-12-13T10:00:00Z", "eventType": "AlarmCreateEvent",
                                   "event": {"alarm": alarm}})
    assert nt == "notifyNewAlarm" and b["objectInstance"] == "ManagedElement=B" and b["notificationId"] == "e1"
    nt, _ = event_to_notification({"eventType": "AlarmStateChangeEvent", "event": {"alarm": {**alarm, "state": "cleared"}}})
    assert nt == "notifyClearedAlarm"
    nt, _ = event_to_notification({"eventType": "AlarmAttributeValueChangeEvent",
                                   "event": {"alarm": {**alarm, "ackState": "acknowledged"}}})
    assert nt == "notifyAckStateChanged"
    assert event_to_notification({"eventType": "Other", "event": {"alarm": alarm}}) is None
    assert event_to_notification({"eventType": "AlarmCreateEvent", "event": {}}) is None


async def test_tmf642_list_skips_cleared_history(producer, runtime_factory):
    keep = producer.raise_alarm("ManagedElement=DU-1", "CRITICAL")
    gone = producer.raise_alarm("ManagedElement=DU-1", "MINOR")
    producer.clear_alarm(gone)
    rt = runtime_factory(**TMF)
    caps = await rt.rediscover()
    assert caps["tmf642-alarm-management"].status == "supported"
    await rt.sync_alarms()
    assert set(rt.alarms.active) == {keep}
    assert rt.alarms.active[keep].nf == "ManagedElement=DU-1"
    await rt.client.aclose()


async def test_tmf642_hub_and_events_end_to_end(tmp_path, producer, runtime_factory):
    rt = runtime_factory(source=TMF["source"], fault={**TMF["fault"], "subscribe": True,
                                                      "callback_base_url": "https://c.test"}, state_dir=str(tmp_path))
    await rt.rediscover()
    url = await rt.fault.subscribe(rt.callback_secret)
    (hub,) = producer.hubs.values()
    assert hub["callback"] == f"https://c.test/notifications/tmf642/{rt.callback_secret}"
    assert hub["query"].startswith("eventType=AlarmCreateEvent")
    assert rt.fault.owns(url)
    app = build(rt)
    alarm = {"id": "9", "perceivedSeverity": "major", "state": "raised", "ackState": "unacknowledged",
             "alarmedObject": {"id": "ManagedElement=RU-1"}, "alarmRaisedTime": "2026-12-13T10:00:00Z"}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://c.test") as c:
        path = f"/notifications/tmf642/{rt.callback_secret}"
        ev = {"eventId": "a", "eventTime": "2026-12-13T10:00:00Z", "eventType": "AlarmCreateEvent", "event": {"alarm": alarm}}
        assert (await c.post(path, json=ev)).status_code == 204
        assert rt.alarms.active["9"].nf == "ManagedElement=RU-1"
        clr = {"eventId": "b", "eventTime": "2026-12-13T10:02:00Z", "eventType": "AlarmStateChangeEvent",
               "event": {"alarm": {**alarm, "state": "cleared", "alarmClearedTime": "2026-12-13T10:02:00Z"}}}
        assert (await c.post(path, json=clr)).status_code == 204
        assert (await c.post(path, json={"eventType": "nope"})).status_code == 204
        assert (await c.post("/notifications/3gpp/fault/" + rt.callback_secret, json=ev)).status_code == 404
    assert "9" not in rt.alarms.active
    res = {l: v for l, v in [(s.labels["result"], s.value) for s in rt.m.notifications.collect()[0].samples
                             if s.name.endswith("_total")]}
    assert res == {"accepted": 2.0, "invalid": 1.0}
    await rt.drop_subscription()
    assert producer.hubs == {}
    await rt.client.aclose()


def test_guard_allows_only_hub_lifecycle():
    import pytest
    from conftest import make_settings
    from smo_observability.adapters.tmforum.tmf642 import Tmf642Alarms
    from smo_observability.security.http import GuardedClient, WriteRefused
    s = make_settings(**{**TMF, "fault": {**TMF["fault"], "subscribe": True, "callback_base_url": "https://c.test"}})
    c = GuardedClient(s.source, Tmf642Alarms.write_patterns(s), transport=httpx.MockTransport(lambda r: httpx.Response(200)))
    import asyncio

    async def go():
        for m, u in (("PATCH", "/tmf-api/alarm/v4/alarm/1"), ("POST", "/tmf-api/alarm/v4/ackAlarms"),
                     ("POST", "/tmf-api/alarm/v4/clearAlarms")):
            with pytest.raises(WriteRefused):
                await c.request(m, "https://smo.test" + u)
        assert (await c.request("POST", "https://smo.test/tmf-api/alarm/v4/hub")).status_code == 200
        assert (await c.request("DELETE", "https://smo.test/tmf-api/alarm/v4/hub/3")).status_code == 200
        await c.aclose()
    asyncio.run(go())


def test_settings_require_tmf642_base():
    import pytest
    from pydantic import ValidationError
    from conftest import make_settings
    with pytest.raises(ValidationError):
        make_settings(fault={"interface": "tmf642-alarm-management"})
