"""3GPP TS 28.312 intent fulfilment reports, read over the Provisioning MnS.

GET {ProvMnS}/<…/IntentHandlingFunction=<id>/IntentReport=<id>> returns an IntentReport with
intentFulfilmentReport {intentFulfilmentInfo {fulfilmentStatus, notFulfilledState},
expectationFulfilmentResults [{expectationId, expectationFulfilmentInfo, targetFulfilmentResults [...]}]}.
The Stage 3 YAML of some releases spells members differently (expectationFulfilmentResult,
targetFulfilmentResult); both spellings are read.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from .provisioning import ProvMnS

INTERFACE = "3gpp-intent-report"


@dataclass
class TargetResult:
    expectation: str
    target: str
    status: Optional[str]
    achieved: Optional[float]


@dataclass
class IntentStatus:
    report_dn: str
    intent: str
    status: Optional[str]                  # FULFILLED | NOT_FULFILLED | None
    not_fulfilled_state: Optional[str]
    targets: list[TargetResult] = field(default_factory=list)


def _num(v) -> Optional[float]:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def parse_report(report_dn: str, body: dict) -> IntentStatus:
    attrs = body.get("attributes") if isinstance(body.get("attributes"), dict) else body
    fr = attrs.get("intentFulfilmentReport") or {}
    info = fr.get("intentFulfilmentInfo") or {}
    intent = str(attrs.get("intentReference") or report_dn)
    st = IntentStatus(report_dn, intent, info.get("fulfilmentStatus"),
                      info.get("notFulfilledState") or info.get("notFullfilledState"))
    for er in fr.get("expectationFulfilmentResults") or fr.get("expectationFulfilmentResult") or []:
        eid = str(er.get("expectationId") or er.get("expectaitonId") or "")
        for tr in er.get("targetFulfilmentResults") or er.get("targetFulfilmentResult") or []:
            st.targets.append(TargetResult(eid, str(tr.get("targetName") or ""),
                                           (tr.get("targetFulfilmentInfo") or {}).get("fulfilmentStatus"),
                                           _num(tr.get("targetAchievedValue"))))
    return st


class IntentReports:
    def __init__(self, prov: ProvMnS):
        self.prov = prov

    async def read(self, report_dn: str) -> IntentStatus:
        return parse_report(report_dn, await self.prov.read(report_dn))
