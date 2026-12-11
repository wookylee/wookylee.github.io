import rawPortfolio from '../data/portfolio.json';
import rawSettings from '../data/settings.json';

export type Num = number | null;

export interface Series {
  key: string;
  label: string;
  short: string;
  role: 'model' | 'bench';
  cls: string;
  ytd: Num;
  values: Num[];
}

export interface Position {
  id: string;
  ticker: string;
  name: string;
  status: 'open' | 'closed';
  entry: string;
  exit: string | null;
  weight: number;
  evidence: { label: string; text: string }[];
  exit_rule: string;
  review: string;
  note: string;
  bench: string | null;
  ret: Num;
  bench_ret: Num;
  excess: Num;
  days: number | null;
}

export interface Die {
  x: number;
  y: number;
  k: 'day' | 'closed' | 'future' | 'spare';
  d?: string;
  c?: string;
  r?: number;
  i?: number;
  last?: boolean;
}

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
  closed_stats: { n: number; wins: number; n_ex: number; beat: number; avg_excess: Num; avg_days: number } | null;
  month_rows: { date: string; values: Num[] }[];
  month_summary: { month: number; days: number; up: number; down: number; flat: number; ret: Num }[];
  daily: { date: string; values: Record<string, Num> }[];
  wafer: {
    size: number;
    c: number;
    r: number;
    w: number;
    dies: Die[];
    edges: { x: number; y: number }[];
    days: number;
    counts: { up: number; down: number; flat: number };
    hero: { key: string; label: string } | null;
  };
  bins: number[];
}

export interface Settings {
  name: string;
  description: string;
  headline: string[];
  lead: string;
  facts?: { label: string; value: string }[];
  principles: { title: string; body: string }[];
  benchmarks: { ticker: string; label: string }[];
  github?: string;
  noindex?: boolean;
}

export const portfolio = rawPortfolio as unknown as Portfolio;
export const settings = rawSettings as unknown as Settings;

export const chartData = {
  year: portfolio.year,
  domain: portfolio.domain,
  dates: portfolio.dates,
  series: portfolio.series.map(({ key, label, short, role, cls, values }) => ({ key, label, short, role, cls, values })),
};
