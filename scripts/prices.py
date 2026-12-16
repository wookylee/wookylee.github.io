"""Shared price fetching for the site's data scripts.

Yahoo Finance first (one batched download, then per-ticker retries), Stooq as a
fallback for listed equities. Every series comes back as a pandas Series of
daily closes indexed by naive dates, dividend-adjusted where Yahoo provides it.
"""
from __future__ import annotations

import datetime as dt
import io
import math
import random
import time
import urllib.request
from typing import Callable

import pandas as pd

STOOQ_SUFFIX = {"": ".us", "HK": ".hk", "T": ".jp", "L": ".uk", "DE": ".de"}

Log = Callable[[str], None]


def _normalize(s: pd.Series) -> pd.Series:
    s = s.dropna().astype(float)
    idx = s.index
    if getattr(idx, "tz", None) is not None:
        idx = idx.tz_localize(None)
    s.index = pd.DatetimeIndex(idx).normalize()
    s = s[~s.index.duplicated(keep="last")].sort_index()
    return s[s > 0]


def fetch_yahoo(ticker: str, start: dt.date) -> pd.Series | None:
    import yfinance as yf

    df = yf.Ticker(ticker).history(start=start.isoformat(), interval="1d", auto_adjust=True, raise_errors=False)
    if df is None or df.empty or "Close" not in df:
        return None
    return _normalize(df["Close"])


def fetch_stooq(ticker: str, start: dt.date) -> pd.Series | None:
    if ticker.startswith("^") or "=" in ticker or "-" in ticker:
        return None  # indices, FX, futures and crypto use different symbols on Stooq
    base, _, suffix = ticker.partition(".")
    stooq_suffix = STOOQ_SUFFIX.get(suffix.upper())
    if stooq_suffix is None:
        return None
    symbol = (base.lstrip("0") if stooq_suffix == ".hk" else base).lower() + stooq_suffix
    with urllib.request.urlopen(f"https://stooq.com/q/d/l/?s={symbol}&i=d", timeout=20) as resp:
        text = resp.read().decode("utf-8", "replace")
    df = pd.read_csv(io.StringIO(text))
    if "Close" not in df or "Date" not in df:
        return None
    s = pd.Series(df["Close"].astype(float).values, index=pd.to_datetime(df["Date"]))
    return _normalize(s[s.index >= pd.Timestamp(start)])


def _batch_yahoo(tickers: list[str], start: dt.date, log: Log) -> dict[str, pd.Series]:
    try:
        import yfinance as yf

        df = yf.download(tickers, start=start.isoformat(), interval="1d", auto_adjust=True, group_by="ticker",
                         threads=True, progress=False)
    except Exception as exc:  # the batch is an optimisation; per-ticker retries follow
        log(f"batch download failed ({exc.__class__.__name__}: {exc})")
        return {}
    out = {}
    if df is None or df.empty:
        return out
    for t in tickers:
        try:
            col = df[t]["Close"] if isinstance(df.columns, pd.MultiIndex) else df["Close"]
        except KeyError:
            continue
        s = _normalize(col)
        if len(s):
            out[t] = s
    return out


def fetch_many(tickers: list[str], start: dt.date, log: Log, attempts: int = 3) -> dict[str, pd.Series]:
    """Fetch every ticker it can. Missing tickers are simply absent from the result."""
    tickers = list(dict.fromkeys(t for t in tickers if t))
    got = _batch_yahoo(tickers, start, log) if len(tickers) > 1 else {}
    for t in tickers:
        if t in got:
            continue
        series = None
        for attempt in range(attempts):
            for source in (fetch_yahoo, fetch_stooq):
                try:
                    series = source(t, start)
                except Exception as exc:
                    log(f"{t}: {source.__name__} failed ({exc.__class__.__name__}: {exc})")
                    series = None
                if series is not None and len(series):
                    break
            if series is not None and len(series):
                break
            time.sleep(2 * (attempt + 1))
        if series is not None and len(series):
            got[t] = series
    for t in tickers:
        log(f"{t}: {len(got[t])} days" if t in got else f"{t}: no data")
    return got


# --------------------------------------------------------------------------- demo data

US_HOLIDAYS_2026 = {dt.date(2026, m, d) for m, d in [(1, 1), (1, 19), (2, 16), (4, 3), (5, 25), (6, 19),
                                                      (7, 3), (9, 7), (11, 26), (12, 25)]}


def demo_series(spec: dict[str, tuple[float, float, float]], start: dt.date, end: dt.date,
                seed: int = 7) -> dict[str, pd.Series]:
    """Random-walk closes for local previews. spec maps ticker -> (start level, daily drift, daily vol)."""
    days = [d for d in pd.bdate_range(start.isoformat(), end.isoformat()) if d.date() not in US_HOLIDAYS_2026]
    rng = random.Random(seed)
    out = {}
    for t, (level, drift, vol) in spec.items():
        values = []
        regime = 1.0
        for k, _ in enumerate(days):
            if k % 120 == 0:
                regime = rng.choice([0.7, 1.0, 1.0, 1.6])
            level *= math.exp(rng.gauss(drift, vol * regime))
            values.append(level)
        out[t] = pd.Series(values, index=pd.DatetimeIndex(days))
    return out
