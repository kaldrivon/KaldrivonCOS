"""Structured events: one JSON object per line on standard output.

Under Juju, Pebble forwards the workload's stdout to Loki (the `logging` relation); under plain Kubernetes any log
collector that reads container output picks them up. Each line carries `event` (what happened), `source` and the
event's fields. Lines never contain credentials (values pass through security.redact).
"""
from __future__ import annotations

import json
import sys
import threading
from datetime import datetime, timezone
from typing import IO, Callable, Optional

from ..security import redact


class EventSink:
    def __init__(self, stream: Optional[IO[str]] = None, on_emit: Optional[Callable[[dict], None]] = None):
        self._stream = stream or sys.stdout
        self._lock = threading.Lock()
        self._on_emit = on_emit
        self.emitted = 0

    def emit(self, event: str, level: str = "info", **fields) -> dict:
        rec = {"ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"), "level": level,
               "logger": "smo_observability.events", "event": event, **redact.value(fields)}
        line = json.dumps(rec, separators=(",", ":"), default=str)
        with self._lock:
            self._stream.write(line + "\n")
            self._stream.flush()
            self.emitted += 1
        if self._on_emit:
            self._on_emit(rec)
        return rec
