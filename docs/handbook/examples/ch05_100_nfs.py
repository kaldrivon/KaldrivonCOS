#!/usr/bin/env python3
"""Chapter 5 example: collect "alarms" from 100 simulated network functions (SYNTHETIC; no network).

Each NF answers after 50-150 ms; NF-042 never answers (a hung element). Four strategies:
  1. sequential, no timeout       -> stuck forever on NF-042 (we stop it after 5 s to show it)
  2. sequential with a 1 s timeout
  3. concurrent (asyncio.gather) with a semaphore of 10 and a 1 s timeout per NF
  4. as 3, plus retries with exponential backoff and jitter for failures
Run: python3 ch05_100_nfs.py
"""
import asyncio
import random
import time

random.seed(7)
DELAYS = {f"NF-{i:03d}": random.uniform(0.05, 0.15) for i in range(100)}
HUNG = "NF-042"


async def get_alarms(nf: str) -> list[str]:
    """Pretend network call: await gives control back to the event loop while we 'wait for the network'."""
    if nf == HUNG:
        await asyncio.Event().wait()           # never completes
    await asyncio.sleep(DELAYS[nf])
    return [f"{nf}: alarm"] if int(nf[3:]) % 10 == 0 else []


async def sequential(timeout=None):
    out, failed = [], []
    for nf in DELAYS:
        try:
            out += await asyncio.wait_for(get_alarms(nf), timeout) if timeout else await get_alarms(nf)
        except asyncio.TimeoutError:
            failed.append(nf)
    return out, failed


async def concurrent(limit=10, timeout=1.0, retries=0):
    sem = asyncio.Semaphore(limit)             # at most `limit` requests in flight: protects the producer

    async def one(nf):
        for attempt in range(retries + 1):
            try:
                async with sem:
                    return await asyncio.wait_for(get_alarms(nf), timeout)
            except asyncio.TimeoutError:
                if attempt == retries:
                    raise
                await asyncio.sleep(random.uniform(0, 0.1 * 2 ** attempt))   # backoff with full jitter
    results = await asyncio.gather(*(one(nf) for nf in DELAYS), return_exceptions=True)
    out = [a for r in results if isinstance(r, list) for a in r]
    failed = [nf for nf, r in zip(DELAYS, results) if isinstance(r, Exception)]
    return out, failed


async def main():
    t = time.perf_counter()
    try:
        await asyncio.wait_for(sequential(), 5)
    except asyncio.TimeoutError:
        print(f"1 sequential, no timeout : still stuck after {time.perf_counter() - t:.1f} s (hung on {HUNG})")
    for label, coro in (("2 sequential, 1 s timeout", sequential(timeout=1.0)),
                        ("3 concurrent, limit 10  ", concurrent()),
                        ("4 concurrent + 2 retries", concurrent(retries=2))):
        t = time.perf_counter()
        alarms, failed = await coro
        print(f"{label}: {time.perf_counter() - t:5.2f} s, {len(alarms)} alarms, failed: {failed}")


if __name__ == "__main__":
    asyncio.run(main())
