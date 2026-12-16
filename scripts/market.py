#!/usr/bin/env python3
"""Market data for the Macro and Companies sections.

Builds the macro dashboard (rates, FX, equities, volatility, commodities), the
price stats behind every company in the coverage list, the volatility-regime
read for a few benchmarks, and price history for tickers that notes mention.

Inputs   src/data/indicators.json  dashboard layout
         src/data/coverage.json    coverage universe (synced from the Drive "Coverage" sheet)
         src/content/notes/*.md    `tickers:` in each note's front matter
Output   src/data/market.json

    python scripts/market.py            # fetch prices (GitHub Actions)
    python scripts/market.py --offline  # empty data, no network
    python scripts/market.py --demo     # synthetic preview data (never commit)
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import re
import sys
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from prices import demo_series, fetch_many  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "src" / "data"
NOTES = ROOT / "src" / "content" / "notes"
KST = dt.timezone(dt.timedelta(hours=9))
LIVE_DATA = "https://wookylee.github.io/data/market.json"

# Volatility regime, after my vol_phase.py: 60-day realised vol ranked against the
# trailing two years; a regime flips after 5 straight days past the 70th/30th percentile,
# and counts as "new" for its first 40 trading days.
VOL_TICKERS = [("SOXX", "Semiconductors (SOXX)"), ("QQQ", "Nasdaq 100 (QQQ)"), ("SPY", "S&P 500 (SPY)")]
VOL_WINDOW, VOL_LOOKBACK, VOL_HI, VOL_LO, VOL_CONFIRM, VOL_NEW_DAYS = 60, 504, 70, 30, 5, 40
HISTORY_DAYS = 400  # calendar days of daily closes kept per ticker


def log(msg: str) -> None:
    print(f"[market] {msg}", file=sys.stderr)


def num(v, sig: int = 6):
    if v is None:
        return None
    v = float(v)
    if math.isnan(v) or math.isinf(v):
        return None
    if v == 0:
        return 0.0
    return round(v, max(0, sig - int(math.floor(math.log10(abs(v)))) - 1))


def note_tickers() -> list[str]:
    out = []
    for f in sorted(NOTES.glob("*.md")):
        m = re.search(r"^tickers:\s*(\[.*?\])\s*$", f.read_text(encoding="utf-8"), re.M)
        if m:
            try:
                out += [str(t) for t in json.loads(m.group(1))]
            except json.JSONDecodeError:
                log(f"{f.name}: could not read tickers")
    return out


# --------------------------------------------------------------------------- stats

def year_base(s: pd.Series, year: int):
    before = s[s.index < pd.Timestamp(year, 1, 1)]
    return (before.index[-1], float(before.iloc[-1])) if len(before) else (s.index[0], float(s.iloc[0]))


def series_stats(s: pd.Series, year: int) -> dict:
    last_ts = s.index[-1]
    base_ts, base = year_base(s, year)
    year_ago = s[s.index >= last_ts - pd.Timedelta(days=365)]
    r = np.log(s).diff().dropna()
    vol60 = float(r.iloc[-60:].std() * math.sqrt(252)) if len(r) >= 40 else None
    hist = s[s.index >= last_ts - pd.Timedelta(days=HISTORY_DAYS)]
    return {
        "asof": last_ts.date().isoformat(),
        "last": num(s.iloc[-1]),
        "prev": num(s.iloc[-2]) if len(s) > 1 else None,
        "chg1d": num(s.iloc[-1] / s.iloc[-2] - 1, 4) if len(s) > 1 else None,
        "base": base_ts.date().isoformat(),
        "ytd": num(s.iloc[-1] / base - 1, 4),
        "hi52": num(year_ago.max()), "lo52": num(year_ago.min()),
        "dd52": num(s.iloc[-1] / year_ago.max() - 1, 4),
        "vol60": num(vol60, 4),
        "d": [d.date().isoformat() for d in hist.index],
        "c": [num(v) for v in hist.values],
    }


def weekly(s: pd.Series, days: int = 365) -> list:
    s = s[s.index >= s.index[-1] - pd.Timedelta(days=days)]
    w = s.resample("W-FRI").last().dropna()
    if len(w) and w.index[-1] < s.index[-1]:
        w = pd.concat([w, s.iloc[-1:]])
    return [num(v, 5) for v in w.values]


def indicator(item: dict, got: dict[str, pd.Series], year: int) -> dict:
    kind = item.get("kind", "pct")
    if item.get("derived"):
        a, b = item["derived"]
        if a not in got or b not in got:
            return {**item, "missing": True}
        s = (pd.concat([got[a], got[b]], axis=1).dropna().pipe(lambda f: f.iloc[:, 0] - f.iloc[:, 1])) * 100
    else:
        if item["ticker"] not in got:
            return {**item, "missing": True}
        s = got[item["ticker"]]
    s = s.dropna()
    _, base = year_base(s, year)
    last, prev = float(s.iloc[-1]), float(s.iloc[-2])
    if kind == "yield":  # percent level; changes in basis points
        chg, ytd = (last - prev) * 100, (last - base) * 100
    elif kind in ("spread", "points"):  # level already in bp or points; changes in the same unit
        chg, ytd = last - prev, last - base
    else:
        chg, ytd = last / prev - 1, last / base - 1
    return {**item, "kind": kind, "asof": s.index[-1].date().isoformat(), "last": num(last), "chg": num(chg, 4),
            "ytd": num(ytd, 4), "spark": weekly(s)}


def vol_regime(close: pd.Series) -> dict | None:
    close = close.dropna()
    r = np.log(close).diff().dropna()
    rv = r.rolling(VOL_WINDOW).std() * math.sqrt(252)
    pct = rv.rolling(VOL_LOOKBACK, min_periods=VOL_LOOKBACK // 2).apply(
        lambda a: float((a <= a[-1]).mean() * 100), raw=True).dropna()
    if len(pct) < 30:
        return None
    raw = np.where(pct >= VOL_HI, "high", np.where(pct <= VOL_LO, "low", "mid"))
    regime, since_i, streak_state, streak = raw[0], 0, raw[0], 0
    for i, s in enumerate(raw):
        if s == streak_state:
            streak += 1
        else:
            streak_state, streak = s, 1
        if s != regime and streak >= VOL_CONFIRM:
            regime, since_i = s, i
    age = len(raw) - since_i
    pending = {"to": str(streak_state), "days": int(streak)} if streak_state != regime else None
    simple = close.pct_change().dropna().iloc[-VOL_LOOKBACK:]
    var95 = float(simple.quantile(0.05))
    cvar95 = float(simple[simple <= var95].mean())
    tail = pct.iloc[-252:]
    return {
        "state": str(regime), "phase": "new" if age <= VOL_NEW_DAYS else "sustained", "age": int(age),
        "since": pct.index[since_i].date().isoformat(), "pct": num(pct.iloc[-1], 3), "rv": num(rv.iloc[-1], 4),
        "pending": pending, "var95": num(var95, 4), "cvar95": num(cvar95, 4),
        "chart": {"d": [d.date().isoformat() for d in tail.index], "pct": [num(v, 3) for v in tail.values],
                  "rv": [num(v, 4) for v in rv.reindex(tail.index).values]},
    }


# --------------------------------------------------------------------------- demo

DEMO_LEVELS = {
    "^TNX": (4.25, 0.0, 0.006), "^IRX": (4.1, -0.0002, 0.003), "^TYX": (4.75, 0.0, 0.005),
    "DX-Y.NYB": (102, 0.0, 0.004), "KRW=X": (1400, 0.0001, 0.005), "JPY=X": (150, 0.0001, 0.006),
    "CNY=X": (7.2, -0.00005, 0.002), "^GSPC": (6000, 0.0004, 0.010), "^NDX": (21000, 0.0005, 0.013),
    "^SOX": (5000, 0.0012, 0.025), "^KS11": (2500, 0.0018, 0.014), "^N225": (39000, 0.0006, 0.013),
    "^HSI": (20000, 0.0006, 0.015), "^VIX": (16, 0.0, 0.06), "^MOVE": (95, 0.0, 0.03),
    "CL=F": (70, -0.0004, 0.02), "GC=F": (2700, 0.0011, 0.010), "HG=F": (4.2, 0.0005, 0.015),
    "BTC-USD": (95000, 0.0002, 0.03),
}


def demo_prices(tickers: list[str]) -> dict[str, pd.Series]:
    spec = {t: DEMO_LEVELS.get(t, (100 + 40 * (i % 7), 0.0005 + 0.0002 * ((i % 5) - 2), 0.018 + 0.003 * (i % 4)))
            for i, t in enumerate(tickers)}
    return demo_series(spec, dt.date(2023, 11, 1), dt.date(2026, 12, 15), seed=11)


# --------------------------------------------------------------------------- main

def build(demo: bool, offline: bool) -> dict:
    now = dt.datetime.now(KST)
    groups = json.loads((DATA / "indicators.json").read_text(encoding="utf-8"))
    coverage = json.loads((DATA / "coverage.json").read_text(encoding="utf-8"))

    ind_tickers = [i["ticker"] for g in groups for i in g["items"] if i.get("ticker")]
    ind_tickers += [t for g in groups for i in g["items"] for t in i.get("derived", [])]
    cov_tickers = [c["ticker"] for c in coverage] + [c.get("bench") for c in coverage if c.get("bench")]
    tickers = list(dict.fromkeys(ind_tickers + cov_tickers + note_tickers() + [t for t, _ in VOL_TICKERS]))
    start = now.date() - dt.timedelta(days=3 * 365 + 40)

    if offline:
        got = {}
    elif demo:
        got = demo_prices(tickers)
    else:
        got = fetch_many(tickers, start, log)
        if len(got) < len(tickers) * 0.5:
            raise RuntimeError(f"only {len(got)} of {len(tickers)} tickers came back")

    year = max((s.index[-1] for s in got.values()), default=pd.Timestamp(now.date())).year
    series = {t: series_stats(s, year) for t, s in got.items() if len(s) > 5}
    indicators = [{"group": g["group"], "items": [indicator(i, got, year) for i in g["items"]]} for g in groups]
    vol = []
    for t, label in VOL_TICKERS:
        if t in got:
            v = vol_regime(got[t])
            if v:
                vol.append({"ticker": t, "label": label, **v})
    asof = max((v["asof"] for v in series.values()), default=None)
    return {
        "generated": now.isoformat(timespec="minutes"),
        "demo": demo,
        "year": year,
        "asof": asof,
        "indicators": indicators,
        "vol": vol,
        "vol_method": {"window": VOL_WINDOW, "lookback": VOL_LOOKBACK, "hi": VOL_HI, "lo": VOL_LO,
                       "confirm": VOL_CONFIRM, "new_days": VOL_NEW_DAYS},
        "series": series,
        "missing": sorted(set(tickers) - set(series)),
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--demo", action="store_true", help="synthetic preview data")
    ap.add_argument("--offline", action="store_true", help="empty data, no network")
    args = ap.parse_args()
    try:
        out = build(args.demo, args.offline)
    except RuntimeError as exc:
        log(f"{exc}; reusing the last deployed data")
        try:
            with urllib.request.urlopen(LIVE_DATA, timeout=20) as resp:
                out = json.loads(resp.read().decode("utf-8"))
        except Exception as fallback_exc:
            raise SystemExit(f"no prices and no previous data ({fallback_exc})")
        out["stale"] = True
    (DATA / "market.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    log(f"done: as of {out['asof']}, {len(out['series'])} series, missing {out.get('missing')}")


if __name__ == "__main__":
    main()
