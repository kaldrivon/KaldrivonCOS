import base64
import json
from urllib.parse import parse_qs

import httpx
import pytest

from smo_observability.security.http import GuardedClient
from smo_observability.security.oauth import OAuth2ClientCredentials, TokenError
from conftest import make_settings


class TokenServer:
    def __init__(self, token_type="Bearer", expires_in=3600):
        self.calls = []
        self.n = 0
        self.token_type, self.expires_in = token_type, expires_in

    def __call__(self, req: httpx.Request):
        if req.url.path == "/oauth2/token":
            form = {k: v[0] for k, v in parse_qs(req.content.decode()).items()}
            self.calls.append((req.headers.get("authorization"), form))
            self.n += 1
            body = {"access_token": f"tok-{self.n}", "token_type": self.token_type}
            if self.expires_in is not None:
                body["expires_in"] = self.expires_in
            return httpx.Response(200, json=body)
        # the producer: accepts only the newest token
        if req.headers.get("authorization") == f"Bearer tok-{self.n}":
            return httpx.Response(200, json={})
        return httpx.Response(401)


def settings(tmp_path, **o2):
    sec = tmp_path / "client-secret"
    sec.write_text("s3cr3t\n")
    cfg = {"token_url": "https://idp.test/oauth2/token", "client_id": "cos-connector", "client_secret_file": str(sec),
           "scope": "fm.read inventory.read", **o2}
    return make_settings(source={"token_env": None, "oauth2": cfg})


async def test_basic_auth_scope_and_cache(tmp_path):
    srv = TokenServer()
    s = settings(tmp_path)
    c = GuardedClient(s.source, transport=httpx.MockTransport(srv))
    assert (await c.get("https://smo.test/x")).status_code == 200
    assert (await c.get("https://smo.test/y")).status_code == 200
    assert len(srv.calls) == 1                                   # cached
    auth, form = srv.calls[0]
    assert auth == "Basic " + base64.b64encode(b"cos-connector:s3cr3t").decode()
    assert form == {"grant_type": "client_credentials", "scope": "fm.read inventory.read"}
    await c.aclose()


async def test_client_secret_post(tmp_path):
    srv = TokenServer()
    s = settings(tmp_path, auth_method="client_secret_post")
    c = GuardedClient(s.source, transport=httpx.MockTransport(srv))
    await c.get("https://smo.test/x")
    auth, form = srv.calls[0]
    assert auth is None and form["client_id"] == "cos-connector" and form["client_secret"] == "s3cr3t"
    await c.aclose()


async def test_refresh_before_expiry():
    now = [1000.0]
    srv = TokenServer(expires_in=60)

    class Cfg:
        token_url, client_id, scope, auth_method = "https://idp.test/oauth2/token", "c", None, "client_secret_basic"

        class client_secret_file:
            @staticmethod
            def read_text(encoding=None):
                return "x"
    o = OAuth2ClientCredentials(Cfg, transport=httpx.MockTransport(srv), clock=lambda: now[0])
    assert await o.token() == "tok-1"
    now[0] += 20
    assert await o.token() == "tok-1"
    now[0] += 15                                                  # 35 s: within the 30 s refresh margin of 60
    assert await o.token() == "tok-2"
    await o.aclose()


async def test_401_triggers_one_refresh_and_retry(tmp_path):
    srv = TokenServer()
    s = settings(tmp_path)
    c = GuardedClient(s.source, transport=httpx.MockTransport(srv))
    await c.get("https://smo.test/x")
    srv.n += 1                                                    # the server revoked tok-1 and will issue tok-3
    r = await c.get("https://smo.test/x")
    assert r.status_code == 200 and len(srv.calls) == 2
    await c.aclose()


async def test_non_bearer_and_errors_refused(tmp_path):
    s = settings(tmp_path)
    c = GuardedClient(s.source, transport=httpx.MockTransport(TokenServer(token_type="mac")))
    with pytest.raises(TokenError):
        await c.get("https://smo.test/x")
    await c.aclose()
    err = httpx.MockTransport(lambda r: httpx.Response(400, json={"error": "invalid_client"}))
    c = GuardedClient(s.source, transport=err)
    with pytest.raises(TokenError, match="invalid_client"):
        await c.get("https://smo.test/x")
    await c.aclose()


def test_oauth_config_rules(tmp_path):
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        settings(tmp_path, token_url="http://idp.test/token")
    sec = tmp_path / "s"
    sec.write_text("x")
    with pytest.raises(ValidationError):        # both a static token and oauth2
        make_settings(source={"token_env": "X", "oauth2": {"token_url": "https://i/t", "client_id": "c",
                                                           "client_secret_file": str(sec)}})
