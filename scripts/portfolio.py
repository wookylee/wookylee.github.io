#!/usr/bin/env python3
"""모델 포트폴리오 계산.

시세를 받아 모델 NAV, 연초 대비 곡선, 포지션별 성과, 웨이퍼 맵 데이터를 만든다.

입력  src/data/settings.json   비교 지수, 웨이퍼 색 단계
      src/data/positions.json  포지션 기록 (드라이브 positions 시트에서 동기화)
출력  src/data/portfolio.json  사이트가 읽는 데이터

    python scripts/portfolio.py            # 시세를 받아 계산 (GitHub Actions)
    python scripts/portfolio.py --offline  # 시세 없이 빈 데이터만 (로컬 확인용)
    python scripts/portfolio.py --demo     # 가상 데이터 미리보기 (커밋 금지)
"""
from __future__ import annotations

import argparse
import datetime as dt
import io
import json
import math
import random
import sys
import time
import urllib.request
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "src" / "data"
KST = dt.timezone(dt.timedelta(hours=9))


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
    bins = tuple(settings.get("wafer_bins") or (0.002, 0.012, 0.025))
    raw = demo_positions() if demo else json.loads((DATA / "positions.json").read_text(encoding="utf-8"))
    positions = []
    for i, p in enumerate(raw):
        entry, exit_ = as_date(p.get("entry")), as_date(p.get("exit"))
        weight = float(p.get("weight") or 0)
        if not p.get("ticker") or entry is None or not 0 < weight <= 1:
            log(f"{i + 1}번째 포지션은 티커·진입일·비중(0~1)이 없어 건너뜁니다: {p.get('ticker')}")
            continue
        if exit_ and exit_ <= entry:
            log(f"{p['ticker']}: 청산일이 진입일보다 빨라 건너뜁니다")
            continue
        positions.append({**p, "id": f"{p['ticker']}-{entry}", "entry": entry, "exit": exit_, "weight": weight})
    positions.sort(key=lambda p: p["entry"])
    return settings, benchmarks, bins, positions


def demo_positions() -> list[dict]:
    """미리보기 전용 가상 포지션."""
    rows = [("DEMO-A", "예시 종목 A", "2026-02-09", "2026-04-17", 0.35),
            ("DEMO-B", "예시 종목 B", "2026-06-01", "2026-08-21", 0.30),
            ("DEMO-C", "예시 종목 C", "2026-10-19", None, 0.35)]
    out = []
    for t, name, entry, exit_, w in rows:
        out.append({
            "ticker": t, "name": name, "entry": entry, "exit": exit_, "weight": w, "note": "start",
            "evidence": [{"label": "분기 실적", "text": "가상 데이터: 매출 성장률 가속, 가이던스 상향"},
                         {"label": "경쟁사 대비", "text": "가상 데이터: 경쟁사보다 높은 성장률과 영업이익률"},
                         {"label": "시장 포지션", "text": "가상 데이터: 핵심 고객 점유율 확대"}],
            "exit_rule": "가상 데이터: 다음 분기 매출 성장률이 전분기보다 낮아지면 청산",
            "review": "가상 데이터: 근거로 삼은 숫자가 다음 분기에도 이어졌는지 적는 자리" if exit_ else "",
        })
    return out


# --------------------------------------------------------------------------- prices

STOOQ_SUFFIX = {"": ".us", "HK": ".hk", "T": ".jp", "L": ".uk", "DE": ".de"}
LIVE_DATA = "https://wookylee.github.io/data/portfolio.json"


class PriceError(RuntimeError):
    pass


def fetch_yahoo(ticker: str, start: dt.date):
    import yfinance as yf

    df = yf.Ticker(ticker).history(start=start.isoformat(), interval="1d", auto_adjust=True, raise_errors=False)
    if df is None or df.empty or "Close" not in df:
        return None
    s = df["Close"].dropna().astype(float)
    idx = s.index
    if getattr(idx, "tz", None) is not None:
        idx = idx.tz_localize(None)
    s.index = pd.DatetimeIndex(idx).normalize()
    return s[~s.index.duplicated(keep="last")]


def fetch_stooq(ticker: str, start: dt.date):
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
    return s[s.index >= pd.Timestamp(start)].dropna()


def fetch_prices(tickers: list[str], required: set[str], start: dt.date) -> pd.DataFrame:
    got = {}
    for t in tickers:
        series = None
        for attempt in range(3):
            for source in (fetch_yahoo, fetch_stooq):
                try:
                    series = source(t, start)
                except Exception as exc:
                    log(f"{t}: {source.__name__} 실패 ({exc.__class__.__name__}: {exc})")
                    series = None
                if series is not None and len(series):
                    break
            if series is not None and len(series):
                break
            time.sleep(3 * (attempt + 1))
        if series is not None and len(series):
            got[t] = series
            log(f"{t}: {len(series)}일")
        elif t in required:
            raise PriceError(f"{t}: 시세를 받지 못했습니다")
        else:
            log(f"{t}: 시세 없음, 해당 포지션 성과는 비워 둡니다")
    return pd.DataFrame(got).sort_index()


def demo_prices(tickers: list[str], asof: dt.date) -> pd.DataFrame:
    """미리보기용 가상 시세."""
    holidays = {dt.date(2026, m, d) for m, d in [(1, 1), (1, 19), (2, 16), (4, 3), (5, 25), (6, 19),
                                                  (7, 3), (9, 7), (11, 26), (12, 25)]}
    days = [d for d in pd.bdate_range("2025-11-03", asof.isoformat()) if d.date() not in holidays]
    rng = random.Random(7)
    cols = {}
    for i, t in enumerate(tickers):
        drift, vol = [(0.0011, 0.021), (0.0007, 0.012), (0.0016, 0.03), (0.0004, 0.026), (-0.0002, 0.024)][i % 5]
        level, values = 100.0, []
        for _ in days:
            level *= math.exp(rng.gauss(drift, vol))
            values.append(level)
        cols[t] = values
    return pd.DataFrame(cols, index=pd.DatetimeIndex(days))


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

    def eff(d):  # 해당 날짜 또는 그 이후 첫 거래일
        later = dates[dates >= pd.Timestamp(d)]
        return later[0] if len(later) else None

    # 모델: 진입일 종가에 비중만큼 매수, 청산일 종가에 매도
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
            log(f"{d.date()}: 비중 합계가 100%를 넘었습니다")
        if holdings and d >= year_start:
            exposed = True
        nav.append(cash + sum(sh * px.at[d, t] for t, sh in holdings.values()))
    nav = pd.Series(nav, index=dates)

    window = px.index[px.index >= base_ts]
    series = []
    if exposed:
        series.append({"key": "model", "label": "모델 포트폴리오", "short": "모델", "role": "model", "cls": "k-model",
                       "values": nav.loc[window] / nav.loc[base_ts] - 1})
    for i, b in enumerate(benchmarks):
        t = b["ticker"]
        if t not in px.columns or pd.isna(px.at[base_ts, t]):
            continue
        label = b.get("label") or t
        series.append({"key": t, "label": label, "short": label, "role": "bench", "cls": f"k-b{min(i + 1, 2)}",
                       "values": px.loc[window, t] / px.at[base_ts, t] - 1})
    for s in series:
        s["ytd"] = float(s["values"].iloc[-1])

    # 일간 수익률: 비교 지수는 자기 거래일 기준(휴장일 NaN), 모델은 NAV 기준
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
    """n개 이상의 온전한 다이가 들어가는 가장 작은 원 (단위: 다이 한 칸)."""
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
    unit, gap, pad = 12.0, 2.0, 8.0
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
            die["k"] = "closed"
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
    return {"size": round(2 * c), "c": round(c, 1), "r": round(r * unit, 1), "w": w, "dies": dies, "edges": edges,
            "days": len(days), "counts": counts, "hero": {"key": hero["key"], "label": hero["label"]} if hero else None}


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
    # 비교 지수 시세가 없으면 시세 서비스 장애로 보고 이전 배포 데이터를 쓴다.
    # 포지션 티커가 틀린 경우는 그 카드만 비워 두고 나머지는 계속 갱신한다.
    required = {b["ticker"] for b in benchmarks}
    start = min([dt.date(now.year, 1, 1) - dt.timedelta(days=20)] + [p["entry"] - dt.timedelta(days=10) for p in positions])

    if demo:
        prices = demo_prices(tickers, dt.date(2026, 12, 9))
    elif offline:
        prices = pd.DataFrame()
    else:
        prices = fetch_prices(tickers, required, start)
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
    open_first = sorted(positions_out, key=lambda p: (p["status"] != "open", p["exit"] or "", p["entry"]), reverse=False)

    out = {
        "generated": now.isoformat(timespec="minutes"),
        "demo": demo,
        "year": an["year"],
        "asof": an["asof"].isoformat() if an["asof"] else None,
        "base": an["base"].isoformat() if an["base"] else None,
        "has_model": an["has_model"],
        "domain": [(an["base"] or dt.date(an["year"], 1, 1)).isoformat(), dt.date(an["year"], 12, 31).isoformat()],
        "dates": [d.date().isoformat() for d in an["window"]],
        "series": [{"key": s["key"], "label": s["label"], "short": s["short"], "role": s["role"], "cls": s["cls"],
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
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--demo", action="store_true", help="가상 데이터 미리보기")
    ap.add_argument("--offline", action="store_true", help="시세 없이 빈 데이터만 만든다")
    args = ap.parse_args()
    try:
        out = build(args.demo, args.offline)
    except PriceError as exc:
        # 시세 서비스가 막힌 날: 지금 사이트에 올라가 있는 계산 결과를 그대로 다시 쓴다
        log(f"{exc} → 마지막으로 배포된 데이터를 씁니다")
        try:
            with urllib.request.urlopen(LIVE_DATA, timeout=20) as resp:
                out = json.loads(resp.read().decode("utf-8"))
        except Exception as fallback_exc:
            raise SystemExit(f"시세도, 이전 데이터도 받지 못했습니다 ({fallback_exc})")
        out["stale"] = True
    (DATA / "portfolio.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    log(f"완료: 시세 기준일 {out['asof']}, 시리즈 {[s['key'] for s in out['series']]}, 포지션 {len(out['positions'])}개")


if __name__ == "__main__":
    main()
