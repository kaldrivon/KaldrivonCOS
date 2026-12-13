import httpx
import pytest
from pydantic import ValidationError

from smo_observability.adapters.threegpp.fault import FaultMnS
from smo_observability.security import redact
from smo_observability.security.http import GuardedClient, WriteRefused
from conftest import make_settings


def ok_transport():
    return httpx.MockTransport(lambda req: httpx.Response(200, json={}))


async def test_guard_refuses_patch_put_and_unregistered_post():
    s = make_settings(fault={"subscribe": True, "callback_base_url": "https://conn.test"})
    c = GuardedClient(s.source, FaultMnS.write_patterns(s), transport=ok_transport())
    base = "https://smo.test/3GPPManagement/FaultSupervisionMnS/v1800"
    for m, u in (("PATCH", f"{base}/alarms/1"), ("PUT", f"{base}/subscriptions/1"),
                 ("POST", f"{base}/alarms/1/comments"), ("DELETE", f"{base}/alarms/1"),
                 ("POST", "https://smo.test/3GPPManagement/ProvMnS/v1800/ManagedElement=1")):
        with pytest.raises(WriteRefused):
            await c.request(m, u)
    assert (await c.request("POST", f"{base}/subscriptions")).status_code == 200
    assert (await c.request("DELETE", f"{base}/subscriptions/42")).status_code == 200
    await c.aclose()


async def test_no_writes_at_all_without_subscription():
    s = make_settings()
    c = GuardedClient(s.source, FaultMnS.write_patterns(s), transport=ok_transport())
    with pytest.raises(WriteRefused):
        await c.request("POST", "https://smo.test/3GPPManagement/FaultSupervisionMnS/v1800/subscriptions")
    await c.aclose()


async def test_bearer_token_sent():
    seen = {}

    def h(req):
        seen["auth"] = req.headers.get("authorization")
        return httpx.Response(200, json={})
    s = make_settings()
    c = GuardedClient(s.source, transport=httpx.MockTransport(h))
    await c.get("https://smo.test/x")
    assert seen["auth"] == "Bearer test-token"
    await c.aclose()


def test_settings_refuse_plain_http_and_incomplete_subscription():
    with pytest.raises(ValidationError):
        make_settings(source={"mns_root": "http://smo.test/3GPPManagement"})
    with pytest.raises(ValidationError):
        make_settings(fault={"subscribe": True})
    with pytest.raises(ValidationError):
        make_settings(source={"client_cert_file": "/x.pem"})
    with pytest.raises(ValidationError):
        make_settings(unknown_key=1)


def test_redaction():
    v = redact.value({"token": "abc", "token_file": "/run/t", "nested": {"password": "p", "ok": "Bearer abcdef123456"}})
    assert v == {"token": "***", "token_file": "/run/t", "nested": {"password": "***", "ok": "Bearer ***"}}
    assert "PRIVATE" not in redact.text("-----BEGIN PRIVATE KEY-----\nAAA\n-----END PRIVATE KEY-----")


def test_vendor_paths_configurable():
    s = make_settings(source={"paths": {"fault": "fmMnS", "fault_version": "v1"}})
    assert s.source.mns_base("fault") == "https://smo.test/3GPPManagement/fmMnS/v1"
    assert s.source.mns_base("provisioning") == "https://smo.test/3GPPManagement/ProvMnS/v1800"
