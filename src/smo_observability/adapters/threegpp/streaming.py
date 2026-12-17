"""3GPP TS 28.532 streaming data reporting, consumer side, for performance data.

The producer (the SMO) opens the connection, for a PerfMetricJob whose reportingCtrl.streamTarget names this
connector (TS 28.622 clause 4.3.33, CHOICE_4). The connector never creates that job.

  1. POST {streamTarget}/connections   connectionRequest {producer, streams[streamInfo]}
     (some producers use the operation table's names producerId / streamInfoList; both are accepted)
     -> 201, Location: {streamTarget}/connections/{connectionId}
  2. GET  {streamTarget}/connections/{connectionId}, upgraded to a WebSocket (RFC 6455)
  3. Binary frames, each one PDSUs message (TS 28.550 Annex I.1 GPB, as corrected for Rel-19):
       PDSUs        { repeated PDSUType pdsu = 1; }
       PDSUType     { bool info_frame_indicator = 1; FrameContent frame_content = 2; }
       FrameContent { oneof { InfoContent info_content = 1; DataContent data_content = 2; } }
       InfoContent  { string stream_type = 1; string serialization_format = 2; int64 stream_id = 3;
                      string meas_obj_dn = 4; string performance_metrics = 5; }      (names separated by commas)
       DataContent  { int64 stream_id = 1; google.protobuf.Timestamp granularity_period_end_time = 2;
                      repeated MeasValue standardized_meas_results = 3; repeated MeasValue vendor_specific_meas_results = 4; }
       MeasValue    { oneof { int64 integer_value = 1; double real_value = 2; string string_value = 3; ... } }
     One MeasValue per measurement, in the order of performance_metrics; an empty MeasValue means "no value in
     this period" (kept as unavailable, never as 0).
  4. Close frame ends the connection (terminateStreamingConnection).

Only serializationFormat GPB and streamType PERFORMANCE are handled. The decoder is a small hand-written proto3 wire
reader (varint, fixed64, length-delimited), bounded by the frame size limit.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

from ...collection.pm_xml import PmSample
from ...models.alarm import managed_element

INTERFACE = "3gpp-streaming-data-reporting-mns"
SERVICE_PATH = "/StreamingDataReportingMnS/v1800"


class StreamError(ValueError):
    pass


# ------------------------------------------------------------------ proto3 wire reader
def _varint(b: bytes, i: int) -> tuple[int, int]:
    n = shift = 0
    while True:
        if i >= len(b):
            raise StreamError("truncated varint")
        c = b[i]
        i += 1
        n |= (c & 0x7F) << shift
        if not c & 0x80:
            return n, i
        shift += 7
        if shift > 63:
            raise StreamError("varint too long")


def _int64(n: int) -> int:
    return n - (1 << 64) if n >= 1 << 63 else n


def fields(b: bytes) -> list[tuple[int, int, object]]:
    """(field number, wire type, value) for one message; value is int, bytes or a float for fixed64."""
    out = []
    i = 0
    while i < len(b):
        key, i = _varint(b, i)
        f, w = key >> 3, key & 7
        if f == 0:
            raise StreamError("field number 0")
        if w == 0:
            v, i = _varint(b, i)
        elif w == 1:
            if i + 8 > len(b):
                raise StreamError("truncated fixed64")
            v = struct.unpack("<d", b[i:i + 8])[0]
            i += 8
        elif w == 2:
            ln, i = _varint(b, i)
            if i + ln > len(b):
                raise StreamError("truncated length-delimited field")
            v = b[i:i + ln]
            i += ln
        elif w == 5:
            if i + 4 > len(b):
                raise StreamError("truncated fixed32")
            v = struct.unpack("<f", b[i:i + 4])[0]
            i += 4
        else:
            raise StreamError(f"unsupported wire type {w}")
        out.append((f, w, v))
    return out


def meas_value(b: bytes) -> Optional[float]:
    for f, w, v in fields(b):
        if f == 1 and w == 0:
            return float(_int64(v))
        if f == 2 and w == 1:
            return float(v)
        if f == 3 and w == 2:
            try:
                return float(v.decode())
            except (UnicodeDecodeError, ValueError):
                return None
    return None                                   # empty MeasValue or sub_counters: no single value


@dataclass
class Info:
    stream_id: int
    meas_obj_dn: str
    metrics: list[str]
    stream_type: str = "PERFORMANCE"
    serialization_format: str = "GPB"


@dataclass
class Data:
    stream_id: int
    end: Optional[datetime]
    values: list[Optional[float]] = field(default_factory=list)


def _info(b: bytes) -> Info:
    d = {f: v for f, _w, v in fields(b)}
    return Info(stream_id=_int64(int(d.get(3, 0))), meas_obj_dn=bytes(d.get(4, b"")).decode("utf-8", "replace"),
                metrics=[m.strip() for m in bytes(d.get(5, b"")).decode("utf-8", "replace").split(",") if m.strip()],
                stream_type=bytes(d.get(1, b"")).decode("utf-8", "replace") or "PERFORMANCE",
                serialization_format=bytes(d.get(2, b"")).decode("utf-8", "replace") or "GPB")


def _data(b: bytes) -> Data:
    sid, end, std, ven = 0, None, [], []
    for f, w, v in fields(b):
        if f == 1 and w == 0:
            sid = _int64(v)
        elif f == 2 and w == 2:
            ts = {ff: vv for ff, _ww, vv in fields(v)}
            secs, nanos = int(ts.get(1, 0)), int(ts.get(2, 0))
            end = datetime.fromtimestamp(secs + nanos / 1e9, timezone.utc) if secs else None
        elif f == 3 and w == 2:
            std.append(meas_value(v))
        elif f == 4 and w == 2:
            ven.append(meas_value(v))
    return Data(sid, end, std + ven)


def decode_pdsus(frame: bytes) -> list[Info | Data]:
    """All units of one PDSUs message, in order."""
    out: list[Info | Data] = []
    for f, w, unit in fields(frame):
        if f != 1 or w != 2:
            continue
        content = next((v for ff, ww, v in fields(unit) if ff == 2 and ww == 2), None)
        if content is None:
            raise StreamError("PDSU without frame_content")
        for ff, ww, v in fields(content):
            if ff == 1 and ww == 2:
                out.append(_info(v))
            elif ff == 2 and ww == 2:
                out.append(_data(v))
    return out


# ------------------------------------------------------------------ connection request
def streams_of(body: dict) -> tuple[str, list[dict]]:
    """(producer, streams) from a connectionRequest; accepts both namings in TS 28.532 (data type / operation
    table)."""
    if not isinstance(body, dict):
        raise StreamError("connectionRequest is a JSON object")
    producer = body.get("producer", body.get("producerId"))
    streams = body.get("streams", body.get("streamInfoList"))
    if not isinstance(producer, str) or not producer:
        raise StreamError("connectionRequest needs producer (or producerId)")
    if not isinstance(streams, list) or not streams:
        raise StreamError("connectionRequest needs streams (or streamInfoList)")
    for s in streams:
        if not isinstance(s, dict) or "streamId" not in s:
            raise StreamError("each stream needs streamId")
        if str(s.get("streamType", "PERFORMANCE")) != "PERFORMANCE":
            raise StreamError("only PERFORMANCE streams are consumed")
        if str(s.get("serializationFormat", "GPB")) != "GPB":
            raise StreamError("only GPB serialization is consumed")
    return producer, streams


def info_from_stream(s: dict) -> Optional[Info]:
    """Stream description announced in the connection request (additionalInfo performanceInfo-Type), if any."""
    add = s.get("additionalInfo") if isinstance(s.get("additionalInfo"), dict) else {}
    dn, metrics = add.get("measObjDn"), add.get("performanceMetrics")
    try:
        sid = int(str(s["streamId"]))
    except (KeyError, ValueError):
        return None
    if isinstance(dn, str) and isinstance(metrics, list):
        return Info(sid, dn, [str(m) for m in metrics])
    return None


class StreamMemory:
    """Per producer: last period end, granularity and the held first data unit of each stream id."""

    def __init__(self):
        self.last_end: dict[str, dict[int, datetime]] = {}
        self.granularity: dict[str, dict[int, int]] = {}
        self.pending: dict[str, dict[int, "Data"]] = {}


class Connection:
    """State of one producer connection: stream id -> what it measures; data units -> PM samples."""

    def __init__(self, cid: str, producer: str, max_streams: int, memory: Optional["StreamMemory"] = None):
        self.id = cid
        self.producer = producer
        self.max_streams = max_streams
        self.streams: dict[int, Info] = {}
        self.units = 0
        self.unknown_stream = 0
        self.opened = False
        m = memory or StreamMemory()
        # kept across connections of the same producer: a producer may open a new connection every period (stream
        # ids stay the same), and the granularity learnt on one connection holds for the next
        self.last_end = m.last_end.setdefault(producer, {})
        self.granularity = m.granularity.setdefault(producer, {})
        self.pending = m.pending.setdefault(producer, {})

    def learn(self, info: Info) -> None:
        if info.stream_id in self.streams or len(self.streams) < self.max_streams:
            self.streams[info.stream_id] = info

    def samples(self, units: list[Info | Data]) -> list[PmSample]:
        """PM samples for the data units. Stream units carry no granularity period, so it is taken from the
        distance between two consecutive period end times of the same stream: the first data unit of a stream is
        held until the second arrives (one period later), so every series gets its real granularity from the start."""
        out: list[PmSample] = []
        for u in units:
            self.units += 1
            if isinstance(u, Info):
                self.learn(u)
                continue
            info = self.streams.get(u.stream_id)
            if info is None:
                self.unknown_stream += 1
                continue
            sid = u.stream_id
            if sid not in self.granularity:
                prev = self.last_end.get(sid)
                if u.end is not None:
                    self.last_end[sid] = u.end
                if prev is None or u.end is None:
                    self.pending[sid] = u                  # wait for the next period to learn the granularity
                    continue
                delta = int((u.end - prev).total_seconds())
                if not 0 < delta <= 86400:
                    self.pending[sid] = u
                    continue
                self.granularity[sid] = delta
                held = self.pending.pop(sid, None)
                if held is not None:
                    out += self._to_samples(info, held, delta)
            out += self._to_samples(info, u, self.granularity[sid])
        return out

    @staticmethod
    def _to_samples(info: Info, u: Data, gran: Optional[int]) -> list[PmSample]:
        me = managed_element(info.meas_obj_dn)
        return [PmSample(me, "stream", name, info.meas_obj_dn, val, gran, u.end, False)
                for name, val in zip(info.metrics, u.values)]
