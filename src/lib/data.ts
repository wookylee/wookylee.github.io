import portfolioJson from '../data/portfolio.json';
import marketJson from '../data/market.json';
import settingsJson from '../data/settings.json';
import coverageJson from '../data/coverage.json';

export interface Series {
  key: string;
  label: string;
  short: string;
  role: 'model' | 'bench';
  ytd: number | null;
  values: (number | null)[];
}

export interface Evidence { label: string; text: string }

export interface Position {
  id: string;
  ticker: string;
  name: string;
  status: 'open' | 'closed';
  entry: string;
  exit: string | null;
  weight: number;
  evidence: Evidence[];
  exit_rule: string;
  review: string;
  note: string;
  bench: string | null;
  ret: number | null;
  bench_ret: number | null;
  excess: number | null;
  days: number | null;
}

export interface Die { x: number; y: number; k: 'day' | 'future' | 'closed' | 'spare'; d?: string; c?: string; r?: number; i?: number; last?: boolean }

export interface Portfolio {
  generated: string;
  demo: boolean;
  stale?: boolean;
  year: number;
  asof: string | null;
  base: string | null;
  has_model: boolean;
  domain: [string, string];
  dates: string[];
  series: Series[];
  positions: Position[];
  closed_stats: { n: number; wins: number; n_ex: number; beat: number; avg_excess: number | null; avg_days: number } | null;
  month_rows: { date: string; values: (number | null)[] }[];
  month_summary: { month: number; days: number; up: number; down: number; flat: number; ret: number | null }[];
  daily: { date: string; values: Record<string, number | null> }[];
  wafer: {
    size: number; c: number; r: number; w: number; dies: Die[]; edges: { x: number; y: number }[];
    days: number; counts: { up: number; down: number; flat: number }; hero: { key: string; label: string } | null;
  };
  bins: [number, number, number];
}

export interface PriceSeries {
  asof: string;
  last: number | null;
  prev: number | null;
  chg1d: number | null;
  base: string;
  ytd: number | null;
  hi52: number | null;
  lo52: number | null;
  dd52: number | null;
  vol60: number | null;
  d: string[];
  c: (number | null)[];
}

export interface Indicator {
  id: string;
  label: string;
  ticker?: string;
  derived?: string[];
  kind?: 'yield' | 'spread' | 'points' | 'pct';
  unit?: string;
  decimals?: number;
  prefix?: string;
  neutral?: boolean;
  missing?: boolean;
  asof?: string;
  last?: number | null;
  chg?: number | null;
  ytd?: number | null;
  spark?: (number | null)[];
}

export interface VolRead {
  ticker: string;
  label: string;
  state: 'high' | 'mid' | 'low';
  phase: 'new' | 'sustained';
  age: number;
  since: string;
  pct: number | null;
  rv: number | null;
  pending: { to: string; days: number } | null;
  var95: number | null;
  cvar95: number | null;
  chart: { d: string[]; pct: (number | null)[]; rv: (number | null)[] };
}

export interface Market {
  generated: string;
  demo: boolean;
  stale?: boolean;
  year: number;
  asof: string | null;
  indicators: { group: string; items: Indicator[] }[];
  vol: VolRead[];
  vol_method: { window: number; lookback: number; hi: number; lo: number; confirm: number; new_days: number };
  series: Record<string, PriceSeries>;
  missing: string[];
}

export interface Company { ticker: string; name: string; theme: string; status: string; bench?: string; why: string }

export interface Settings {
  name: string;
  description: string;
  headline: string[];
  lead: string;
  facts: { label: string; value: string }[];
  principles: { title: string; body: string }[];
  benchmarks: { ticker: string; label: string }[];
  wafer_bins: number[];
  github: string;
  noindex: boolean;
}

export const portfolio = portfolioJson as unknown as Portfolio;
export const market = marketJson as unknown as Market;
export const settings = settingsJson as unknown as Settings;
export const coverage = coverageJson as unknown as Company[];

export const STATUSES = ['Watchlist', 'Researching', 'Watching', 'Passed'] as const;
export const STATUS_HINT: Record<string, string> = {
  Watchlist: 'On my weekly news run',
  Researching: 'Building the case',
  Watching: 'Waiting on a specific number',
  Passed: 'Looked at it and said no, for now',
};
export const THEMES = [...new Set(coverage.map((c) => c.theme))];

export function companyId(ticker: string): string {
  return ticker.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
}

export function findCompany(ticker: string): Company | undefined {
  return coverage.find((c) => c.ticker.toUpperCase() === ticker.toUpperCase());
}

export function series(ticker?: string | null): PriceSeries | undefined {
  return ticker ? market.series[ticker] : undefined;
}

/** Last ~year of weekly closes for sparklines. */
export function weeklyCloses(s?: PriceSeries, days = 365): number[] {
  if (!s?.d.length) return [];
  const end = Date.parse(`${s.d[s.d.length - 1]}T00:00:00Z`);
  const out: number[] = [];
  let lastWeek = '';
  s.d.forEach((d, i) => {
    const t = Date.parse(`${d}T00:00:00Z`);
    const v = s.c[i];
    if (end - t > days * 864e5 || v === null) return;
    const wk = String(Math.floor((t / 864e5 + 3) / 7));
    if (wk !== lastWeek) out.push(v);
    else out[out.length - 1] = v;
    lastWeek = wk;
  });
  return out;
}

/** Closes since the start of the year, for YTD sparklines. */
export function ytdCloses(s?: PriceSeries): number[] {
  if (!s?.d.length) return [];
  const i = s.d.findIndex((d) => d >= s.base);
  return s.c.slice(Math.max(0, i)).filter((v): v is number => v !== null);
}

export const benchLabel = (t?: string) => {
  const map: Record<string, string> = {
    SOXX: 'SOXX', QQQ: 'QQQ', IGV: 'IGV', XLY: 'XLY', XLP: 'XLP', XLV: 'XLV', SPY: 'SPY',
    '^KS11': 'KOSPI', '^N225': 'Nikkei 225', '000001.SS': 'Shanghai Composite', '^GSPC': 'S&P 500',
  };
  return t ? map[t] ?? t : '';
};

/** Names for tickers that appear in notes but are not in the coverage list. */
const TICKER_NAMES: Record<string, string> = {
  SPCX: 'SpaceX', SOXX: 'iShares Semiconductor ETF', QQQ: 'Invesco QQQ', SPY: 'SPDR S&P 500 ETF',
  IGV: 'iShares Software ETF', XLY: 'Consumer Discretionary SPDR', XLP: 'Consumer Staples SPDR', XLV: 'Health Care SPDR',
  '091160.KS': 'KODEX Semiconductor', '228790.KS': 'TIGER Cosmetics',
};
export const tickerName = (t: string) => findCompany(t)?.name ?? TICKER_NAMES[t] ?? '';

/** "YTD" when the series has a prior-year base, otherwise "since <first date>". */
export const sinceLabel = (s?: PriceSeries) => {
  if (!s) return '';
  const year = s.asof.slice(0, 4);
  if (s.base.slice(0, 4) < year) return 'YTD';
  const [, m, d] = s.base.split('-').map(Number);
  return `since ${['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'][m - 1]} ${d}`;
};

/** Markets close at different times: say how fresh each side is. */
export function closesLabel(): string {
  const fmt = (x?: string | null) => {
    if (!x) return '';
    const [y, m, dd] = x.split('-').map(Number);
    return `${['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'][m - 1]} ${dd}, ${y}`;
  };
  const us = market.series.SPY?.asof ?? portfolio.asof;
  const asia = market.series['^KS11']?.asof;
  if (!us && !asia) return '';
  if (!asia || asia === us) return `Closing prices through ${fmt(us ?? asia)}`;
  if (!us) return `Closing prices through ${fmt(asia)}`;
  return `US closes through ${fmt(us)}, Asia through ${fmt(asia)}`;
}
