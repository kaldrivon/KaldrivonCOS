"""Behaviour added for producers like MiniSMO 0.7.2 (mock producer, synthetic data; live results in TEST-REPORT)."""
from datetime import datetime, timedelta, timezone

import httpx

from smo_observability.adapters.tmforum.tmf639 import _place, _point
from smo_observability.models.alarm import Alarm
from smo_observability.reconciliation.alarm_store import AlarmStore
from smo_observability.server.app import build
from test_runtime_mock_producer import samples

T0 = datetime(2026, 12, 13, 10, tzinfo=timezone.utc)


async def test_enumerate_managed_elements_from_subnetwork(producer, runtime_factory):
    producer.add_nf("SubNetwork=Lab,ManagedElement=DU-1", "DU-1", "O-DU")
    producer.add_nf("SubNetwork=Lab,MeContext=East,ManagedElement=RU-7", "RU-7", "O-RU", op="disable")
    producer.resources.clear()                              # a 3GPP-only producer: no TMF639 data
    rt = runtime_factory(source={"tmf639_base": None}, inventory={"container_dns": ["SubNetwork=Lab"]})
    await rt.rediscover()
    assert await rt.sync_inventory() == 2
    assert set(rt.inventory.elements) == {"SubNetwork=Lab,ManagedElement=DU-1",
                                          "SubNetwork=Lab,MeContext=East,ManagedElement=RU-7"}
    ru = rt.inventory.elements["SubNetwork=Lab,MeContext=East,ManagedElement=RU-7"]
    assert ru.operational_state == "DISABLED" and "secretKey" not in ru.attributes
    gets = [p for m, p in producer.requests if "ProvMnS" in p]
    assert gets == ["/3GPPManagement/ProvMnS/v1800/SubNetwork=Lab"]       # one scoped read, no per-NF reads
    await rt.client.aclose()


async def test_coordinates_to_location_metric(producer, runtime_factory):
    producer.add_nf("ManagedElement=DU-1", "DU-1", "O-DU", lat=45.0, lon=-75.0)
    producer.add_nf("ManagedElement=DU-2", "DU-2", "O-DU")
    rt = runtime_factory()
    await rt.rediscover()
    await rt.sync_inventory()
    loc = samples(rt, "smo_managed_element_location")
    assert loc == [({"source": "lab", "nf": "ManagedElement=DU-1", "name": "DU-1", "latitude": "45.000000",
                     "longitude": "-75.000000"}, 1.0)]
    await rt.client.aclose()


def test_point_parsing_rules():
    gl = {"@type": "GeographicLocation", "geometryType": "point", "spatialRef": "WGS84", "geometry": [{"x": "1", "y": "2"}]}
    assert _point({"place": gl}) == (1.0, 2.0)
    assert _point({"place": [{"@type": "GeographicSite", "name": "x"}, gl]}) == (1.0, 2.0)
    assert _point({"place": {**gl, "spatialRef": "ETRS89"}}) == (None, None)       # other datum: not guessed
    assert _point({"place": {**gl, "geometry": [{"x": "95", "y": "2"}]}}) == (None, None)
    assert _point({"place": {**gl, "geometryType": "polygon"}}) == (None, None)
    site = {"id": "Barrie", "href": "/s", "name": "Barrie", "role": "site", "@type": "GeographicSite",
            "place": [{**gl, "geometry": [{"x": "44.389000", "y": "-79.690000"}]}]}       # MiniSMO N85 with a site
    assert _point({"place": site}) == (44.389, -79.69)
    assert _place({"place": site}) == "Barrie"
    assert _point({"place": {"id": "Barrie", "@referredType": "GeographicSite"}}) == (None, None)   # reference only


def test_late_clear_and_late_raise_are_not_duplicates():
    ev = []
    s = AlarmStore("lab", lambda k, a, r: ev.append((k, r)))
    a = Alarm("lab", "5", "ManagedElement=A", "MAJOR", raised=T0, changed=T0)
    s.reconcile([a])
    s.reconcile([])                                                   # poll saw the clear first
    assert s.notify("notifyClearedAlarm", {"alarmId": "5", "eventTime": (T0 + timedelta(minutes=1)).isoformat()}) == "late"
    assert s.notify("notifyClearedAlarm", {"alarmId": "5", "eventTime": (T0 + timedelta(minutes=2)).isoformat()}) == "duplicate"
    b = Alarm("lab", "6", "ManagedElement=A", "MINOR", raised=T0, changed=T0)
    s.reconcile([b])                                                  # poll saw the raise first
    assert s.notify("notifyNewAlarm", {"alarmId": "6", "eventTime": T0.isoformat(), "perceivedSeverity": "MINOR",
                                       "specificProblem": ""}) == "late"
    assert s.stats["late"] == 2 and ev.count(("new", "notification")) == 0


async def test_alarm_list_rebuilt_triggers_reconcile(producer, runtime_factory):
    rt = runtime_factory()
    app = build(rt)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://c.test") as c:
        r = await c.post(f"/notifications/3gpp/fault/{rt.callback_secret}",
                         json={"notificationType": "notifyAlarmListRebuilt", "eventTime": T0.isoformat(),
                               "reason": "managed element removed"})
        assert r.status_code == 204
    assert rt._reconcile_now.is_set()
    assert rt.sink.events("alarm.list_rebuilt")
    await rt.client.aclose()


async def test_subscribe_falls_back_when_list_rebuilt_not_offered(producer, runtime_factory):
    producer.supported_types.discard("notifyAlarmListRebuilt")
    rt = runtime_factory(fault={"subscribe": True, "callback_base_url": "https://c.test"})
    await rt.fault.subscribe(rt.callback_secret)
    (sub,) = producer.subscriptions.values()
    assert "notifyAlarmListRebuilt" not in sub["filter"]["notificationTypes"]
    assert rt.fault.notification_types == rt.fault.CORE_TYPES
    await rt.client.aclose()


async def test_subscribe_asks_for_list_rebuilt_when_offered(producer, runtime_factory):
    rt = runtime_factory(fault={"subscribe": True, "callback_base_url": "https://c.test"})
    await rt.fault.subscribe(rt.callback_secret)
    (sub,) = producer.subscriptions.values()
    assert "notifyAlarmListRebuilt" in sub["filter"]["notificationTypes"]
    await rt.client.aclose()
