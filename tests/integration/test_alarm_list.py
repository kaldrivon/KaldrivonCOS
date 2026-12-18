"""TS 28.111 alarm list read with the Provisioning MnS (Rel-18 onwards, O-RAN R1 fault management), against the
MOCK producer (synthetic data)."""
import os

import httpx
import pytest

from conftest import make_settings
from test_runtime_mock_producer import samples
from mock_producer import MockProducer
from smo_observability.adapters.threegpp.alarmlist import alarm_list_dn, records_of
from smo_observability.configuration.settings import Settings
from smo_observability.discovery.resolve import resolve

DU = "SubNetwork=1,ManagedElement=du-1"


def test_alarm_list_dn():
    assert alarm_list_dn("SubNetwork=1") == "SubNetwork=1,AlarmList=1"
    assert alarm_list_dn("SubNetwork=1, AlarmList=7") == "SubNetwork=1,AlarmList=7"


def test_records_of_forms():
    rec = {"alarmId": "5", "perceivedSeverity": "MAJOR"}
    assert records_of({"id": "1", "attributes": {"alarmRecords": {"5": rec}}}) == {"5": rec}
    assert records_of({"alarmRecords": [rec]}) == {"5": rec}
    assert records_of({"attributes": {"numOfAlarmRecords": 0}}) == {}
    with pytest.raises(ValueError):
        records_of({"attributes": {"something": 1}})


def test_settings_need_dn_and_no_subscription():
    with pytest.raises(ValueError):
        make_settings(fault={"interface": "3gpp-alarm-list"})
    with pytest.raises(ValueError):
        make_settings(fault={"interface": "3gpp-alarm-list", "alarm_list_dn": "SubNetwork=1", "subscribe": True,
                             "callback_base_url": "https://conn.test"})


async def test_alarm_list_collects_and_reconciles(producer, runtime_factory):
    producer.add_nf(DU, "DU-1", "O-DU")
    a1 = producer.raise_alarm(f"{DU},NRCellDU=1", "CRITICAL")
    producer.raise_alarm(f"{DU},NRCellDU=2", "MINOR")
    producer.raise_alarm("SubNetwork=2,ManagedElement=x", "MAJOR")       # outside the list's DN
    rt = runtime_factory(fault={"interface": "3gpp-alarm-list", "alarm_list_dn": "SubNetwork=1"})
    await rt.rediscover()
    assert rt.capabilities["3gpp-alarm-list"].status == "supported"
    await rt.sync_alarms()
    act = {l["severity"]: v for l, v in samples(rt, "smo_alarms_active")}
    assert act["CRITICAL"] == 1 and act["MINOR"] == 1 and act["MAJOR"] == 0
    producer.clear_alarm(a1)
    await rt.sync_alarms()
    act = {l["severity"]: v for l, v in samples(rt, "smo_alarms_active")}
    assert act["CRITICAL"] == 0
    assert all(m == "GET" for m, _ in producer.requests)                 # read only
    assert any("/ProvMnS/v1800/SubNetwork=1/AlarmList=1" in p for _, p in producer.requests)
    await rt.client.aclose()


async def test_auto_picks_alarm_list_on_a_rel18_system():
    os.environ["SMO_TEST_TOKEN"] = "test-token"
    s = Settings.model_validate({"source": {"id": "lab", "url": "https://smo.test:8770", "token_env": "SMO_TEST_TOKEN"},
                                 "fault": {"alarm_list_dn": "SubNetwork=1"}})
    p = MockProducer(offer=("3gpp-rel18",))
    r = await resolve(s, httpx.ASGITransport(app=p.app()))
    assert r.fault_interface == "3gpp-alarm-list"
    assert r.statuses["3gpp-fault-mns"] == "not_offered" and r.statuses["3gpp-alarm-list"] == "supported"
    assert "mns_root" not in r.dropped


async def test_auto_keeps_fault_mns_when_both_are_offered():
    os.environ["SMO_TEST_TOKEN"] = "test-token"
    s = Settings.model_validate({"source": {"id": "lab", "url": "https://smo.test:8770", "token_env": "SMO_TEST_TOKEN"},
                                 "fault": {"alarm_list_dn": "SubNetwork=1"}})
    r = await resolve(s, httpx.ASGITransport(app=MockProducer().app()))
    assert r.fault_interface == "3gpp-fault-mns"
