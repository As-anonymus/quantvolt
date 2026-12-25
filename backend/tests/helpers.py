import numpy as np
import pandas as pd

from tests.test_market import ts


def synthetic(days=14, seed=1, drift=0.0, start=1000.0, volume=10_000):
    """Random-walk candles for tests only. Never used by the application."""
    rng = np.random.default_rng(seed)
    rows, px = [], start
    day0 = pd.Timestamp("2026-06-01")
    for d in pd.bdate_range(day0, periods=days):
        t0 = ts(f"{d.date()}T09:15")
        for i in range(75):
            o = px
            c = o * (1 + drift + rng.normal(0, 0.0012))
            h, l = max(o, c) * (1 + abs(rng.normal(0, 0.0005))), min(o, c) * (1 - abs(rng.normal(0, 0.0005)))
            rows.append((t0 + 300 * i, o, h, l, c, float(rng.integers(volume // 2, volume * 2))))
            px = c
    return pd.DataFrame(rows, columns=["ts", "open", "high", "low", "close", "volume"])
