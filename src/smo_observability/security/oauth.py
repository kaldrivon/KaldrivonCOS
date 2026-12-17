"""OAuth 2.0 client credentials grant (RFC 6749 section 4.4) for producers that issue their own access tokens.

    POST <token_url>   Content-Type: application/x-www-form-urlencoded
         grant_type=client_credentials[&scope=...]
         client authentication: HTTP Basic (client_secret_basic, RFC 6749 2.3.1, default) or the client_id /
         client_secret form parameters (client_secret_post)
    200  {"access_token": "...", "token_type": "Bearer", "expires_in": 3600, ...}

The token is cached and refreshed shortly before it expires (or at once after a 401 from the producer). Only
bearer tokens (RFC 6750) are accepted. The client secret is read from a file each time a token is requested, so a
rotated secret is used without a restart. Nothing here is ever logged.
"""
from __future__ import annotations

import asyncio
import time
from typing import Optional

import httpx

from .. import __version__


class TokenError(RuntimeError):
    pass


class OAuth2ClientCredentials:
    REFRESH_MARGIN_S = 30
    DEFAULT_LIFETIME_S = 300          # when the server omits expires_in (RFC 6749 5.1 makes it RECOMMENDED)

    def __init__(self, cfg, verify=True, transport: Optional[httpx.AsyncBaseTransport] = None, clock=time.monotonic):
        self.cfg = cfg
        kw = {"transport": transport} if transport is not None else {"verify": verify}
        self._c = httpx.AsyncClient(timeout=10, follow_redirects=False,
                                    headers={"User-Agent": f"kaldrivon-smo-observability/{__version__}",
                                             "Accept": "application/json"}, **kw)
        self._token: Optional[str] = None
        self._expires = 0.0
        self._lock = asyncio.Lock()
        self._clock = clock
        self.fetches = 0

    def invalidate(self) -> None:
        self._token = None
        self._expires = 0.0

    async def token(self) -> str:
        async with self._lock:                      # one fetch at a time, the others wait for its result
            if self._token and self._clock() < self._expires - self.REFRESH_MARGIN_S:
                return self._token
            self._token, lifetime = await self._fetch()
            self._expires = self._clock() + lifetime
            return self._token

    async def _fetch(self) -> tuple[str, float]:
        cfg = self.cfg
        secret = cfg.client_secret_file.read_text(encoding="utf-8").strip()
        data = {"grant_type": "client_credentials"}
        if cfg.scope:
            data["scope"] = cfg.scope
        auth = None
        if cfg.auth_method == "client_secret_post":
            data.update({"client_id": cfg.client_id, "client_secret": secret})
        else:
            auth = (cfg.client_id, secret)
        self.fetches += 1
        r = await self._c.post(str(cfg.token_url), data=data, auth=auth)
        try:
            body = r.json()
        except ValueError:
            body = {}
        if r.status_code != 200:
            raise TokenError(f"token endpoint answered HTTP {r.status_code}: {body.get('error', 'no error code')}")
        tok, typ = body.get("access_token"), str(body.get("token_type") or "")
        if not tok or typ.lower() != "bearer":
            raise TokenError("token endpoint did not return a bearer access_token")
        exp = body.get("expires_in")
        lifetime = float(exp) if isinstance(exp, (int, float)) and exp > 0 else self.DEFAULT_LIFETIME_S
        return str(tok), lifetime

    async def aclose(self) -> None:
        await self._c.aclose()
