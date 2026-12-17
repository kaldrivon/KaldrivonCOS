"""Integration with the standards-derived MOCK producer. These are NOT live interoperability tests."""
import json

import httpx
from prometheus_client.parser import text_string_to_metric_families

from smo_observability.server.app import build
from conftest import FIX

DU = "SubNetwork=Lab,ManagedElement=DU-1"
CU = "SubNetwork=Lab,ManagedElement=CUCP-1"


def samples(rt, name):
    from prometheus_client import generate_latest
    out = []
    for fam in text_string_to_metric_families(generate_latest(rt.registry).decode()):
        for s in fam.samples:
            if s.name == name:
                out.append((s.labels, s.value))
    return out


async def test_discovery_and_alarm_sync(producer, runtime_factory):
    producer.raise_alarm(f"{DU},NRCellDU=1", "CRITICAL")
    producer.raise_alarm(f"{CU}", "MINOR")
    rt = runtime_factory()
    caps = await rt.rediscover()
    assert caps["3gpp-fault-mns"].status == "supported"
    assert caps["3gpp-file-data-reporting-mns"].status == "supported"
    assert caps["tmf639-resource-inventory"].status == "supported"
    await rt.sync_alarms()
    act = {l["severity"]: v for l, v in samples(rt, "smo_alarms_active")}
    assert act["CRITICAL"] == 1 and act["MINOR"] == 1 and act["MAJOR"] == 0
    by_nf = {(l["nf"], l["severity"]): v for l, v in samples(rt, "smo_alarms_active_by_nf")}
    assert by_nf[(DU, "CRITICAL")] == 1          # nf label is the ManagedElement, not the cell DN
    assert {l["severity"]: v for l, v in samples(rt, "smo_alarm_count_reported")}["CRITICAL"] == 1
    # no alarm identifiers in any label
    from prometheus_client import generate_latest
    assert "alarmId" not in generate_latest(rt.registry).decode()
    assert len(rt.sink.events("alarm.new")) == 2
    await rt.client.aclose()


async def test_unauthorized_is_reported(producer, runtime_factory):
    producer.token = "other"
    rt = runtime_factory()
    caps = await rt.rediscover()
    assert caps["3gpp-fault-mns"].status == "unauthorized"
    await rt.client.aclose()


async def test_inventory_tmf639_plus_provmns_allowlist(producer, runtime_factory):
    producer.add_nf(DU, "DU-1", "O-DU")
    producer.add_nf(CU, "CUCP-1", "O-CU-CP", op="disable")
    rt = runtime_factory()
    await rt.rediscover()
    assert await rt.sync_inventory() == 2
    e = rt.inventory.elements[DU]
    assert e.attributes["administrativeState"] == "UNLOCKED"
    assert "secretKey" not in e.attributes                       # allowlist: never collected
    assert ("GET", "/3GPPManagement/ProvMnS/v1800/SubNetwork=Lab/ManagedElement=DU-1") in producer.requests
    ops = {l["nf"]: v for l, v in samples(rt, "smo_managed_element_operational_state")}
    assert ops == {DU: 1.0, CU: 0.0}
    assert rt.capabilities["3gpp-prov-mns"].status == "supported"
    await rt.client.aclose()


async def test_source_down_keeps_inventory_and_marks_provmns_unreachable(producer, runtime_factory):
    producer.add_nf(DU, "DU-1", "O-DU")
    producer.add_nf(CU, "CUCP-1", "O-CU-CP")
    rt = runtime_factory()
    await rt.rediscover()
    assert await rt.sync_inventory() == 2
    up = lambda: {l["interface"]: v for l, v in samples(rt, "smo_interface_up")}            # noqa: E731
    offered = lambda: {l["interface"]: v for l, v in samples(rt, "smo_interface_supported")}  # noqa: E731
    assert up()["3gpp-prov-mns"] == 1 and offered()["3gpp-prov-mns"] == 1
    synced = rt.inventory.last_sync
    producer.unavailable = True
    await rt.rediscover()
    assert await rt.sync_inventory() == 2                         # known network functions kept, not removed
    assert not rt.sink.events("inventory.removed")
    assert rt.inventory.last_sync == synced                       # the list was not read: its age keeps growing
    assert up()["3gpp-prov-mns"] == 0 and offered()["3gpp-prov-mns"] == 0
    assert rt.capabilities["3gpp-prov-mns"].status == "unavailable"
    producer.unavailable = False
    await rt.rediscover()
    assert await rt.sync_inventory() == 2
    assert up()["3gpp-prov-mns"] == 1 and offered()["3gpp-prov-mns"] == 1
    await rt.client.aclose()


async def test_started_while_source_down_reports_down_not_zero(producer, runtime_factory):
    producer.raise_alarm(f"{DU},NRCellDU=1", "CRITICAL")
    producer.unavailable = True
    rt = runtime_factory()
    await rt.rediscover()
    up = {l["interface"]: v for l, v in samples(rt, "smo_interface_up")}
    assert up["3gpp-fault-mns"] == 0 and up["tmf639-resource-inventory"] == 0
    assert samples(rt, "smo_alarms_active") == []                 # never read: no counts, not zeros
    producer.unavailable = False
    await rt.rediscover()
    await rt.sync_alarms()
    act = {l["severity"]: v for l, v in samples(rt, "smo_alarms_active")}
    assert act["CRITICAL"] == 1 and act["MAJOR"] == 0
    await rt.client.aclose()


async def test_pm_files_processed_once(producer, runtime_factory):
    producer.add_file("A20261213.1000+0000-1015+0000_DU-1.xml", (FIX / "pm_measTypes_list.xml").read_bytes())
    producer.add_file("bad.xml", b"<notpm/>")
    rt = runtime_factory()
    await rt.rediscover()
    assert await rt.sync_pm_files() == 1
    assert await rt.sync_pm_files() == 0                          # not fetched twice
    vals = {(l["measurement"], l["object"]): v for l, v in samples(rt, "smo_pm_measurement")}
    assert vals[("DRB.UEThpDl", "GNBDUFunction=1,NRCellDU=1")] == 12500.5
    assert ("DRB.UEThpUl", "GNBDUFunction=1,NRCellDU=2") not in vals   # NIL: no series, not zero
    assert rt.sink.events("pm.file_invalid")
    await rt.client.aclose()


async def test_foreign_file_host_not_followed(producer, runtime_factory):
    rt = runtime_factory()
    try:
        await rt.files.fetch({"fileLocation": "https://evil.example/x.xml"})
        raise AssertionError("expected PermissionError")
    except PermissionError:
        pass
    await rt.client.aclose()


async def test_file_host_rewrite(producer, runtime_factory):
    rt = runtime_factory(pm_files={"rewrite_file_hosts": ["10.9.9.9"]})
    assert rt.files.resolve("https://10.9.9.9:8770/3GPPManagement/files/a.xml") == "https://smo.test/3GPPManagement/files/a.xml"
    assert rt.files.resolve("https://other/x") == "https://other/x"
    await rt.client.aclose()


async def test_subscription_and_notifications_end_to_end(producer, runtime_factory):
    rt = runtime_factory(fault={"subscribe": True, "callback_base_url": "https://connector.test:8080"})
    await rt.rediscover()
    await rt.sync_alarms()
    url = await rt.fault.subscribe(rt.callback_secret)
    (sub,) = producer.subscriptions.values()
    assert sub["consumerReference"] == f"https://connector.test:8080/notifications/3gpp/fault/{rt.callback_secret}"
    assert url.endswith("/subscriptions/" + next(iter(producer.subscriptions)))

    app = build(rt)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://connector.test") as c:
        path = f"/notifications/3gpp/fault/{rt.callback_secret}"
        new = {"href": "x", "notificationId": 1, "notificationType": "notifyNewAlarm", "eventTime": "2026-12-13T10:00:00Z",
               "systemDN": "SMO=1", "alarmId": "77", "objectInstance": f"{DU},NRCellDU=2", "perceivedSeverity": "MAJOR",
               "alarmType": "COMMUNICATIONS_ALARM", "probableCause": "x", "specificProblem": "Cell down"}
        assert (await c.post(path, json=new)).status_code == 204
        assert (await c.post(path, json=new)).status_code == 204       # duplicate
        assert (await c.post("/notifications/3gpp/fault/wrong", json=new)).status_code == 404
        assert (await c.post(path, content=b"{")).status_code == 400
        clr = {**new, "notificationId": 2, "notificationType": "notifyClearedAlarm", "eventTime": "2026-12-13T10:05:00Z",
               "alarmClearedTime": "2026-12-13T10:05:00Z"}
        assert (await c.post(path, json=clr)).status_code == 204
        m = (await c.get("/metrics")).text
    res = {l["result"]: v for l, v in samples(rt, "smo_notifications_received_total")}
    assert res == {"accepted": 2.0, "duplicate": 1.0, "rejected": 1.0, "invalid": 1.0}
    ttc = [v for l, v in samples(rt, "smo_alarm_time_to_clear_seconds_sum")]
    assert ttc == [300.0]
    assert "smo_alarms_active" in m
    await rt.drop_subscription()
    assert producer.subscriptions == {}
    await rt.client.aclose()


async def test_ves_endpoint_basic_auth(tmp_path, producer, runtime_factory):
    pw = tmp_path / "pw"
    pw.write_text("s3cret")
    rt = runtime_factory(ves={"enabled": True, "basic_auth_user": "ves", "basic_auth_password_file": str(pw)})
    app = build(rt)
    body = json.loads((FIX / "ves_measurement.json").read_text())
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://c.test") as c:
        assert (await c.post("/eventListener/v7", json=body)).status_code == 401
        r = await c.post("/eventListener/v7", json=body, auth=("ves", "s3cret"))
        assert r.status_code == 202
        r = await c.post("/eventListener/v7/eventBatch", json={"eventList": [body["event"]]}, auth=("ves", "s3cret"))
        assert r.status_code == 202
        assert (await c.post("/eventListener/v7", json={"nope": 1}, auth=("ves", "s3cret"))).status_code == 400
    vals = {l["measurement"]: v for l, v in samples(rt, "smo_pm_measurement")}
    assert vals == {"RRU.PrbUsedDl": 55.0}
    await rt.client.aclose()


async def test_other_vendor_paths(runtime_factory):
    """A producer that publishes the Fault MnS under another name and version works by configuration only."""
    from mock_producer import MockProducer
    from smo_observability.runtime import Runtime
    from conftest import make_settings, Capture
    p = MockProducer(root="/oss/mns", version="v1", fault_name="fmMnS")
    p.raise_alarm("ManagedElement=gNB-7", "WARNING")
    s = make_settings(source={"mns_root": "https://oss.test/oss/mns", "tmf639_base": None,
                              "paths": {"fault": "fmMnS", "fault_version": "v1", "file_data_reporting_version": "v1",
                                        "provisioning_version": "v1"}})
    rt = Runtime(s, transport=httpx.ASGITransport(app=p.app("https://oss.test")), events=Capture())
    caps = await rt.rediscover()
    assert caps["3gpp-fault-mns"].status == "supported"
    await rt.sync_alarms()
    assert list(rt.alarms.active.values())[0].nf == "ManagedElement=gNB-7"
    await rt.client.aclose()


async def test_standby_exports_no_network_state(producer, runtime_factory):
    producer.raise_alarm(DU)
    rt = runtime_factory(coordination={"mode": "kubernetes-lease"})
    assert rt.leader is False
    await rt.client.aclose()
    assert samples(rt, "smo_alarms_active") == []
    assert samples(rt, "smo_leader") == [({}, 0.0)]


async def test_discovery_waits_out_a_short_rate_limit(producer, runtime_factory):
    """Lab finding 2026-12-16: a 429 at start-up left every interface unused for an hour."""
    producer.rate_limit_next = 1                     # the first probe is refused once, Retry-After: 1
    rt = runtime_factory()
    caps = await rt.rediscover()
    assert all(c.status in ("supported", "not_offered", "not_configured", "pending") for c in caps.values()), \
        {k: c.status for k, c in caps.items()}


async def test_lasting_rate_limit_is_transient_and_rechecked_soon(producer, runtime_factory):
    from smo_observability.discovery.capabilities import TRANSIENT
    producer.rate_limit_next = 100                   # refused on the retry too
    rt = runtime_factory()
    caps = await rt.rediscover()
    limited = [c for c in caps.values() if c.status == "rate_limited"]
    assert limited and all("HTTP 429" in c.detail for c in limited)
    assert "rate_limited" in TRANSIENT and "unavailable" in TRANSIENT and "unauthorized" not in TRANSIENT
    producer.rate_limit_next = 0
    caps = await rt.rediscover()                     # the next round finds them
    assert caps["3gpp-fault-mns"].status == "supported"


async def test_refused_subscription_is_not_an_interface_failure(producer, runtime_factory):
    """Lab finding 2026-12-16: a READ token's refused subscription marked the fault interface down and counted
    authentication failures every minute, although alarm polling worked."""
    import asyncio
    from smo_observability import runtime as rtmod
    from prometheus_client import generate_latest
    producer.read_only = True
    rt = runtime_factory(fault={"subscribe": True, "callback_base_url": "https://c.test"})
    await rt.rediscover()
    await rt.sync_alarms()
    task = asyncio.create_task(rt._subscription_loop())
    for _ in range(50):
        if rt.sink.events("subscription.refused"):
            break
        await asyncio.sleep(0.02)
    rt._stop.set()
    await task
    ev = rt.sink.events("subscription.refused")
    assert ev and ev[0]["http_status"] == 403 and "subscription rights" in ev[0]["hint"]
    text = generate_latest(rt.registry).decode()
    assert 'smo_interface_up{interface="3gpp-fault-mns",source="lab"} 1.0' in text          # polling decides
    assert 'smo_subscription_active{interface="3gpp-fault-mns",source="lab"} 0.0' in text
    assert "smo_authentication_failures_total{" not in text
    assert rtmod.SUBSCRIPTION_REFUSED_RETRY_S >= 600


async def test_ves_values_use_the_inventory_dn(tmp_path, producer, runtime_factory):
    """Lab finding 2026-12-16: VES values (sourceName) and file values (DN) gave one NF two `nf` labels."""
    from smo_observability.models.state import ManagedElement
    pw = tmp_path / "pw"
    pw.write_text("s3cret")
    rt = runtime_factory(ves={"enabled": True, "basic_auth_user": "ves", "basic_auth_password_file": str(pw)})
    body = json.loads((FIX / "ves_measurement.json").read_text())
    name = body["event"]["commonEventHeader"]["sourceName"]
    rt.inventory.replace([ManagedElement(dn="SubNetwork=1,ManagedElement=X", name=name)])
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=build(rt)), base_url="https://c.test") as c:
        assert (await c.post("/eventListener/v7", json=body, auth=("ves", "s3cret"))).status_code == 202
    assert {l["nf"] for l, _ in samples(rt, "smo_pm_measurement")} == {"SubNetwork=1,ManagedElement=X"}
    await rt.client.aclose()
