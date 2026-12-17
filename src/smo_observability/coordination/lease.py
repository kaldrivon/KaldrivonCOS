"""Active-standby coordination with a Kubernetes Lease (coordination.k8s.io/v1).

One replica holds the Lease and runs collection, subscriptions and state export; the others wait. Takeover uses
the Lease's resourceVersion (optimistic concurrency), so two replicas cannot both write the Lease successfully.
This is *not* fencing: a leader that is paused (for example a frozen node) can keep working for up to one lease
duration after another replica took over. Everything the connector does toward the producer is a read or its own
subscription, and notification handling is idempotent, so the overlap causes duplicate reads, not wrong state.
"""
from __future__ import annotations

import asyncio
import logging
import os
import random
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

import httpx

log = logging.getLogger(__name__)
SA = Path("/var/run/secrets/kubernetes.io/serviceaccount")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _fmt(d: datetime) -> str:
    return d.strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _parse(s: Optional[str]) -> Optional[datetime]:
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None


class LeaseElector:
    def __init__(self, name: str, namespace: Optional[str], duration_s: int, identity: Optional[str] = None,
                 on_change: Optional[Callable[[bool], None]] = None, client: Optional[httpx.AsyncClient] = None,
                 api: str = "https://kubernetes.default.svc"):
        self.name = name
        self.ns = namespace or (SA / "namespace").read_text().strip()
        self.duration = duration_s
        self.identity = identity or os.environ.get("POD_NAME") or os.uname().nodename
        self.on_change = on_change
        self.leader = False
        self._labelled: Optional[bool] = None     # role last written to the pod label; None: not written yet
        self._label_task: Optional[asyncio.Future] = None
        self._api = api
        self._client = client
        self._stop = asyncio.Event()

    def _http(self) -> httpx.AsyncClient:
        if self._client is None:
            tok = (SA / "token").read_text().strip()
            self._client = httpx.AsyncClient(verify=str(SA / "ca.crt"), timeout=5,
                                             headers={"Authorization": f"Bearer {tok}"})
        return self._client

    @property
    def url(self) -> str:
        return f"{self._api}/apis/coordination.k8s.io/v1/namespaces/{self.ns}/leases/{self.name}"

    def _set(self, leader: bool) -> None:
        if leader != self.leader:
            self.leader = leader
            log.info("leadership %s (%s)", "acquired" if leader else "lost", self.identity)
            if self.on_change:
                self.on_change(leader)
        # label on every round until the label matches the role: also the first round of a standby (no change of
        # leadership there), and again after a refused or failed update
        if self._labelled != leader and (self._label_task is None or self._label_task.done()):
            self._label_task = asyncio.ensure_future(self._label_pod(leader))

    async def _label_pod(self, leader: bool) -> None:
        """Label this pod `smo-observability/role=leader|standby` so a Service for notification callbacks can
        select the leader only. Needs `patch` on pods; skipped without POD_NAME."""
        pod = os.environ.get("POD_NAME")
        if not pod:
            return
        url = f"{self._api}/api/v1/namespaces/{self.ns}/pods/{pod}"
        try:
            r = await self._http().patch(url, json={"metadata": {"labels": {
                "smo-observability/role": "leader" if leader else "standby"}}},
                headers={"Content-Type": "application/merge-patch+json"})
            if r.status_code >= 400:
                log.warning("pod label update refused: HTTP %s", r.status_code)
            else:
                self._labelled = leader
        except Exception as e:  # noqa: BLE001
            log.warning("pod label update failed: %s", e)

    async def try_acquire(self) -> bool:
        c = self._http()
        now = _now()
        spec = {"holderIdentity": self.identity, "leaseDurationSeconds": self.duration,
                "renewTime": _fmt(now), "acquireTime": _fmt(now)}
        r = await c.get(self.url)
        if r.status_code == 404:
            body = {"apiVersion": "coordination.k8s.io/v1", "kind": "Lease",
                    "metadata": {"name": self.name, "namespace": self.ns}, "spec": spec}
            r = await c.post(self.url.rsplit("/", 1)[0], json=body)
            return r.status_code in (200, 201)
        r.raise_for_status()
        lease = r.json()
        cur = lease.get("spec") or {}
        holder = cur.get("holderIdentity")
        renew = _parse(cur.get("renewTime"))
        dur = cur.get("leaseDurationSeconds") or self.duration
        if holder == self.identity:
            spec["acquireTime"] = cur.get("acquireTime") or spec["acquireTime"]
        elif holder and renew and (now - renew).total_seconds() < dur:
            return False                                         # someone else holds a live lease
        else:
            spec["leaseTransitions"] = int(cur.get("leaseTransitions") or 0) + 1
        lease["spec"] = {**cur, **spec}
        r = await c.put(self.url, json=lease)                    # carries metadata.resourceVersion
        return r.status_code == 200                              # 409: someone else won the race

    async def run(self) -> None:
        last_ok: Optional[datetime] = None
        while not self._stop.is_set():
            try:
                ok = await self.try_acquire()
                if ok:
                    last_ok = _now()
                self._set(ok)
            except Exception as e:  # noqa: BLE001 - API unreachable: keep leadership only within the lease time
                log.warning("lease renew failed: %s", e)
                if self.leader and (last_ok is None or (_now() - last_ok).total_seconds() >= self.duration * 0.8):
                    self._set(False)
            wait = self.duration / 3 if self.leader else self.duration / 2
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=wait * random.uniform(0.9, 1.1))
            except asyncio.TimeoutError:
                pass

    async def release(self) -> None:
        """Give the lease up on graceful shutdown so a standby takes over at once."""
        self._stop.set()
        if not self.leader:
            return
        try:
            c = self._http()
            r = await c.get(self.url)
            if r.status_code == 200:
                lease = r.json()
                if (lease.get("spec") or {}).get("holderIdentity") == self.identity:
                    lease["spec"]["holderIdentity"] = None
                    await c.put(self.url, json=lease)
        except Exception as e:  # noqa: BLE001
            log.warning("lease release failed: %s", e)
        self._set(False)
