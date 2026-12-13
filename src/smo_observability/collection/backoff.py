"""Exponential backoff with full jitter, bounded."""
from __future__ import annotations

import random


class Backoff:
    def __init__(self, base_s: float = 2.0, cap_s: float = 300.0):
        self.base = base_s
        self.cap = cap_s
        self.failures = 0

    def next_delay(self) -> float:
        self.failures += 1
        return random.uniform(0, min(self.cap, self.base * (2 ** (self.failures - 1))))

    def reset(self) -> None:
        self.failures = 0
