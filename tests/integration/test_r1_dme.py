"""O-RAN R1 data management and exposure, consumer side, against the MOCK producer (synthetic data)."""
import json

import httpx
import pytest

from conftest import FIX, make_settings
from mock_producer import MockProducer
from smo_observability.runtime import Runtime
from test_runtime_mock_producer import samples

ALARMS = "example.std:alarm-records:1.0.0"
VES = "example.std:ves-events:1.0.0"
OWN = "example.vendor:own-format:1.0.0"


def make(p: MockProducer, types):
    s = make_settings(r1={"enabled": True, "api_root": "https://smo.test/r1", "dme_type_ids": types})
    from conftest import Capture
    sink = Capture()
    rt = Runtime(s, transport=httpx.ASGITransport(app=p.app()), events=sink)
    rt.sink = sink
    return rt


def rec(aid, sev, obj="SubNetwork=1,ManagedElement=du-1"):
    return {"alarmId": aid, "perceivedSeverity": sev, "objectInstance": obj, "alarmType": "COMMUNICATIONS_ALARM",
            "probableCause": "lossOfSignal", "alarmRaisedTime": "2026-12-17T10:00:00Z"}


def test_settings():
    with pytest.raises(ValueError):
        make_settings(r1={"enabled": True})                       # no api_root and no source.url
    with pytest.raises(ValueError):
        make_settings(r1={"enabled": True, "api_root": "http://smo.test/r1"})


async def test_alarm_records_and_ves_measurements_and_jobs_cleaned_up():
    p = MockProducer(offer=("3gpp", "r1"))
    p.dme_types[ALARMS] = [rec("1", "CRITICAL"), rec("2", "MINOR")]
    p.dme_types[VES] = [json.loads((FIX / "ves_measurement.json").read_text())]
    p.dme_types[OWN] = [{"event_type": "ALARM_ACTIVE", "severity": "MAJOR"}]
    rt = make(p, [ALARMS, VES, OWN, "example.std:missing:1.0.0"])
    caps = await rt.rediscover()
    assert caps["r1-dme"].status == "supported"
    assert await rt.sync_r1() == 4
    act = {(l["source"], l["severity"]): v for l, v in samples(rt, "smo_alarms_active")}
    assert act[("lab-r1", "CRITICAL")] == 1 and act[("lab-r1", "MINOR")] == 1
    kinds = {(l["dme_type"], l["kind"]): v for l, v in samples(rt, "smo_r1_items_total")}
    assert kinds[(ALARMS, "alarm_record")] == 2 and kinds[(VES, "ves_event")] == 1 and kinds[(OWN, "unrecognized")] == 1
    assert samples(rt, "smo_pm_series")[0][1] > 0
    assert rt.sink.events("r1.type_not_available") and rt.sink.events("r1.items_unrecognized")
    assert p.dme_jobs == {}                                       # every job deleted again
    p.dme_types[ALARMS] = [rec("2", "MINOR")]                     # alarm 1 cleared on the SMO
    await rt.sync_r1()
    act = {(l["source"], l["severity"]): v for l, v in samples(rt, "smo_alarms_active")}
    assert act[("lab-r1", "CRITICAL")] == 0
    writes = {(m, path.rsplit("/", 1)[0] if m == "DELETE" else path) for m, path in p.requests if m != "GET"}
    assert writes == {("POST", "/r1/data-access/v2/data-jobs"), ("DELETE", "/r1/data-access/v2/data-jobs")}
    await rt.client.aclose()


async def test_not_ready_then_data():
    p = MockProducer(offer=("r1",))
    p.dme_types[ALARMS] = [rec("1", "MAJOR")]
    p.dme_not_ready = 1
    rt = make(p, [ALARMS])
    await rt.rediscover()
    assert await rt.sync_r1() == 1
    await rt.client.aclose()


async def test_pull_uri_on_another_host_is_refused():
    p = MockProducer(offer=("r1",))
    p.dme_types[ALARMS] = [rec("1", "MAJOR")]
    rt = Runtime(make_settings(r1={"enabled": True, "api_root": "https://smo.test/r1", "dme_type_ids": [ALARMS]}),
                 transport=httpx.ASGITransport(app=p.app(base_url="https://evil.test")))
    await rt.rediscover()
    with pytest.raises(PermissionError):
        await rt.sync_r1()
    assert p.dme_jobs == {}
    await rt.client.aclose()


def ves_fault(eid, sev, t):
    return {"event": {"commonEventHeader": {"domain": "fault", "eventId": eid, "eventName": "Fault_du_lossOfSignal",
                                            "sourceName": "du-1", "sequence": 0, "priority": "High",
                                            "reportingEntityName": "du-1", "startEpochMicrosec": t,
                                            "lastEpochMicrosec": t, "version": "4.1", "vesEventListenerVersion": "7.2.1"},
                      "faultFields": {"faultFieldsVersion": "4.0", "alarmCondition": "lossOfSignal",
                                      "eventSeverity": sev, "specificProblem": "LOS", "eventSourceType": "DU",
                                      "vfStatus": "Active"}}}


async def test_repeated_ves_events_are_used_once():
    """A one-time answer of an event log repeats earlier events: each VES event is used once (synthetic data)."""
    p = MockProducer(offer=("r1",))
    meas = json.loads((FIX / "ves_measurement.json").read_text())
    p.dme_types[VES] = [meas, ves_fault("f-1", "MAJOR", 1_766_000_000_000_000)]
    rt = make(p, [VES])
    await rt.rediscover()
    await rt.sync_r1()
    series = samples(rt, "smo_pm_series")[0][1]
    act = {(l["source"], l["severity"]): v for l, v in samples(rt, "smo_alarms_active")}
    assert act[("lab-r1", "MAJOR")] == 1
    p.dme_types[VES] = [meas, ves_fault("f-1", "MAJOR", 1_766_000_000_000_000),
                        ves_fault("f-2", "NORMAL", 1_766_000_060_000_000)]     # the next answer: old events + a clear
    await rt.sync_r1()
    kinds = {l["kind"]: v for l, v in samples(rt, "smo_r1_items_total")}
    assert kinds["ves_event"] == 3 and kinds["already_seen"] == 2
    assert samples(rt, "smo_pm_series")[0][1] == series
    act = {(l["source"], l["severity"]): v for l, v in samples(rt, "smo_alarms_active")}
    assert act.get(("lab-r1", "MAJOR"), 0) == 0
    await rt.client.aclose()


async def test_alarm_records_win_over_ves_faults():
    """With an alarm-record type answering, the R1 alarm set is those records; VES faults do not change it."""
    p = MockProducer(offer=("r1",))
    p.dme_types[VES] = [ves_fault("f-1", "CRITICAL", 1_766_000_000_000_000)]
    p.dme_types[ALARMS] = [rec("1", "MINOR")]
    rt = make(p, [VES, ALARMS])
    await rt.rediscover()
    await rt.sync_r1()
    act = {(l["source"], l["severity"]): v for l, v in samples(rt, "smo_alarms_active")}
    assert act[("lab-r1", "MINOR")] == 1 and act.get(("lab-r1", "CRITICAL"), 0) == 0
    await rt.client.aclose()
