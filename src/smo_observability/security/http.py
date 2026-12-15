"""HTTP client toward management systems: TLS always verified, bearer token, read-only guard.

The guard is the code-level form of the project rule "read-only toward managed network resources": every request
other than GET is refused unless its path matches one of the subscription-lifecycle patterns the caller registered
(the connector's own subscriptions). PATCH and PUT are never allowed.
"""
from __future__ import annotations

import re
import ssl
from typing import Iterable, Optional

import httpx

from .. import __version__
from ..configuration.settings import SourceConfig
from .oauth import OAuth2ClientCredentials


class WriteRefused(RuntimeError):
    """A non-read request that the guard does not allow."""


def is_tls_error(e: BaseException) -> bool:
    """True when a connection failed on certificate or TLS negotiation (httpx wraps ssl errors in ConnectError)."""
    seen = 0
    while e is not None and seen < 6:
        if isinstance(e, ssl.SSLError):
            return True
        if "CERTIFICATE_VERIFY_FAILED" in str(e) or "SSL:" in str(e):
            return True
        e, seen = (e.__cause__ or e.__context__), seen + 1
    return False


def ssl_context(src: SourceConfig) -> ssl.SSLContext:
    ctx = ssl.create_default_context(cafile=str(src.ca_file) if src.ca_file else None)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.check_hostname = True                 # never switched off
    ctx.verify_mode = ssl.CERT_REQUIRED
    if src.ca_file and hasattr(ssl, "VERIFY_X509_PARTIAL_CHAIN"):
        # A certificate the operator put in ca_file is a trust anchor even when it is not a root CA, so a pinned
        # server certificate (trust-producer-certificate) verifies. Chain, validity and host name are still checked.
        ctx.verify_flags |= ssl.VERIFY_X509_PARTIAL_CHAIN
    if src.client_cert_file:
        ctx.load_cert_chain(str(src.client_cert_file), str(src.client_key_file))
    return ctx


class GuardedClient:
    """Thin wrapper over httpx.AsyncClient. `allow_writes` holds (method, path regex) pairs."""

    def __init__(self, src: SourceConfig, allow_writes: Iterable[tuple[str, str]] = (),
                 transport: Optional[httpx.AsyncBaseTransport] = None,
                 token_transport: Optional[httpx.AsyncBaseTransport] = None):
        self.src = src
        self._allow = [(m.upper(), re.compile(p)) for m, p in allow_writes]
        ctx = None if transport is not None else ssl_context(src)
        kw = {"transport": transport} if transport is not None else {"verify": ctx}
        self.oauth = OAuth2ClientCredentials(src.oauth2, verify=ctx or True,
                                             transport=token_transport or transport) if src.oauth2 else None
        self._c = httpx.AsyncClient(timeout=src.timeout_s, follow_redirects=False,
                                    headers={"User-Agent": f"kaldrivon-smo-observability/{__version__}",
                                             "Accept": "application/json"}, **kw)

    async def _headers(self) -> dict:
        tok = await self.oauth.token() if self.oauth else self.src.token()
        return {"Authorization": f"Bearer {tok}"} if tok else {}

    def _check(self, method: str, url: str) -> None:
        if method == "GET":
            return
        path = httpx.URL(url).path
        if method in ("PATCH", "PUT"):
            raise WriteRefused(f"{method} is never sent by this connector")
        if not any(m == method and rx.fullmatch(path) for m, rx in self._allow):
            raise WriteRefused(f"{method} {path} is not one of the connector's own subscription operations")

    async def request(self, method: str, url: str, **kw) -> httpx.Response:
        method = method.upper()
        self._check(method, url)
        extra = kw.pop("headers", {})
        r = await self._c.request(method, url, headers={**(await self._headers()), **extra}, **kw)
        if r.status_code == 401 and self.oauth:          # token revoked or expired early: one fresh token, one retry
            self.oauth.invalidate()
            r = await self._c.request(method, url, headers={**(await self._headers()), **extra}, **kw)
        return r

    async def get(self, url: str, **kw) -> httpx.Response:
        return await self.request("GET", url, **kw)

    async def aclose(self) -> None:
        await self._c.aclose()
        if self.oauth:
            await self.oauth.aclose()
