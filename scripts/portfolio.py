#!/usr/bin/env python3
"""Model portfolio.

Fetches prices and builds the model NAV, year-to-date curves, per-position
results and the wafer map data.

Inputs   src/data/settings.json   benchmarks, wafer colour bins
         src/data/positions.json  position log (synced from the Drive "Positions" sheet)
Output   src/data/portfolio.json  what the site reads

    python scripts/portfolio.py            # fetch prices and compute (GitHub Actions)
    python scripts/portfolio.py --offline  # empty data, no network (local check)
    python scripts/portfolio.py --demo     # synthetic preview data (never commit)
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import sys
import urllib.request
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from prices import demo_series, fetch_many  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "src" / "data"
KST = dt.timezone(dt.timedelta(hours=9))
LIVE_DATA = "https://wookylee.github.io/data/portfolio.json"


class PriceError(RuntimeError):
    pass


def log(msg: str) -> None:
    print(f"[portfolio] {msg}", file=sys.stderr)


def as_date(v):
    if v in (None, ""):
        return None
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    return dt.date.fromisoformat(str(v)[:10])


def clean(v, digits: int = 6):
    if v is None:
        return None
    v = float(v)
    return None if math.isnan(v) or math.isinf(v) else round(v, digits)


# --------------------------------------------------------------------------- inputs

def load_inputs(demo: bool):
    settings = json.loads((DATA / "settings.json").read_text(encoding="utf-8"))
    benchmarks = settings.get("benchmarks") or [{"ticker": "SOXX", "label": "SOXX"}]
    bins = tuple(settings.get("wafer_bins") or (0.0025, 0.015, 0.03))
    raw = demo_positions() if demo else json.loads((DATA / "positions.json").read_text(encoding="utf-8"))
    positions = []
    for i, p in enumerate(raw):
        entry, exit_ = as_date(p.get("entry")), as_date(p.get("exit"))
        weight = float(p.get("weight") or 0)
        if not p.get("ticker") or entry is None or not 0 < weight <= 1:
            log(f"position {i + 1} skipped (needs ticker, entry date and a weight between 0 and 1): {p.get('ticker')}")
            continue
        if exit_ and exit_ <= entry:
            log(f"{p['ticker']}: exit date is before the entry date, skipped")
            continue
        positions.append({**p, "id": f"{p['ticker']}-{entry}", "entry": entry, "exit": exit_, "weight": weight})
    positions.sort(key=lambda p: p["entry"])
    return settings, benchmarks, bins, positions


def demo_positions() -> list[dict]:
    """Preview-only positions."""
    rows = [("DEMO-A", "Example company A", "2026-02-09", "2026-04-17", 0.35),
            ("DEMO-B", "Example company B", "2026-06-01", "2026-08-21", 0.30),
            ("DEMO-C", "Example company C", "2026-10-19", None, 0.35)]
    out = []
    for t, name, entry, exit_, w in rows:
        out.append({
            "ticker": t, "name": name, "entry": entry, "exit": exit_, "weight": w, "note": "why-this-notebook",
            "evidence": [{"label": "Quarterly results", "text": "Demo data: revenue growth accelerated, guidance raised"},
                         {"label": "Versus peers", "text": "Demo data: faster growth and higher operating margin than peers"},
                         {"label": "Market position", "text": "Demo data: share gains at the largest customers"}],
            "exit_rule": "Demo data: exit if next quarter's revenue growth slows from this quarter",
            "review": "Demo data: did the numbers behind the entry hold up the following quarter?" if exit_ else "",
        })
    return out


def demo_prices(tickers: list[str], asof: dt.date) -> pd.DataFrame:
    profiles = [(100, 0.0011, 0.021), (100, 0.0007, 0.012), (100, 0.0016, 0.030), (100, 0.0004, 0.026),
                (100, -0.0002, 0.024)]
    spec = {t: profiles[i % len(profiles)] for i, t in enumerate(tickers)}
    return pd.DataFrame(demo_series(spec, dt.date(2025, 11, 3), asof)).sort_index()


# --------------------------------------------------------------------------- analysis

def analyze(prices: pd.DataFrame, positions: list[dict], benchmarks: list[dict], today: dt.date) -> dict:
    bench_keys = [b["ticker"] for b in benchmarks]
    if prices.empty:
        return {"year": today.year, "asof": None, "base": None, "has_model": False, "window": [],
                "series": [], "daily": [], "positions": [dict(p, status="closed" if p["exit"] else "open") for p in positions]}

    px = prices.sort_index().ffill()
    asof = px.index[-1].date()
    year = asof.year
    year_start = pd.Timestamp(year, 1, 1)
    before = px.index[px.index < year_start]
    base_ts = before[-1] if len(before) else px.index[0]
    dates = px.index

    def eff(d):  # that date, or the first trading day after it
        later = dates[dates >= pd.Timestamp(d)]
        return later[0] if len(later) else None

    # Model: buy the weight at the entry-day close, sell at the exit-day close
    entries, exits = {}, {}
    for p in positions:
        if p["ticker"] not in px.columns:
            continue
        e = eff(p["entry"])
        if e is not None:
            entries.setdefault(e, []).append(p)
        if p["exit"]:
            x = eff(p["exit"])
            if x is not None:
                exits.setdefault(x, []).append(p)

    cash, holdings, nav, exposed = 100.0, {}, [], False
    for d in dates:
        for p in exits.get(d, []):
            if p["id"] in holdings:
                t, sh = holdings.pop(p["id"])
                cash += sh * px.at[d, t]
        value = cash + sum(sh * px.at[d, t] for t, sh in holdings.values())
        for p in entries.get(d, []):
            price = px.at[d, p["ticker"]]
            if pd.isna(price) or price <= 0:
                continue
            amount = p["weight"] * value
            holdings[p["id"]] = (p["ticker"], amount / price)
            cash -= amount
        if cash < -1e-6:
            log(f"{d.date()}: weights add up to more than 100%")
        if holdings and d >= year_start:
            exposed = True
        nav.append(cash + sum(sh * px.at[d, t] for t, sh in holdings.values()))
    nav = pd.Series(nav, index=dates)

    window = px.index[px.index >= base_ts]
    series = []
    if exposed:
        series.append({"key": "model", "label": "Model portfolio", "short": "Model", "role": "model",
                       "values": nav.loc[window] / nav.loc[base_ts] - 1})
    for b in benchmarks:
        t = b["ticker"]
        if t not in px.columns or pd.isna(px.at[base_ts, t]):
            continue
        label = b.get("label") or t
        series.append({"key": t, "label": label, "short": label, "role": "bench",
                       "values": px.loc[window, t] / px.at[base_ts, t] - 1})
    for s in series:
        s["ytd"] = float(s["values"].iloc[-1])

    # Daily returns: benchmarks on their own trading days (NaN on holidays), the model on its NAV
    rets = {s["key"]: (nav.pct_change() if s["role"] == "model"
                       else prices[s["key"]].dropna().pct_change().reindex(window)) for s in series}
    daily = [{"date": d.date(), **{k: float(r.at[d]) for k, r in rets.items()}} for d in window[window >= year_start]]

    rows = []
    for p in positions:
        row = dict(p)
        row["status"] = "closed" if p["exit"] and p["exit"] <= asof else "open"
        row["bench"] = p.get("benchmark") or (bench_keys[0] if bench_keys else None)
        row.update(ret=None, bench_ret=None, excess=None)
        end_date = p["exit"] if row["status"] == "closed" else asof
        row["days"] = max((end_date - p["entry"]).days, 0)
        t = p["ticker"]
        if t in prices.columns:
            s = prices[t].dropna()
            e_idx = s.index[s.index >= pd.Timestamp(p["entry"])]
            if len(e_idx):
                e = e_idx[0]
                x_idx = s.index[s.index >= pd.Timestamp(p["exit"])] if row["status"] == "closed" else s.index[-1:]
                x = x_idx[0] if len(x_idx) else s.index[-1]
                row["ret"] = float(s.at[x] / s.at[e] - 1)
                if row["bench"] in prices.columns:
                    b = prices[row["bench"]].dropna()
                    b0, b1 = b.asof(e), b.asof(x)
                    if pd.notna(b0) and pd.notna(b1) and b0 > 0:
                        row["bench_ret"] = float(b1 / b0 - 1)
                        row["excess"] = row["ret"] - row["bench_ret"]
        rows.append(row)

    return {"year": year, "asof": asof, "base": base_ts.date(), "has_model": exposed, "window": list(window),
            "series": series, "daily": daily, "positions": rows}


# --------------------------------------------------------------------------- wafer

def wafer_layout(n: int, edge: float = 0.32):
    """Smallest circle (in die units) that holds at least n whole dies."""
    for r10 in range(60, 200):
        r = r10 / 10
        k = math.ceil(r) + 1
        full, partial = [], []
        for j in range(-k, k):
            for i in range(-k, k):
                corners = [(i, j), (i + 1, j), (i, j + 1), (i + 1, j + 1)]
                if all(x * x + y * y <= (r - edge) ** 2 for x, y in corners):
                    full.append((i, j))
                elif any(x * x + y * y < r * r for x, y in corners):
                    partial.append((i, j))
        if len(full) >= n:
            return r, full, partial
    raise ValueError("wafer too large")


def wafer(an: dict, bins) -> dict:
    year = an["year"]
    days = [dt.date(year, 1, 1) + dt.timedelta(days=k) for k in range(366)]
    days = [d for d in days if d.year == year and d.weekday() < 5]
    hero = an["series"][0] if an["series"] else None
    traded = {row["date"]: row.get(hero["key"]) for row in an["daily"]} if hero else {}
    last = an["asof"]
    lo, mid, hi = bins

    r, full, partial = wafer_layout(len(days))
    unit, gap, pad = 12.0, 1.6, 8.0
    c = pad + r * unit
    w = unit - gap
    dies, counts = [], {"up": 0, "down": 0, "flat": 0}
    for k, (i, j) in enumerate(full):
        x, y = round(c + i * unit + gap / 2, 1), round(c + j * unit + gap / 2, 1)
        if k >= len(days):
            dies.append({"x": x, "y": y, "k": "spare"})
            continue
        d = days[k]
        die = {"x": x, "y": y, "d": d.isoformat()}
        if last is None or d > last:
            die["k"] = "future"
        elif d not in traded or traded[d] is None or math.isnan(traded[d]):
            die.update(k="closed", i=k)
        else:
            v = traded[d]
            a = abs(v)
            if a < lo:
                cls = "die-0"
                counts["flat"] += 1
            else:
                step = 1 if a < mid else 2 if a < hi else 3
                cls = f"die-{'u' if v > 0 else 'd'}{step}"
                counts["up" if v > 0 else "down"] += 1
            die.update(k="day", c=cls, r=round(v, 5), i=k, last=(d == last))
        dies.append(die)
    edges = [{"x": round(c + i * unit + gap / 2, 1), "y": round(c + j * unit + gap / 2, 1)} for i, j in partial]
    return {"size": round(2 * c), "c": round(c, 1), "r": round(r * unit, 1), "w": round(w, 2), "dies": dies,
            "edges": edges, "days": len(days), "counts": counts,
            "hero": {"key": hero["key"], "label": hero["label"]} if hero else None}


# --------------------------------------------------------------------------- tables

def month_end_rows(an: dict) -> list[dict]:
    if not an["series"]:
        return []
    frame = pd.DataFrame({s["key"]: s["values"].values for s in an["series"]}, index=pd.DatetimeIndex(an["window"]))
    frame = frame[frame.index.year == an["year"]]
    out = []
    for _, grp in frame.groupby([frame.index.year, frame.index.month]):
        last = grp.index[-1]
        out.append({"date": last.date().isoformat(), "values": [clean(grp.at[last, s["key"]]) for s in an["series"]]})
    return out


def month_summary(an: dict, lo: float) -> list[dict]:
    if not an["series"]:
        return []
    key = an["series"][0]["key"]
    rows = {}
    for row in an["daily"]:
        v = row.get(key)
        if v is None or math.isnan(v):
            continue
        r = rows.setdefault(row["date"].month, {"month": row["date"].month, "days": 0, "up": 0, "down": 0, "flat": 0, "g": 1.0})
        r["days"] += 1
        r["g"] *= 1 + v
        if abs(v) < lo:
            r["flat"] += 1
        elif v > 0:
            r["up"] += 1
        else:
            r["down"] += 1
    return [{**{k: v for k, v in rows[m].items() if k != "g"}, "ret": clean(rows[m]["g"] - 1)} for m in sorted(rows)]


def closed_stats(rows: list[dict]):
    done = [p for p in rows if p["status"] == "closed" and p.get("ret") is not None]
    if not done:
        return None
    ex = [p["excess"] for p in done if p.get("excess") is not None]
    return {"n": len(done), "wins": sum(1 for p in done if p["ret"] > 0), "n_ex": len(ex),
            "beat": sum(1 for e in ex if e > 0), "avg_excess": clean(sum(ex) / len(ex)) if ex else None,
            "avg_days": round(sum(p["days"] for p in done) / len(done))}


# --------------------------------------------------------------------------- main

def build(demo: bool, offline: bool) -> dict:
    settings, benchmarks, bins, positions = load_inputs(demo)
    now = dt.datetime.now(KST)
    tickers = list(dict.fromkeys([b["ticker"] for b in benchmarks] + [p["ticker"] for p in positions]))
    # Missing benchmark prices mean the price service is down: fall back to the last deployed data.
    # A wrong position ticker only blanks that position's card.
    required = {b["ticker"] for b in benchmarks}
    start = min([dt.date(now.year, 1, 1) - dt.timedelta(days=20)] + [p["entry"] - dt.timedelta(days=10) for p in positions])

    if demo:
        prices = demo_prices(tickers, dt.date(2026, 12, 15))
    elif offline:
        prices = pd.DataFrame()
    else:
        got = fetch_many(tickers, start, log)
        missing = sorted(required - set(got))
        if missing:
            raise PriceError(f"no prices for {', '.join(missing)}")
        prices = pd.DataFrame(got).sort_index()
    an = analyze(prices, positions, benchmarks, now.date())

    positions_out = []
    for p in an["positions"]:
        positions_out.append({
            "id": p["id"], "ticker": p["ticker"], "name": p.get("name") or "", "status": p["status"],
            "entry": p["entry"].isoformat(), "exit": p["exit"].isoformat() if p.get("exit") else None,
            "weight": p["weight"], "evidence": p.get("evidence") or [], "exit_rule": p.get("exit_rule") or "",
            "review": p.get("review") or "", "note": p.get("note") or "", "bench": p.get("bench"),
            "ret": clean(p.get("ret")), "bench_ret": clean(p.get("bench_ret")), "excess": clean(p.get("excess")),
            "days": p.get("days"),
        })
    open_first = sorted(positions_out, key=lambda p: (p["status"] != "open", p["exit"] or "", p["entry"]))

    return {
        "generated": now.isoformat(timespec="minutes"),
        "demo": demo,
        "year": an["year"],
        "asof": an["asof"].isoformat() if an["asof"] else None,
        "base": an["base"].isoformat() if an["base"] else None,
        "has_model": an["has_model"],
        "domain": [(an["base"] or dt.date(an["year"], 1, 1)).isoformat(), dt.date(an["year"], 12, 31).isoformat()],
        "dates": [d.date().isoformat() for d in an["window"]],
        "series": [{"key": s["key"], "label": s["label"], "short": s["short"], "role": s["role"],
                    "ytd": clean(s["ytd"]), "values": [clean(v) for v in s["values"].tolist()]} for s in an["series"]],
        "positions": open_first,
        "closed_stats": closed_stats(an["positions"]),
        "month_rows": month_end_rows(an),
        "month_summary": month_summary(an, bins[0]),
        "daily": [{"date": row["date"].isoformat(), "values": {k: clean(v) for k, v in row.items() if k != "date"}}
                  for row in an["daily"]],
        "wafer": wafer(an, bins),
        "bins": list(bins),
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--demo", action="store_true", help="synthetic preview data")
    ap.add_argument("--offline", action="store_true", help="empty data, no network")
    args = ap.parse_args()
    try:
        out = build(args.demo, args.offline)
    except PriceError as exc:
        # Price service down: reuse the result that is live on the site right now
        log(f"{exc}; reusing the last deployed data")
        try:
            with urllib.request.urlopen(LIVE_DATA, timeout=20) as resp:
                out = json.loads(resp.read().decode("utf-8"))
        except Exception as fallback_exc:
            raise SystemExit(f"no prices and no previous data ({fallback_exc})")
        out["stale"] = True
    (DATA / "portfolio.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    log(f"done: as of {out['asof']}, series {[s['key'] for s in out['series']]}, {len(out['positions'])} positions")


if __name__ == "__main__":
    main()
