"""The connector's HTTP endpoints.

  GET  /metrics                                 Prometheus exposition (OpenMetrics when the scraper asks for it)
  GET  /healthz                                 process alive (Pebble check, liveness probe)
  GET  /readyz                                  configuration loaded and first collection done (readiness probe)
  GET  /capabilities                            discovery result (connector diagnostics, read only, no secrets)
  POST /notifications/3gpp/fault/{secret}       TS 28.532 alarm notifications for the connector's subscription
  POST /eventListener/v7                        VES event   (when ves.enabled)
  POST /eventListener/v7/eventBatch             VES batch   (when ves.enabled)

The fault callback carries a random secret in its path, because TS 28.532 has no member for consumer credentials;
it is generated per process and only the leader's subscription uses it. A standby answers 503 so the producer's
retry can reach the leader.
"""
from __future__ import annotations

import base64
import hmac
import json
from typing import TYPE_CHECKING

from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from prometheus_client.openmetrics.exposition import CONTENT_TYPE_LATEST as OM_TYPE
from prometheus_client.openmetrics.exposition import generate_latest as om_latest
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse, Response
from starlette.routing import Route

from ..adapters.tmforum.tmf642 import event_to_notification
from ..adapters.ves import receiver as ves

if TYPE_CHECKING:
    from ..runtime import Runtime

def build(rt: "Runtime", metrics_routes: bool = True, callback_routes: bool = True) -> Starlette:
    s = rt.settings
    src = s.source.id
    FAULT_IF = rt.fault_if  # noqa: N806 - label value of the configured alarm interface
    tmf642 = FAULT_IF == "tmf642-alarm-management"
    ves_pw = None
    if s.ves.basic_auth_password_file:
        ves_pw = s.ves.basic_auth_password_file.read_text(encoding="utf-8").strip()

    async def body_json(req: Request):
        raw = b""
        async for chunk in req.stream():
            raw += chunk
            if len(raw) > s.server.max_body_bytes:
                return None, PlainTextResponse("payload too large", 413)
        try:
            return json.loads(raw), None
        except ValueError:
            return None, PlainTextResponse("body is not JSON", 400)

    async def metrics(req: Request):
        if "application/openmetrics-text" in req.headers.get("accept", ""):
            return Response(om_latest(rt.registry), media_type=OM_TYPE)
        return Response(generate_latest(rt.registry), media_type=CONTENT_TYPE_LATEST)

    async def healthz(_req: Request):
        return PlainTextResponse("ok")

    async def readyz(_req: Request):
        return PlainTextResponse("ready" if rt.ready else "starting", 200 if rt.ready else 503)

    async def capabilities(_req: Request):
        return JSONResponse({"source": src, "leader": rt.leader,
                             "interfaces": {k: c.as_dict() for k, c in rt.capabilities.items()}})

    async def fault_notification(req: Request):
        if not hmac.compare_digest(req.path_params["secret"], rt.callback_secret):
            rt.m.notifications.labels(src, FAULT_IF, "rejected").inc()
            return PlainTextResponse("not found", 404)
        if not rt.leader:
            return PlainTextResponse("standby", 503)
        body, err = await body_json(req)
        if err:
            rt.m.notifications.labels(src, FAULT_IF, "invalid").inc()
            return err
        items = body if isinstance(body, list) else [body]
        for b in items:
            if not isinstance(b, dict):
                rt.m.notifications.labels(src, FAULT_IF, "invalid").inc()
                continue
            if tmf642:                                   # TMF642 event -> the same lifecycle as TS 28.532
                mapped = event_to_notification(b)
                if mapped is None:
                    rt.m.notifications.labels(src, FAULT_IF, "invalid").inc()
                    continue
                b = mapped[1]
            nt = str(b.get("notificationType") or "")
            if nt == "notifyAlarmListRebuilt":            # TS 28.532: the producer's list changed wholesale
                rt.m.notifications.labels(src, FAULT_IF, "accepted").inc()
                rt.events.emit("alarm.list_rebuilt", source=src, reason=str(b.get("reason") or "")[:200])
                rt.request_reconcile()
                continue
            res = rt.alarms.notify(nt, b)
            rt.m.notifications.labels(src, FAULT_IF, res).inc()
            if res == "accepted":
                a = rt.alarms.active.get(str(b.get("alarmId")))
                if a is not None and not a.object_instance:
                    rt.request_reconcile()           # the notification did not name the object: fetch the list
            elif res == "out_of_order" and nt == "notifyAckStateChanged":
                rt.request_reconcile()
        return Response(status_code=204)

    async def admin_reconcile(req: Request):
        """Loopback only (Juju action / operator on the pod): re-read the alarm list now. Read-only toward the
        producer."""
        if not req.client or req.client.host not in ("127.0.0.1", "::1"):
            return PlainTextResponse("forbidden", 403)
        if not rt.leader:
            return JSONResponse({"leader": False, "queued": False})
        rt.request_reconcile()
        return JSONResponse({"leader": True, "queued": True})

    def ves_authorized(req: Request) -> bool:
        if not s.ves.basic_auth_user:
            return True
        h = req.headers.get("authorization", "")
        if not h.lower().startswith("basic "):
            return False
        try:
            user, _, pw = base64.b64decode(h[6:]).decode().partition(":")
        except Exception:  # noqa: BLE001
            return False
        return hmac.compare_digest(user, s.ves.basic_auth_user) and hmac.compare_digest(pw, ves_pw or "")

    async def ves_event(req: Request):
        if not ves_authorized(req):
            rt.m.notifications.labels(src, ves.INTERFACE, "rejected").inc()
            return Response(status_code=401, headers={"WWW-Authenticate": 'Basic realm="ves"'})
        if not rt.leader:
            return PlainTextResponse("standby", 503)
        body, err = await body_json(req)
        if err:
            rt.m.notifications.labels(src, ves.INTERFACE, "invalid").inc()
            return err
        try:
            events = ves.events_of(body)
        except ves.VesError as e:
            rt.m.notifications.labels(src, ves.INTERFACE, "invalid").inc()
            return JSONResponse({"requestError": {"serviceException": {"messageId": "SVC0002", "text": str(e)}}}, 400)
        for ev in events:
            try:
                samples = ves.measurement_samples(ev)
                if samples:
                    kept = rt.pm.add(samples)
                    rt.events.emit("pm.ves_measurement", source=src, nf=samples[0].managed_element,
                                   samples=len(samples), kept=kept)
                elif s.ves.accept_fault and (fa := ves.fault_alarm(rt.ves_alarms.source, ev)):
                    nt, a = fa
                    rt.ves_alarms.notify(nt, {"alarmId": a.alarm_id, "notificationType": nt,
                                              "eventTime": a.changed.isoformat() if a.changed else None,
                                              "objectInstance": a.object_instance, "perceivedSeverity": a.severity,
                                              "probableCause": a.probable_cause, "specificProblem": a.specific_problem,
                                              "alarmType": a.alarm_type})
                rt.m.notifications.labels(src, ves.INTERFACE, "accepted").inc()
            except ves.VesError:
                rt.m.notifications.labels(src, ves.INTERFACE, "invalid").inc()
        return Response(status_code=202)

    routes = [Route("/healthz", healthz), Route("/readyz", readyz)]
    if metrics_routes:
        routes += [Route("/metrics", metrics), Route("/capabilities", capabilities),
                   Route("/admin/reconcile", admin_reconcile, methods=["POST"])]
    if callback_routes:
        cb = rt.fault.CALLBACK if rt.fault is not None else "/notifications/3gpp/fault"
        routes.append(Route(cb + "/{secret}", fault_notification, methods=["POST"]))
    if callback_routes and s.ves.enabled:
        routes += [Route("/eventListener/v7", ves_event, methods=["POST"]),
                   Route("/eventListener/v7/eventBatch", ves_event, methods=["POST"])]
    return Starlette(routes=routes)
