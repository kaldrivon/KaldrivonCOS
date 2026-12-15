"""source.url and fault.interface auto against the MOCK producer (not live interoperability tests)."""
import os

import httpx
import pytest

from mock_producer import MockProducer
from smo_observability.configuration.settings import Settings
from smo_observability.discovery.resolve import resolve


def url_settings(**fault) -> Settings:
    os.environ["SMO_TEST_TOKEN"] = "test-token"
    return Settings.model_validate({"source": {"id": "lab", "url": "https://smo.test:8770",
                                               "token_env": "SMO_TEST_TOKEN"}, "fault": fault})


def transport(p: MockProducer):
    return httpx.ASGITransport(app=p.app())


def test_url_fills_standard_locations():
    s = url_settings()
    assert str(s.source.mns_root) == "https://smo.test:8770/3GPPManagement"
    assert str(s.source.tmf639_base) == "https://smo.test:8770/tmf-api/resourceInventoryManagement/v4"
    assert str(s.source.tmf642_base) == "https://smo.test:8770/tmf-api/alarm/v4"
    assert s.source.derived == {"mns_root", "tmf639_base", "tmf642_base"}
    assert s.fault_interface() == "3gpp-fault-mns"


def test_explicit_location_wins_and_is_never_dropped():
    s = Settings.model_validate({"source": {"id": "lab", "url": "https://smo.test",
                                            "tmf642_base": "https://other.test/alarm/v4"}})
    assert str(s.source.tmf642_base) == "https://other.test/alarm/v4" and "tmf642_base" not in s.source.derived


def test_http_url_refused():
    with pytest.raises(ValueError):
        Settings.model_validate({"source": {"id": "lab", "url": "http://smo.test"}})


async def test_auto_prefers_3gpp_when_offered():
    r = await resolve(url_settings(), transport(MockProducer()))
    assert r.fault_interface == "3gpp-fault-mns" and r.dropped == [] and r.complete


async def test_tm_forum_only_system():
    r = await resolve(url_settings(), transport(MockProducer(offer=("tmf639", "tmf642"))))
    assert r.dropped == ["mns_root"] and r.settings.source.mns_root is None
    assert r.fault_interface == "tmf642-alarm-management"


async def test_3gpp_only_system_drops_tm_forum():
    r = await resolve(url_settings(), transport(MockProducer(offer=("3gpp",))))
    assert r.dropped == ["tmf639_base", "tmf642_base"] and r.fault_interface == "3gpp-fault-mns"


async def test_unauthorized_still_counts_as_offered():
    r = await resolve(url_settings(), transport(MockProducer(token="other")))
    assert r.dropped == [] and r.fault_interface == "3gpp-fault-mns"


async def test_unreachable_keeps_everything():
    def boom(request):
        raise httpx.ConnectError("refused")
    r = await resolve(url_settings(), httpx.MockTransport(boom))
    assert not r.complete and r.dropped == [] and r.fault_interface == "3gpp-fault-mns"
