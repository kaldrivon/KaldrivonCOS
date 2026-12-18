"""notifyFileReady subscription and TS 28.532 streaming against the MOCK producer and synthetic stream units
(not live interoperability tests)."""
import asyncio
import struct
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
from starlette.testclient import TestClient

from smo_observability.adapters.threegpp import streaming as sm
from smo_observability.security.http import WriteRefused
from smo_observability.server.app import build

FIX = Path(__file__).parent.parent / "fixtures"
FILE = "A20261215.1000+0000-1005+0000_DU-1.xml"


# ------------------------------------------------------------------ notifyFileReady
async def test_file_subscription_create_and_delete(producer, runtime_factory):
    rt = runtime_factory(fault={"callback_base_url": "https://c.test"}, pm_files={"subscribe": True})
    url = await rt.files.subscribe(rt.files_secret)
    assert url.endswith("/fileDataReportingMnS/v1800/subscriptions/1") or "/subscriptions/" in url
    sub = next(iter(producer.file_subscriptions.values()))
    assert sub["consumerReference"] == f"https://c.test/notifications/3gpp/files/{rt.files_secret}"
    await rt.drop_file_subscription()
    assert producer.file_subscriptions == {}
    assert rt.sink.events("subscription.deleted")[0]["interface"] == "3gpp-file-data-reporting-mns"


async def test_file_subscription_writes_need_the_option(runtime_factory):
    rt = runtime_factory()                                        # pm_files.subscribe off
    with pytest.raises(WriteRefused):
        await rt.client.request("POST", "https://smo.test/3GPPManagement/fileDataReportingMnS/v1800/subscriptions",
                                json={"consumerReference": "https://c.test/x"})


async def test_file_ready_fetches_the_announced_file_once(producer, runtime_factory):
    producer.add_file(FILE, (FIX / "pm_measTypes_list.xml").read_bytes())
    rt = runtime_factory(fault={"callback_base_url": "https://c.test"}, pm_files={"subscribe": True})
    app = build(rt, metrics_routes=False, callback_routes=True)
    note = {"notificationType": "notifyFileReady", "eventTime": "2026-12-15T10:05:10Z",
            "fileInfoList": [{"fileLocation": f"https://smo.test/3GPPManagement/files/{FILE}",
                              "fileSize": 100, "fileDataType": "Performance", "fileCompression": "No"}]}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://c.test") as c:
        bad = await c.post("/notifications/3gpp/files/wrong", json=note)
        assert bad.status_code == 404
        r = await c.post(f"/notifications/3gpp/files/{rt.files_secret}", json=note)
        assert r.status_code == 204
        await asyncio.gather(*list(rt._tasks))
        r = await c.post(f"/notifications/3gpp/files/{rt.files_secret}", json=note)   # duplicate announcement
        await asyncio.gather(*list(rt._tasks))
    processed = rt.sink.events("pm.file_processed")
    assert len(processed) == 1 and processed[0]["via"] == "notification" and processed[0]["kept"] > 0
    assert len(rt.pm.points) > 0
    assert await rt.sync_pm_files() == 0                      # the later listing does not fetch it again


async def test_file_ready_ignores_other_data_types(runtime_factory):
    rt = runtime_factory(fault={"callback_base_url": "https://c.test"}, pm_files={"subscribe": True})
    from smo_observability.adapters.threegpp.filedata import FileDataReporting
    assert FileDataReporting.ready_files({"notificationType": "notifyFileReady", "fileInfoList": [
        {"fileLocation": "https://smo.test/a.json", "fileDataType": "Analytics"}]}) == []
    assert FileDataReporting.ready_files({"notificationType": "notifyNewAlarm"}) == []


def test_pm_subscribe_needs_callback_base():
    from conftest import make_settings
    with pytest.raises(ValueError):
        make_settings(pm_files={"subscribe": True})


# ------------------------------------------------------------------ streaming: a minimal proto3 encoder (test side)
def _v(n):
    if n < 0:
        n += 1 << 64
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        out.append(b | (0x80 if n else 0))
        if not n:
            return bytes(out)


def _k(f, w):
    return _v((f << 3) | w)


def _ld(f, b):
    return _k(f, 2) + _v(len(b)) + b


def info_unit(sid, dn, metrics):
    info = _ld(1, b"PERFORMANCE") + _ld(2, b"GPB") + _k(3, 0) + _v(sid) + _ld(4, dn.encode()) + _ld(5, ",".join(metrics).encode())
    return _k(1, 0) + _v(1) + _ld(2, _ld(1, info))


def mv(v):
    if v is None:
        return b""
    if isinstance(v, int):
        return _k(1, 0) + _v(v)
    return _k(2, 1) + struct.pack("<d", v)


def data_unit(sid, end, values):
    ts = _k(1, 0) + _v(int(end.timestamp()))
    data = _k(1, 0) + _v(sid) + _ld(2, ts) + b"".join(_ld(3, mv(v)) for v in values)
    return _ld(2, _ld(2, data))


def pdsus(*units):
    return b"".join(_ld(1, u) for u in units)


DN = "SubNetwork=DEMO,MeContext=O-DU,ManagedElement=O-DU-1,GNBDUFunction=1,NRCellDU=1"
END = datetime(2026, 12, 15, 10, 5, tzinfo=timezone.utc)


def test_decoder_reads_info_and_data_units():
    units = sm.decode_pdsus(pdsus(info_unit(7, DN, ["DRB.UEThpDl", "RRU.PrbUsedDl", "DRB.EstabAtt"]),
                                  data_unit(7, END, [123.5, 40, None])))
    assert isinstance(units[0], sm.Info) and units[0].metrics == ["DRB.UEThpDl", "RRU.PrbUsedDl", "DRB.EstabAtt"]
    assert isinstance(units[1], sm.Data) and units[1].values == [123.5, 40.0, None] and units[1].end == END


def test_decoder_rejects_truncated_frames():
    with pytest.raises(sm.StreamError):
        sm.decode_pdsus(pdsus(info_unit(7, DN, ["a"]))[:-3])


def test_negative_int64_values():
    units = sm.decode_pdsus(pdsus(info_unit(1, DN, ["x"]), data_unit(1, END, [-5])))
    assert units[1].values == [-5.0]


def test_connection_request_both_namings():
    s = {"streamId": "7", "streamType": "PERFORMANCE", "serializationFormat": "GPB",
         "additionalInfo": {"measObjDn": DN, "performanceMetrics": ["a"]}}
    assert sm.streams_of({"producer": "SubNetwork=DEMO", "streams": [s]})[0] == "SubNetwork=DEMO"
    assert sm.streams_of({"producerId": "x", "streamInfoList": [s]})[1][0]["streamId"] == "7"
    with pytest.raises(sm.StreamError):
        sm.streams_of({"producer": "x", "streams": [{**s, "serializationFormat": "JSON"}]})


def test_stream_end_to_end_over_websocket(runtime_factory, tmp_path):
    rt = runtime_factory(fault={"callback_base_url": "https://c.test"}, streaming={"enabled": True},
                         state_dir=str(tmp_path))
    target = rt.stream_target()
    assert target.startswith("https://c.test/streaming/") and target.endswith("/StreamingDataReportingMnS/v1800")
    app = build(rt, metrics_routes=False, callback_routes=True)
    path = target.removeprefix("https://c.test")
    with TestClient(app, base_url="https://c.test") as c:
        assert c.post(path.replace(rt.stream_secret, "wrong") + "/connections",
                      json={"producer": "x", "streams": [{"streamId": "1"}]}).status_code == 404
        r = c.post(path + "/connections", json={"producer": "SubNetwork=DEMO", "streams": [
            {"streamId": "7", "streamType": "PERFORMANCE", "serializationFormat": "GPB",
             "additionalInfo": {"measObjDn": DN, "performanceMetrics": ["DRB.UEThpDl", "RRU.PrbUsedDl"]}}]})
        assert r.status_code == 201
        loc = r.headers["location"]
        with c.websocket_connect(loc) as ws:
            ws.send_bytes(pdsus(info_unit(7, DN, ["DRB.UEThpDl", "RRU.PrbUsedDl"])))
            ws.send_bytes(pdsus(data_unit(7, END, [123.5, 40])))
            ws.send_bytes(pdsus(data_unit(7, END + timedelta(seconds=300), [125.0, 41])))
            ws.send_bytes(pdsus(data_unit(99, END, [1])))          # a stream nobody announced
            ws.send_bytes(b"\xff\xff")                              # garbage: counted, connection stays
    keys = {(k[1], k[2], k[3]) for k in rt.pm.points}
    assert ("DRB.UEThpDl", "GNBDUFunction=1,NRCellDU=1", 300) in keys
    assert ("RRU.PrbUsedDl", "GNBDUFunction=1,NRCellDU=1", 300) in keys
    assert not any(k[3] == 0 for k in rt.pm.points)            # no series without granularity
    assert rt.pm.points[("SubNetwork=DEMO,MeContext=O-DU,ManagedElement=O-DU-1", "DRB.UEThpDl",
                         "GNBDUFunction=1,NRCellDU=1", 300)].value == 125.0
    assert rt.sink.events("stream.disconnected")[0]["units"] == 4
    assert rt.stream_connections == {}


def test_stream_target_survives_restart(runtime_factory, tmp_path):
    a = runtime_factory(fault={"callback_base_url": "https://c.test"}, streaming={"enabled": True}, state_dir=str(tmp_path))
    b = runtime_factory(fault={"callback_base_url": "https://c.test"}, streaming={"enabled": True}, state_dir=str(tmp_path))
    assert a.stream_target() == b.stream_target()
    assert oct((tmp_path / "stream-target-lab.secret").stat().st_mode)[-3:] == "600"


def test_nf_label_uses_mecontext_when_there_is_no_managed_element():
    from smo_observability.models.alarm import managed_element
    assert managed_element("SubNetwork=DEMO,MeContext=O-DU,GNBDUFunction=1,NRCellDU=1") == "SubNetwork=DEMO,MeContext=O-DU"
    assert managed_element("SubNetwork=DEMO,MeContext=O-DU,ManagedElement=X,GNBDUFunction=1") == \
        "SubNetwork=DEMO,MeContext=O-DU,ManagedElement=X"


def test_granularity_learnt_across_connections():
    mem = sm.StreamMemory()
    info = sm.Info(7, DN, ["a"])
    c1 = sm.Connection("c1", "SubNetwork=DEMO", 10, mem)
    assert c1.samples([info, sm.Data(7, END, [1.0])]) == []                     # held: granularity unknown
    c2 = sm.Connection("c2", "SubNetwork=DEMO", 10, mem)                         # producer reconnects
    out = c2.samples([info, sm.Data(7, END + timedelta(seconds=300), [2.0])])
    assert [(s.value, s.granularity_s) for s in out] == [(1.0, 300), (2.0, 300)]


def test_servers_do_not_ping_stream_producers():
    from smo_observability.main import NO_WS_PING
    assert NO_WS_PING == {"ws_ping_interval": None, "ws_ping_timeout": None}


def test_missing_stream_secret_file_is_an_error_message(runtime_factory, tmp_path):
    import pytest
    with pytest.raises(ValueError, match="missing, empty or shorter"):
        runtime_factory(fault={"callback_base_url": "https://c.test"},
                        streaming={"enabled": True, "path_token_file": str(tmp_path / "nope.secret")},
                        state_dir=str(tmp_path))


async def test_stream_counters_show_zero_before_the_first_connection(runtime_factory, tmp_path):
    from prometheus_client import generate_latest
    rt = runtime_factory(fault={"callback_base_url": "https://c.test"}, streaming={"enabled": True}, state_dir=str(tmp_path))
    await rt.start()
    try:
        text = generate_latest(rt.registry).decode()
    finally:
        await rt.stop()
    assert 'smo_stream_connections{source="lab"} 0.0' in text
    assert 'smo_stream_units_total{result="data",source="lab"} 0.0' in text


async def test_capabilities_report_a_failing_interface_until_it_recovers(runtime_factory):
    import ssl
    from smo_observability.server.app import build
    rt = runtime_factory()
    await rt.rediscover()
    iface = next(k for k, c in rt.capabilities.items() if c.status == "supported")
    err = httpx.ConnectError("boom")
    err.__cause__ = ssl.SSLCertVerificationError("certificate verify failed")
    rt._fail(iface, err)                          # e.g. the producer's certificate changed
    with TestClient(build(rt, callback_routes=False)) as c:
        got = c.get("/capabilities").json()["interfaces"][iface]
    assert got["status"] == "tls_error" and got["detail"].startswith("latest collection:")
    rt._ok(iface)
    with TestClient(build(rt, callback_routes=False)) as c:
        assert c.get("/capabilities").json()["interfaces"][iface]["status"] == "supported"
    await rt.client.aclose()


async def test_capabilities_name_the_alarm_interface_in_use(runtime_factory):
    """The charm's show-enabled-interfaces reports this, so 'auto' shows what was chosen (synthetic data)."""
    from smo_observability.server.app import build
    rt = runtime_factory()
    with TestClient(build(rt, callback_routes=False)) as c:
        assert c.get("/capabilities").json()["alarm_interface"] == rt.fault_if
    await rt.client.aclose()
