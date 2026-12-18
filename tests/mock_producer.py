"""A mock standards producer for tests: TS 28.532 FaultMnS / ProvMnS / file data reporting and TMF639, written from
the resource shapes in the specifications, not from any one product. All data is SYNTHETIC.

It is deliberately generic: base paths and MnS version are parameters, so tests can also play a producer that
uses other names (as another vendor's SMO or NMS might).
"""
from __future__ import annotations

import itertools
from datetime import datetime, timezone
from pathlib import Path

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

FIXTURES = Path(__file__).parent / "fixtures"


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


class MockProducer:
    def __init__(self, root: str = "/3GPPManagement", version: str = "v1800", fault_name: str = "FaultSupervisionMnS",
                 token: str = "test-token", offer: tuple = ("3gpp", "tmf639", "tmf642")):
        self.offer = set(offer)                     # which standards this producer publishes (others answer 404)
        self.root, self.version, self.fault_name, self.token = root, version, fault_name, token
        self.alarms: dict[str, dict] = {}
        self.subscriptions: dict[str, dict] = {}
        self.hubs: dict[str, dict] = {}
        self.supported_types = {"notifyNewAlarm", "notifyChangedAlarm", "notifyClearedAlarm", "notifyAckStateChanged",
                                "notifyComments", "notifyAlarmListRebuilt"}
        self.history: dict[str, dict] = {}          # cleared alarms a TMF642 producer may still list
        self.files: dict[str, bytes] = {}
        self.file_subscriptions: dict[str, dict] = {}
        self.mois: dict[str, dict] = {}
        self.resources: list[dict] = []
        self.fail_next = 0            # answer 500 to that many requests
        self.unavailable = False      # answer 503 to everything (management system down behind its front end)
        self.rate_limit_next = 0      # answer 429 (Retry-After: 1) to that many requests
        self.read_only = False        # the token may read but not subscribe (403 on POST /subscriptions)
        self.alarm_list = True        # serve TS 28.111 …/AlarmList=<id> under ProvMnS
        self.dme_types: dict[str, dict] = {}        # R1 DME: dmeTypeId -> items a data request returns
        self.dme_jobs: dict[str, dict] = {}
        self.dme_not_ready = 0                      # answer 202 to that many pulls
        self.requests: list[tuple[str, str]] = []
        self._ids = itertools.count(1)

    # ------------------------------------------------------------- data helpers
    def raise_alarm(self, dn: str, severity: str = "MAJOR", problem: str = "Link down") -> str:
        aid = str(next(self._ids))
        t = now()
        self.alarms[aid] = {"objectInstance": dn, "notificationId": int(aid), "alarmRaisedTime": t,
                            "alarmChangedTime": t, "alarmType": "COMMUNICATIONS_ALARM", "probableCause": "lossOfSignal",
                            "specificProblem": problem, "perceivedSeverity": severity, "ackState": "UNACKNOWLEDGED"}
        return aid

    def clear_alarm(self, aid: str) -> dict:
        a = self.alarms.pop(aid)
        a["perceivedSeverity"] = "CLEARED"
        a["alarmClearedTime"] = now()
        self.history[aid] = a
        return a

    def add_nf(self, dn: str, name: str, nf_type: str, op: str = "enable", lat=None, lon=None):
        place = ({"@type": "GeographicLocation", "geometryType": "point", "spatialRef": "WGS84",
                  "geometry": [{"x": f"{lat:.6f}", "y": f"{lon:.6f}"}], "role": "location"} if lat is not None else None)
        self.resources.append({**({"place": place} if place else {}),"id": f"nf-{len(self.resources) + 1}", "@type": "LogicalResource", "name": name,
                               "category": "NetworkFunction", "resourceVersion": "1.0", "operationalState": op,
                               "resourceCharacteristic": [{"name": "nfType", "value": nf_type},
                                                          {"name": "distinguishedName", "value": dn},
                                                          {"name": "vendor", "value": "SyntheticVendor"}]})
        self.mois[dn] = {"id": dn.rsplit("=", 1)[-1], "attributes": {
            "administrativeState": "UNLOCKED", "operationalState": "ENABLED" if op == "enable" else "DISABLED",
            "userLabel": name, "swVersion": "1.0", "secretKey": "must-not-be-collected"}}

    def add_file(self, name: str, content: bytes):
        self.files[name] = content

    # ------------------------------------------------------------- app
    def app(self, base_url: str = "https://smo.test") -> Starlette:
        fb = f"{self.root}/{self.fault_name}/{self.version}"
        pb = f"{self.root}/ProvMnS/{self.version}"
        db = f"{self.root}/fileDataReportingMnS/{self.version}"

        async def guard(req: Request):
            self.requests.append((req.method, req.url.path))
            if req.headers.get("authorization") != f"Bearer {self.token}":
                return JSONResponse({"error": {"errorInfo": "unauthorized"}}, 401)
            if self.rate_limit_next:
                self.rate_limit_next -= 1
                return JSONResponse({"error": {"code": "RATE_LIMITED"}}, 429, headers={"Retry-After": "1"})
            if self.unavailable:
                return JSONResponse({"error": {"errorInfo": "down"}}, 503)
            if self.fail_next:
                self.fail_next -= 1
                return JSONResponse({"error": {"errorInfo": "boom"}}, 500)
            return None

        async def alarms(req):
            return await guard(req) or JSONResponse(self.alarms)

        async def count(req):
            if (g := await guard(req)):
                return g
            c = {s: 0 for s in ("CRITICAL", "MAJOR", "MINOR", "WARNING", "INDETERMINATE", "CLEARED")}
            for a in self.alarms.values():
                c[a["perceivedSeverity"]] += 1
            return JSONResponse({f"{k.lower()}Count": v for k, v in c.items()})

        async def subscribe(req):
            if (g := await guard(req)):
                return g
            if self.read_only:
                return JSONResponse({"error": {"code": "FORBIDDEN", "message": "This token is read-only"}}, 403)
            body = await req.json()
            types = (body.get("filter") or {}).get("notificationTypes") or []
            if any(t not in self.supported_types for t in types):
                return JSONResponse({"error": {"errorInfo": "unsupported notificationTypes"}}, 400)
            sid = str(next(self._ids))
            self.subscriptions[sid] = body
            return JSONResponse({"id": sid, **body}, 201, headers={"Location": f"{fb}/subscriptions/{sid}"})

        async def unsubscribe(req):
            if (g := await guard(req)):
                return g
            self.subscriptions.pop(req.path_params["sid"], None)
            return Response(status_code=204)

        async def prov(req):
            if (g := await guard(req)):
                return g
            dn = ",".join(p for p in req.path_params["path"].split("/") if p)
            if dn.rsplit(",", 1)[-1].startswith("AlarmList=") and self.alarm_list:   # TS 28.111 alarm list
                base = dn.rsplit(",", 1)[0]
                recs = {k: {"alarmId": k, **v} for k, v in self.alarms.items()
                        if v["objectInstance"] == base or v["objectInstance"].startswith(base + ",")}
                return JSONResponse({"id": dn.rsplit("=", 1)[-1], "attributes": {
                    "operationalState": "ENABLED", "numOfAlarmRecords": len(recs), "alarmRecords": recs}})
            m = self.mois.get(dn)
            below = [d for d in self.mois if d.startswith(dn + ",")]
            if m is None and below and req.query_params.get("scopeType") in ("BASE_NTH_LEVEL", "BASE_ALL", "BASE_SUBTREE"):
                want = (req.query_params.get("attributes") or "").split(",")

                def node(cur):                      # TS 28.532 JSON: contained objects grouped by class
                    out = {"id": cur.rsplit("=", 1)[-1], "attributes": {}}
                    kids = {}
                    for d in below:
                        if d.startswith(cur + ","):
                            child = cur + "," + d[len(cur) + 1:].split(",", 1)[0]
                            kids.setdefault(child.rsplit(",", 1)[-1].split("=")[0], set()).add(child)
                    for cls, cs in kids.items():
                        out[cls] = [({"id": c.rsplit("=", 1)[-1],
                                      "attributes": {k: v for k, v in self.mois[c]["attributes"].items() if k in want}}
                                     if c in self.mois else node(c)) for c in sorted(cs)]
                    return out
                return JSONResponse({**node(dn), "objectClass": dn.rsplit(",", 1)[-1].split("=")[0]})
            if m is None:
                return JSONResponse({"type": "NOT_FOUND", "status": "404"}, 404)
            attrs = m["attributes"]
            want = req.query_params.get("attributes")
            if want:
                attrs = {k: v for k, v in attrs.items() if k in want.split(",")}
            return JSONResponse({"id": m["id"], "attributes": attrs})

        async def files(req):
            if (g := await guard(req)):
                return g
            if req.query_params.get("fileDataType") != "Performance":
                return JSONResponse({"error": {"errorInfo": "fileDataType"}}, 400)
            return JSONResponse([{"fileLocation": f"{base_url}{self.root}/files/{n}", "fileSize": len(c),
                                  "fileReadyTime": now(), "fileCompression": "No", "fileFormat": "XML-schema",
                                  "fileDataType": "Performance"} for n, c in self.files.items()])

        async def fdr_subscribe(req):
            if (g := await guard(req)):
                return g
            body = await req.json()
            if not str(body.get("consumerReference") or "").startswith("https://"):
                return JSONResponse({"error": {"errorInfo": "consumerReference"}}, 400)
            sid = str(next(self._ids))
            self.file_subscriptions[sid] = body
            return JSONResponse({"id": sid, **body}, 201, headers={"Location": f"{db}/subscriptions/{sid}"})

        async def fdr_unsubscribe(req):
            if (g := await guard(req)):
                return g
            self.file_subscriptions.pop(req.path_params["sid"], None)
            return Response(status_code=204)

        async def file(req):
            if (g := await guard(req)):
                return g
            c = self.files.get(req.path_params["name"])
            return Response(c, media_type="application/xml") if c is not None else Response(status_code=404)

        def tmf(aid, a):
            sev = a["perceivedSeverity"].lower()
            return {"id": aid, "@type": "Alarm", "alarmType": "communicationsAlarm",
                    "perceivedSeverity": sev, "probableCause": a["probableCause"],
                    "specificProblem": a["specificProblem"], "state": "cleared" if sev == "cleared" else "raised",
                    "ackState": a["ackState"].lower(), "alarmRaisedTime": a["alarmRaisedTime"],
                    "alarmChangedTime": a["alarmChangedTime"], "alarmClearedTime": a.get("alarmClearedTime"),
                    "alarmedObject": {"id": a["objectInstance"], "@type": "AlarmedObject"}}

        async def tmf_alarms(req):
            if (g := await guard(req)):
                return g
            rows = [tmf(k, v) for k, v in self.alarms.items()] + [tmf(k, v) for k, v in self.history.items()]
            off, lim = int(req.query_params.get("offset", 0)), int(req.query_params.get("limit", 100))
            return JSONResponse(rows[off:off + lim], headers={"X-Total-Count": str(len(rows))})

        async def tmf_hub(req):
            if (g := await guard(req)):
                return g
            body = await req.json()
            hid = str(next(self._ids))
            self.hubs[hid] = body
            return JSONResponse({"id": hid, **body}, 201, headers={"Location": f"/tmf-api/alarm/v4/hub/{hid}"})

        async def tmf_hub_delete(req):
            if (g := await guard(req)):
                return g
            self.hubs.pop(req.path_params["hid"], None)
            return Response(status_code=204)

        async def resources(req):
            if (g := await guard(req)):
                return g
            off, lim = int(req.query_params.get("offset", 0)), int(req.query_params.get("limit", 100))
            items = self.resources[off:off + lim]
            return JSONResponse(items, headers={"X-Total-Count": str(len(self.resources))})

        async def dme_types(req):
            if (g := await guard(req)):
                return g
            out = []
            for tid in self.dme_types:
                ns, name, ver = tid.split(":")
                out.append({"dmeTypeDefinition": {
                    "dmeTypeId": {"namespace": ns, "name": name, "version": ver}, "metadata": {"dataCategory": ["test"]},
                    "dataProductionSchema": {"type": "object"},
                    "dataDeliverySchemas": [{"type": "JSON_SCHEMA", "deliverySchemaId": f"{name}-json-1", "schema": "{}"}],
                    "dataDeliveryMechanisms": [{"dataDeliveryMethod": "PULL_HTTP"}]},
                    "dataDeliveryMode": ["ONE_TIME", "CONTINUOUS"]})
            return JSONResponse(out)

        async def dme_create(req):
            if (g := await guard(req)):
                return g
            b = await req.json()
            if b.get("dmeTypeId") not in self.dme_types or b.get("dataDeliveryMode") != "ONE_TIME" \
                    or b.get("dataDeliveryMethod") != "PULL_HTTP" or not isinstance(b.get("productionJobDefinition"), dict):
                return JSONResponse({"status": 400, "cause": "bad job"}, 400)
            jid = f"job-{next(self._ids)}"
            self.dme_jobs[jid] = b
            uri = f"{base_url}/r1/data-access/v2/data-jobs/{jid}/data"
            return JSONResponse({**b, "dataJobId": jid, "pullDeliveryDetailsHttp": {"dataPullUri": uri}}, 201,
                                headers={"Location": f"/r1/data-access/v2/data-jobs/{jid}"})

        async def dme_data(req):
            if (g := await guard(req)):
                return g
            j = self.dme_jobs.get(req.path_params["jid"])
            if j is None:
                return JSONResponse({"status": 404}, 404)
            if self.dme_not_ready:
                self.dme_not_ready -= 1
                return Response(status_code=202, headers={"Retry-After": "0"})
            return JSONResponse(self.dme_types[j["dmeTypeId"]])

        async def dme_delete(req):
            if (g := await guard(req)):
                return g
            self.dme_jobs.pop(req.path_params["jid"], None)
            return Response(status_code=204)

        routes = []
        if "r1" in self.offer:
            routes += [Route("/r1/data-discovery/v2/dme-types", dme_types),
                       Route("/r1/data-access/v2/data-jobs", dme_create, methods=["POST"]),
                       Route("/r1/data-access/v2/data-jobs/{jid}/data", dme_data),
                       Route("/r1/data-access/v2/data-jobs/{jid}", dme_delete, methods=["DELETE"])]
        if "3gpp-rel18" in self.offer:              # Rel-18 onwards: no Fault Supervision MnS, alarms in the AlarmList
            routes += [Route(f"{pb}/{{path:path}}", prov), Route(f"{db}/files", files),
                       Route(f"{self.root}/files/{{name}}", file)]
        if "3gpp" in self.offer:
            routes += [Route(f"{fb}/alarms", alarms), Route(f"{fb}/alarms/alarmCount", count),
                       Route(f"{fb}/subscriptions", subscribe, methods=["POST"]),
                       Route(f"{fb}/subscriptions/{{sid}}", unsubscribe, methods=["DELETE"]),
                       Route(f"{pb}/{{path:path}}", prov), Route(f"{db}/files", files),
                       Route(f"{db}/subscriptions", fdr_subscribe, methods=["POST"]),
                       Route(f"{db}/subscriptions/{{sid}}", fdr_unsubscribe, methods=["DELETE"]),
                       Route(f"{self.root}/files/{{name}}", file)]
        if "tmf639" in self.offer:
            routes += [Route("/tmf-api/resourceInventoryManagement/v4/resource", resources)]
        if "tmf642" in self.offer:
            routes += [Route("/tmf-api/alarm/v4/alarm", tmf_alarms),
                       Route("/tmf-api/alarm/v4/hub", tmf_hub, methods=["POST"]),
                       Route("/tmf-api/alarm/v4/hub/{hid}", tmf_hub_delete, methods=["DELETE"])]
        return Starlette(routes=routes)
