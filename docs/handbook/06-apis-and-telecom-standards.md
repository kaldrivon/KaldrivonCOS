# Chapter 6 — Understanding APIs and telecom standards

**Learning objectives.** Explain client/server, HTTP and REST precisely enough to read a raw request; tell a
protocol from an API, a data model from an information model; read an OpenAPI or YANG definition at a basic level;
explain authentication, authorization, tokens, TLS and certificates; compare polling, notifications and streaming;
and trace one real standardized request from the connector to MiniSMO and back.

**Key terms:** client, server, API, HTTP, method, status code, header, body, REST, resource, JSON, XML, YAML,
OpenAPI, JSON Schema, XML Schema, YANG, NETCONF, RESTCONF, information model, data model, solution set, MnS,
authentication, authorization, OAuth 2.0, bearer token, TLS, certificate, mutual TLS, subscription, notification,
webhook, polling, streaming.

---

## 6.1 Client and server

A **server** waits for requests; a **client** sends them. The roles describe who starts a conversation, not which
machine is more important. The connector is a client when it asks MiniSMO for alarms, and a server when MiniSMO
sends it notifications. Telecom has the same duality: an NMS is a NETCONF client toward a router (the router is
the NETCONF server), and a VES collector is a server toward the NFs that push events to it.

## 6.2 HTTP in one page

HTTP (Hypertext Transfer Protocol) is a request/response protocol over TCP. A request has:

- a **method**: what to do (`GET` read, `POST` create or trigger, `PUT` replace, `PATCH` modify, `DELETE` remove);
- a **path**: which resource (`/3GPPManagement/FaultSupervisionMnS/v1800/alarms`);
- **headers**: metadata (`Authorization`, `Accept`, `Content-Type`);
- an optional **body**: data, usually JSON.

A response has a **status code** (`200 OK`, `201 Created`, `204 No Content`, `400 Bad Request`, `401 Unauthorized`,
`403 Forbidden`, `404 Not Found`, `409 Conflict`, `429 Too Many Requests`, `500 Internal Server Error`,
`503 Service Unavailable`), headers and an optional body. The first digit is the class: 2 success, 4 your request is
wrong, 5 the server failed. The connector's discovery (`discovery/capabilities.py`) is built on exactly that
distinction: `404/405/501` mean "not offered", `401/403` mean "not allowed", connection errors mean "unreachable".

**HTTPS** is HTTP inside TLS (6.8): the same messages, encrypted and with the server's identity checked.

## 6.3 API, protocol, data model, information model, schema

These words are used loosely in sales conversations. For standards work they must be precise.

| Term | What it is | Example in this project |
|---|---|---|
| **Protocol** | The rules for exchanging messages | HTTP/1.1, TLS 1.3, NETCONF (RFC 6241) |
| **API** (application programming interface) | The set of operations a system offers to programs | "GET /alarms returns the active alarms" |
| **Information model** | The concepts and their relationships, independent of encoding | 3GPP Network Resource Model: a ManagedElement contains functions, which contain cells; an alarm has a perceived severity |
| **Data model** | One concrete, encodable representation of an information model | The `AlarmRecord` JSON schema in 3GPP's OpenAPI; the `ietf-alarms` YANG module |
| **Schema** | A machine-checkable definition of valid documents | OpenAPI / JSON Schema for JSON; XML Schema for TS 32.435 files; YANG for NETCONF/RESTCONF data |
| **Standardized management service** | A published combination of operations + information model, with a defined producer and consumer | 3GPP Fault Supervision MnS (TS 28.532) |
| **Proprietary implementation** | Operations or models defined only by one product | MiniSMO's `/api/v1/alarms` (product API; the connector does not use it) |

The trap: *"it is REST and JSON, so it is standard."* No. REST and JSON are an architectural style and an encoding.
The standard is the **operations and the information model**. MiniSMO's `/api/v1/alarms` and its
`/3GPPManagement/FaultSupervisionMnS/v1800/alarms` are both REST and JSON on the same port; only the second is a
standard interface, because 3GPP published what the resource contains and what it means. Likewise, a vendor YANG
module carried over RESTCONF (a standard protocol) is still a vendor model.

## 6.4 REST, resources and representations

REST (Representational State Transfer) organises an API around **resources**, each with a URI, manipulated with
the uniform HTTP methods. TS 28.532's REST solution set maps management operations onto that style:

| TS 28.532 operation | HTTP | Resource |
|---|---|---|
| getAlarmList | `GET` | `{MnSRoot}/FaultSupervisionMnS/{version}/alarms` |
| getAlarmCount | `GET` | `…/alarms/alarmCount` |
| acknowledgeAlarms / clearAlarms | `PATCH` | `…/alarms/{alarmId}` |
| subscribe | `POST` | `…/subscriptions` |
| unsubscribe | `DELETE` | `…/subscriptions/{subscriptionId}` |

The connector uses the two `GET`s and, only when enabled, its own `POST`/`DELETE` subscription. The `PATCH` is
refused by its HTTP guard (Chapter 7, 7.5).

TM Forum Open APIs follow the same style with their own conventions (TMF630 REST design guidelines): collections
like `/alarm`, paging with `offset` and `limit`, an `X-Total-Count` header, and a **hub** resource for event
subscriptions. The connector's TMF642 and TMF639 adapters use exactly those.

## 6.5 JSON, XML, YAML

| Format | Where you meet it here | Note |
|---|---|---|
| JSON | All REST bodies (3GPP OpenAPI, TM Forum, VES) | Objects `{}`, arrays `[]`, strings, numbers, booleans, `null` |
| XML | TS 32.435 PM files | Elements and attributes; namespaces; must be parsed safely (Chapter 7, 7.9) |
| YAML | Connector configuration, charm metadata, Kubernetes manifests, OpenAPI files | A superset of JSON designed for humans; indentation matters |

## 6.6 OpenAPI, JSON Schema, XML Schema, YANG

- **OpenAPI** describes an HTTP API: paths, methods, parameters, request and response bodies (with JSON Schema).
  3GPP publishes its MnS solution sets as OpenAPI files (for example `TS28532_FaultMnS.yaml`); TM Forum publishes
  one per Open API. Reading the `AlarmRecord` schema tells you which fields exist and which are required.
- **XML Schema** defines valid XML documents; TS 32.435 has one for `measCollecFile`.
- **YANG** (RFC 7950) is a modelling language for configuration and state data, used with **NETCONF**
  (RFC 6241, XML over SSH or TLS) and **RESTCONF** (RFC 8040, HTTP with JSON or XML). O-RAN's O1 and WG4 M-Plane
  interfaces are YANG-based. MiniSMO speaks NETCONF southbound to NFs; the connector does not, because it observes
  the SMO, not the NFs.

## 6.7 Authentication and authorization

**Authentication** answers *who are you*; **authorization** answers *what may you do*. MiniSMO authenticates the
connector by a token and authorizes by the token's scope (READ, OPERATE, CHANGE in 0.7.1). That is why the gap
analysis flags GAP-02: subscribing needs OPERATE, which also authorizes acknowledging and clearing.

A **bearer token** (RFC 6750) is a string sent as `Authorization: Bearer <token>`; whoever holds it is treated as
the client. It must therefore travel only over TLS and never be logged. The connector reads it from a file
(`source.token_file`) and its logs pass through a redactor (`security/redact.py`).

**OAuth 2.0** (RFC 6749) is a framework for obtaining tokens. In the **client credentials grant** (§4.4), a
machine client posts its client id and secret to a token endpoint and receives an access token with a lifetime.
Carrier northbound interfaces commonly require it. The connector implements it in `security/oauth.py`: the token
is cached until 30 seconds before `expires_in`, and a `401` from the producer triggers one fresh token and one
retry.

## 6.8 TLS, certificates and mutual TLS

**TLS** (Transport Layer Security) encrypts the connection and lets the client verify the server. The server shows
a **certificate**: its public key plus names (Subject Alternative Names, SANs) signed by a **certificate authority**
(CA). The client checks two things: that a CA it trusts signed it, and that the name it connected to is in the
certificate. Fail either and the connection must stop. The connector cannot be configured to skip these checks; a
customer CA is provided with `source.ca_file`.

**Mutual TLS** adds a client certificate so the server also verifies the client (`source.client_cert_file`).

The live test showed both checks working in both directions: the connector refused a PM file address not covered
by MiniSMO's certificate (GAP-11), and MiniSMO refused to deliver notifications to the connector until the
connector's CA was trusted.

## 6.9 Polling, subscriptions, notifications, webhooks, streaming

| Pattern | Who starts | Latency | Failure mode | In this project |
|---|---|---|---|---|
| **Polling** | consumer, on a timer | up to one interval | load grows with frequency; nothing lost (state re-read) | alarm list, inventory, file list |
| **Subscription + notification** | producer, on change | seconds | a lost notification is lost unless something re-reads | TS 28.532 `/subscriptions`, TMF642 `/hub` |
| **Webhook** | producer, HTTP POST to a URL you registered | seconds | as above; the receiver must be reachable and trusted | how both notification types are delivered |
| **Streaming** | producer, over a long-lived connection | sub-second | connection management | TS 28.532 streaming (not used here) |

The connector uses **both** polling and notifications for alarms. Notifications give speed; the full-list poll
gives correctness. The live test proved why: MiniSMO failed to send four raise events after an NF was re-added (an
implementation bug, reported), and the next poll corrected all four.

## 6.10 Trace of a real standardized request

This exchange was captured on 2026-12-13 between the connector's host and MiniSMO 0.7.1 (northbound listener on
port 8770, self-signed certificate). Only the token is replaced. The data are synthetic (MiniSMO's NETCONF test
device).

**1. TCP and TLS.** The client opens TCP to `localhost:8770` and negotiates TLS:

```
* SSL connection using TLSv1.3 / TLS_AES_256_GCM_SHA384 / X25519 / id-ecPublicKey
*  subject: CN=MiniSMO VES collector (vm); O=Kaldrivon MiniSMO (self-signed)
*  subjectAltName: host "localhost" matched cert's "localhost"
*  issuer: CN=MiniSMO VES collector (vm); O=Kaldrivon MiniSMO (self-signed)
```

TLS 1.3 was negotiated. The certificate is self-signed (subject = issuer), so the client trusts it only because the
operator gave this exact certificate as the CA (`ca_file`). The host name `localhost` is in the SANs, so the name
check passes.

**2. The request.**

```
GET /3GPPManagement/FaultSupervisionMnS/v1800/alarms/alarmCount HTTP/1.1
Host: localhost:8770
Authorization: Bearer <READ_TOKEN>
Accept: application/json
```

Read it left to right: `GET` (read only), then the path, built as `{MnSRoot}` = `/3GPPManagement` (TS 32.158
leaves it to the deployment), `/FaultSupervisionMnS` (the service), `/v1800` (the MnS version the producer
publishes, from Rel-18), `/alarms/alarmCount` (the resource for getAlarmCount). The connector builds the same path
from configuration in `SourceConfig.mns_base("fault")`.

**3. The response.**

```
HTTP/1.1 200 OK
content-type: application/json
content-length: 106

{"criticalCount":3,"majorCount":0,"minorCount":0,"warningCount":0,"indeterminateCount":0,"clearedCount":0}
```

`200` and a JSON object whose members end in `Count`: that is the shape discovery checks before it marks the
interface `supported`. The connector exports these as `smo_alarm_count_reported{severity=…}` for cross-checking
its own count of the list.

**4. The list.** `GET …/alarms` returned a map keyed by alarm ID (one entry shown):

```json
{
  "5": {
    "objectInstance": "ManagedElement=LAB-DU-1",
    "notificationId": 5,
    "alarmRaisedTime": "2026-12-13T18:03:44.904217+00:00",
    "alarmChangedTime": "2026-12-13T18:05:14.914290+00:00",
    "alarmType": "PROCESSING_ERROR_ALARM",
    "probableCause": "unspecified",
    "specificProblem": "SYNTHETIC demo fault",
    "perceivedSeverity": "CRITICAL",
    "additionalText": "fault-id 5",
    "ackState": "UNACKNOWLEDGED"
  }
}
```

Each member maps to a field of the connector's `Alarm` (`models/alarm.py`, `from_alarm_record`): `objectInstance`
→ `object_instance` (and `nf` = `ManagedElement=LAB-DU-1`), `perceivedSeverity` → `severity`, the three times →
`raised` / `changed` / `cleared`. Those fields are AlarmRecord members from TS 28.532.

**5. The same alarm through TM Forum TMF642** (`GET /tmf-api/alarm/v4/alarm?limit=1`, abbreviated):

```json
{"id": 7, "@type": "Alarm", "alarmType": "processingErrorAlarm", "perceivedSeverity": "critical",
 "state": "updated", "ackState": "unacknowledged",
 "alarmedObject": {"id": "ManagedElement=LAB-DU-1", "@type": "AlarmedObject"}}
```

Same fact, different information model: lower-camel-case enumerations, `alarmedObject` instead of
`objectInstance`, a `state` attribute. The TMF642 adapter (`adapters/tmforum/tmf642.py`, `to_alarm`) maps it into
the same `Alarm`, so everything downstream is identical. (The `id` is a number in TMF642 v4 and a string in v5;
the adapter accepts both.)

**6. Without a token.**

```
HTTP/1.1 401 Unauthorized
www-authenticate: Bearer realm="MiniSMO"
{"error":{"errorInfo":"Missing, invalid or revoked API token ...", ...}}
```

`401` with a `WWW-Authenticate: Bearer` challenge, as RFC 6750 §3 specifies. The connector counts it in
`smo_authentication_failures_total` and discovery reports `unauthorized`.

## 6.11 Exercises

1. Using the trace, write the URL the connector would call for alarms on a producer with
   `mns_root: https://oss.example/mns`, `mns_version: v1700`. *(Answer:
   `https://oss.example/mns/FaultSupervisionMnS/v1700/alarms`.)*
2. With MiniSMO running, repeat the trace with `curl -v` and your own token. Compare `alarmCount` with the number
   of entries in `GET …/alarms`.
3. Explain in two sentences why `smo_alarms_active` and `smo_alarm_count_reported` can differ for a few seconds.
4. Find `TS28532_FaultMnS.yaml` (3GPP Forge) and list which AlarmRecord members are required. Which ones did
   MiniSMO omit in the example, and why might that be allowed?

## 6.12 Knowledge check

1. Is "RESTCONF" a sufficient answer to "which standard does your northbound support"? Why not?
2. Which HTTP status classes does discovery treat as "not offered" and which as "not allowed"?
3. Why must a bearer token never appear in logs?
4. What two checks does a TLS client perform on a server certificate?
5. Why does the connector poll even when it is subscribed?

**Answers.** (1) No: RESTCONF is a protocol; the answer must name the data models (3GPP NRM YANG, O-RAN, or vendor
modules). (2) 404/405/501 → not offered; 401/403 → not allowed. (3) Anyone holding it can act as the client.
(4) Signed by a trusted CA; the requested host name is in the SANs. (5) Notifications can be lost or never sent; the
full list is the truth, as the live test showed.

## References

3GPP TS 28.532 (Generic management services), TS 32.158 (REST solution set design rules), TS 32.435 (PM XML);
TM Forum TMF630 (REST API design guidelines), TMF642 (Alarm Management); IETF RFC 6241 (NETCONF), RFC 7950 (YANG 1.1),
RFC 8040 (RESTCONF), RFC 6749 (OAuth 2.0), RFC 6750 (Bearer Token Usage), RFC 8446 (TLS 1.3). Versions as used by
MiniSMO 0.7.1: see `docs/STANDARDS-MATRIX.md`.
