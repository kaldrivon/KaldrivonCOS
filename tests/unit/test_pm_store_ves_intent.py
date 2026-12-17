import json
from datetime import datetime, timezone

from smo_observability.adapters.threegpp.intent import parse_report
from smo_observability.adapters.ves import receiver as ves
from smo_observability.collection.pm_xml import PmSample
from smo_observability.configuration.settings import CardinalityConfig
from smo_observability.models.state import PmStore
from conftest import FIX

T = datetime(2026, 12, 13, 10, 15, tzinfo=timezone.utc)


def smp(obj, meas="RRU.PrbUsedDl", v=1.0, t=T):
    return PmSample("ManagedElement=A", "x", meas, obj, v, 900, t, False)


def test_series_cap_and_allowlist_and_missing():
    st = PmStore(CardinalityConfig(max_pm_series=100, measurement_allowlist=["RRU.*", "DRB.UEThpDl"]), 900)
    st.add([smp(f"ManagedElement=A,NRCellDU={i}") for i in range(150)])
    assert len(st.points) == 100 and st.dropped_series == 50
    st.add([smp("ManagedElement=A", meas="RRC.ConnMean")])
    assert st.filtered == 1
    st.add([smp("ManagedElement=A", meas="DRB.UEThpDl", v=None)])
    assert st.unavailable == 1
    assert ("ManagedElement=A", "NRCellDU=0") != list(st.points)[0][2]
    assert list(st.points)[0][2] == "NRCellDU=0"          # object label relative to the NF


def test_per_object_off_keeps_nf_level_only():
    st = PmStore(CardinalityConfig(max_pm_series=100, pm_per_object=False), 900)
    st.add([smp("ManagedElement=A,NRCellDU=1"), smp("ManagedElement=A")])
    assert list(st.points) == [("ManagedElement=A", "RRU.PrbUsedDl", "", 900)]


def test_older_period_does_not_overwrite():
    st = PmStore(CardinalityConfig(), 900)
    st.add([smp("ManagedElement=A", v=5)])
    st.add([smp("ManagedElement=A", v=1, t=T.replace(minute=0))])
    assert next(iter(st.points.values())).value == 5


def test_ves_measurement():
    body = json.loads((FIX / "ves_measurement.json").read_text())
    (ev,) = ves.events_of(body)
    s = ves.measurement_samples(ev)
    assert [(x.measurement, x.value) for x in s] == [("RRU.PrbUsedDl", 55.0), ("DRB.UEThpDl", None)]
    assert s[0].granularity_s == 900 and s[0].managed_element == "ManagedElement=DU-1"


def test_ves_rejects_bad_bodies():
    import pytest
    for b in ({}, {"event": 1}, {"eventList": [1]}, []):
        with pytest.raises(ves.VesError):
            for ev in ves.events_of(b):
                ves.measurement_samples(ev)
    with pytest.raises(ves.VesError):
        ves.measurement_samples({"commonEventHeader": {"domain": "measurement"}})


def test_ves_fault_mapping():
    ev = {"commonEventHeader": {"domain": "fault", "sourceName": "ManagedElement=RU-1", "lastEpochMicrosec": 1765620000000000},
          "faultFields": {"alarmCondition": "lossOfSignal", "eventSeverity": "NORMAL", "specificProblem": "x",
                          "faultFieldsVersion": "4.0", "vfStatus": "Active", "eventSourceType": "O-RU"}}
    nt, a = ves.fault_alarm("lab-ves", ev)
    assert nt == "notifyClearedAlarm" and a.severity == "CLEARED" and a.object_instance == "ManagedElement=RU-1"


def test_intent_report():
    st = parse_report("SubNetwork=Lab,IntentHandlingFunction=1,IntentReport=7",
                      json.loads((FIX / "intent_report.json").read_text()))
    assert st.status == "NOT_FULFILLED" and st.intent.endswith("Intent=7")
    assert [(t.target, t.status, t.achieved) for t in st.targets] == [("DLThptPerUE", "NOT_FULFILLED", 18.5),
                                                                      ("RANLatency", "FULFILLED", 7.0)]


def test_intent_report_stage3_spelling():
    body = {"attributes": {"intentFulfilmentReport": {"intentFulfilmentInfo": {"fulfilmentStatus": "FULFILLED"},
            "expectationFulfilmentResult": [{"expectaitonId": "e", "targetFulfilmentResult": [
                {"targetName": "t", "targetFulfilmentInfo": {"fulfilmentStatus": "FULFILLED"}}]}]}}}
    st = parse_report("X=1", body)
    assert st.targets[0].expectation == "e" and st.targets[0].status == "FULFILLED"
