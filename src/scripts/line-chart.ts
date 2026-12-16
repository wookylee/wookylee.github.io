import { pct, fmtDateDow, MONTHS } from '../lib/format';
import { showTip, hideTip } from './tooltip';

/**
 * One chart engine for the whole site.
 *  kind 'returns': values are already returns from a base date (model portfolio YTD).
 *  kind 'prices':  values are closes; the chart rebases them to the start of the chosen range.
 *  kind 'level':   values are plotted as they are (volatility percentile).
 */
interface ChartSeries {
  key: string;
  label: string;
  short?: string;
  cls: string;
  role?: string;
  values: (number | null)[];
}
interface ChartData {
  kind: 'returns' | 'prices' | 'level';
  dates: string[];
  series: ChartSeries[];
  domain?: [string, string];
  ranges?: Record<string, string>; // label -> start date (prices only)
  range?: string;
  yDomain?: [number, number];
  refLines?: number[];
  unit?: 'pct' | 'pctile';
  height?: number;
}

const SVG = 'http://www.w3.org/2000/svg';
const make = (tag: string, attrs: Record<string, string | number>, parent?: Element): SVGElement => {
  const n = document.createElementNS(SVG, tag);
  for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, String(v));
  if (parent) parent.appendChild(n);
  return n;
};
const ms = (d: string) => Date.parse(`${d}T00:00:00Z`);

function niceTicks(lo: number, hi: number, count: number) {
  const span = hi - lo || 0.01;
  const raw = span / count;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const err = raw / mag;
  const step = (err >= 7.5 ? 10 : err >= 3.5 ? 5 : err >= 1.5 ? 2 : 1) * mag;
  const ticks: number[] = [];
  for (let v = Math.floor(lo / step) * step; v <= Math.ceil(hi / step) * step + step / 2; v += step) {
    ticks.push(Math.round(v / step) * step);
  }
  return { ticks, step };
}

function nearest(xs: number[], px: number): number {
  let lo = 0;
  let hi = xs.length - 1;
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1;
    if (xs[mid] < px) lo = mid;
    else hi = mid;
  }
  return Math.abs(xs[lo] - px) <= Math.abs(xs[hi] - px) ? lo : hi;
}

function ordinal(n: number): string {
  const r = Math.round(n);
  const s = r % 100 >= 11 && r % 100 <= 13 ? 'th' : ['th', 'st', 'nd', 'rd'][r % 10] ?? 'th';
  return `${r}${s}`;
}

function prepare(data: ChartData, range: string | undefined) {
  let start = 0;
  if (data.kind === 'prices' && range && data.ranges?.[range]) {
    const t = ms(data.ranges[range]);
    start = Math.max(0, data.dates.findIndex((d) => ms(d) >= t));
  }
  const dates = data.dates.slice(start);
  const series = data.series.map((s) => {
    const vals = s.values.slice(start);
    if (data.kind !== 'prices') return { ...s, values: vals };
    const base = vals.find((v) => v !== null) ?? null;
    return { ...s, values: vals.map((v) => (v === null || base === null ? null : v / base - 1)) };
  }).filter((s) => s.values.some((v) => v !== null));
  return { dates, series };
}

function render(host: HTMLElement, data: ChartData, range?: string): void {
  const { dates, series } = prepare(data, range);
  if (!dates.length || !series.length) return;
  const level = data.kind === 'level';
  const fmt = (v: number | null, d = 1) => (v === null ? '—' : data.unit === 'pctile' ? `${ordinal(v)} pctile` : pct(v, d));

  const W = Math.max(260, Math.round(host.clientWidth));
  const H = Math.max(160, Math.round(host.clientHeight));
  const narrow = W < 560;
  const endLabels = !narrow || series.length <= 2;
  const m = { t: 10, r: endLabels ? (narrow ? 64 : 88) : 14, b: 26, l: narrow ? 42 : 50 };
  const iw = W - m.l - m.r;
  const ih = H - m.t - m.b;
  const t0 = ms(data.domain && !range ? data.domain[0] : dates[0]);
  const t1 = ms(data.domain && !range ? data.domain[1] : dates[dates.length - 1]);
  const xOf = (t: number) => m.l + ((t - t0) / (t1 - t0 || 1)) * iw;
  const xs = dates.map((d) => xOf(ms(d)));

  let lo = level ? Infinity : 0;
  let hi = level ? -Infinity : 0;
  for (const s of series) for (const v of s.values) if (v !== null) { lo = Math.min(lo, v); hi = Math.max(hi, v); }
  let ticks: number[];
  let step: number;
  if (data.yDomain) {
    [lo, hi] = data.yDomain;
    step = (hi - lo) / 4;
    ticks = [0, 1, 2, 3, 4].map((k) => lo + k * step);
  } else {
    ({ ticks, step } = niceTicks(lo, hi, narrow ? 4 : 5));
  }
  const y0 = ticks[0];
  const y1 = ticks[ticks.length - 1];
  const yOf = (v: number) => m.t + (1 - (v - y0) / (y1 - y0 || 1)) * ih;
  const digits = step < 0.01 ? 1 : 0;

  const svg = make('svg', { width: W, height: H, viewBox: `0 0 ${W} ${H}`, 'aria-hidden': 'true' }) as SVGSVGElement;
  svg.style.position = 'absolute';
  svg.style.inset = '0';

  if (data.refLines?.length === 2) {
    const [a, b] = data.refLines;
    make('rect', { x: m.l, width: iw, y: yOf(y1), height: yOf(b) - yOf(y1), class: 'chart-band', opacity: 0.6 }, svg);
    make('rect', { x: m.l, width: iw, y: yOf(a), height: yOf(y0) - yOf(a), fill: 'var(--sunken)' }, svg);
  }
  for (const t of ticks) {
    const zero = !level && Math.abs(t) < 1e-9;
    make('line', { x1: m.l, x2: W - m.r, y1: yOf(t), y2: yOf(t), class: zero ? 'chart-zero' : 'chart-grid' }, svg);
    make('text', { x: m.l - 8, y: yOf(t), class: 'chart-tick', 'text-anchor': 'end', 'dominant-baseline': 'middle' }, svg)
      .textContent = data.unit === 'pctile' ? String(Math.round(t)) : pct(t, digits);
  }

  // month ticks; quarters when narrow or when the range spans more than a year
  const first = new Date(t0);
  const spanDays = (t1 - t0) / 864e5;
  const every = narrow || spanDays > 400 ? 3 : spanDays > 200 ? (narrow ? 3 : 2) : 1;
  for (let y = first.getUTCFullYear(), mo = first.getUTCMonth() + 1; ; mo += 1) {
    if (mo > 11) { mo -= 12; y += 1; }
    const t = Date.UTC(y, mo, 1);
    if (t > t1) break;
    if (mo % every !== 0) continue;
    const x = xOf(t);
    if (x < m.l || x > W - m.r) continue;
    make('text', { x, y: H - m.b + 17, class: 'chart-tick', 'text-anchor': 'middle' }, svg)
      .textContent = mo === 0 ? String(y) : MONTHS[mo];
  }

  // the model (or the first series) gets label priority and is drawn last, on top
  const ordered = [...series].sort((a, b) => Number(b.role === 'model') - Number(a.role === 'model'));
  for (const s of [...ordered].reverse()) {
    let d = '';
    let pen = false;
    s.values.forEach((v, i) => {
      if (v === null) { pen = false; return; }
      d += `${pen ? 'L' : 'M'}${xs[i].toFixed(1)} ${yOf(v).toFixed(1)}`;
      pen = true;
    });
    make('path', { d, class: `chart-line ${s.cls}` }, svg);
  }

  // end points with name and value; a bench label that would overlap is dropped (the legend covers it)
  const placed: number[] = [];
  for (const s of ordered) {
    let i = s.values.length - 1;
    while (i >= 0 && s.values[i] === null) i -= 1;
    if (i < 0) continue;
    const v = s.values[i] as number;
    const x = xs[i];
    const y = yOf(v);
    make('circle', { cx: x, cy: y, r: 5, fill: 'var(--surface)' }, svg);
    make('circle', { cx: x, cy: y, r: 3.2, class: s.cls, fill: 'currentColor' }, svg);
    if (!endLabels || placed.some((p) => Math.abs(p - y) < 14)) continue;
    placed.push(y);
    const text = make('text', { x: x + 9, y, class: `chart-end ${s.cls}`, fill: 'currentColor', 'dominant-baseline': 'middle' }, svg);
    text.textContent = data.unit === 'pctile' ? String(Math.round(v)) : `${s.short ?? s.label} ${pct(v)}`;
  }

  const cross = make('line', { class: 'chart-cross', y1: m.t, y2: H - m.b, visibility: 'hidden' }, svg);
  const dots = ordered.map((s) => make('circle', { r: 3.6, class: s.cls, fill: 'currentColor', stroke: 'var(--surface)', 'stroke-width': 2, visibility: 'hidden' }, svg));
  const overlay = make('rect', { x: m.l, y: m.t, width: iw, height: ih, fill: 'transparent' }, svg);
  let active: number | null = null;

  const show = (i: number, cx?: number, cy?: number) => {
    active = i;
    const x = xs[i];
    cross.setAttribute('x1', String(x));
    cross.setAttribute('x2', String(x));
    cross.setAttribute('visibility', 'visible');
    ordered.forEach((s, k) => {
      const v = s.values[i];
      dots[k].setAttribute('visibility', v === null ? 'hidden' : 'visible');
      if (v !== null) { dots[k].setAttribute('cx', String(x)); dots[k].setAttribute('cy', String(yOf(v))); }
    });
    const box = svg.getBoundingClientRect();
    showTip(fmtDateDow(dates[i]), ordered.map((s) => ({ value: fmt(s.values[i]), label: s.label, swatch: s.cls })),
      cx ?? box.left + x, cy ?? box.top + m.t + 8);
  };
  const hide = () => {
    active = null;
    cross.setAttribute('visibility', 'hidden');
    for (const c of dots) c.setAttribute('visibility', 'hidden');
    hideTip();
  };
  overlay.addEventListener('pointermove', (e) => {
    const ev = e as PointerEvent;
    const box = svg.getBoundingClientRect();
    show(nearest(xs, ev.clientX - box.left), ev.clientX, ev.clientY);
  });
  overlay.addEventListener('pointerleave', hide);
  host.onkeydown = (e) => {
    const last = dates.length - 1;
    let i = active ?? last;
    if (e.key === 'ArrowLeft') i = Math.max(0, i - 1);
    else if (e.key === 'ArrowRight') i = Math.min(last, i + 1);
    else if (e.key === 'Home') i = 0;
    else if (e.key === 'End') i = last;
    else if (e.key === 'Escape') { hide(); return; }
    else return;
    e.preventDefault();
    show(i);
  };
  host.onfocus = () => show(active ?? dates.length - 1);
  host.onblur = hide;
  host.replaceChildren(svg);
}

export function mountLineCharts(root: ParentNode = document): void {
  root.querySelectorAll<HTMLElement>('[data-line-chart]').forEach((host) => {
    if (host.dataset.mounted) return;
    host.dataset.mounted = '1';
    const src = document.getElementById(host.dataset.source ?? '');
    if (!src?.textContent) return;
    const data = JSON.parse(src.textContent) as ChartData;
    let range = data.range;
    let size = '';
    const draw = (force = false) => {
      const next = `${Math.round(host.clientWidth)}x${Math.round(host.clientHeight)}|${range}`;
      if (next === size && !force) return;
      size = next;
      render(host, data, range);
    };
    draw();
    new ResizeObserver(() => requestAnimationFrame(() => draw())).observe(host);
    const group = document.querySelector<HTMLElement>(`[data-range-for="${host.id}"]`);
    group?.querySelectorAll<HTMLButtonElement>('button[data-range]').forEach((btn) => {
      btn.addEventListener('click', () => {
        range = btn.dataset.range;
        group.querySelectorAll('button[data-range]').forEach((b) => b.setAttribute('aria-pressed', String(b === btn)));
        draw(true);
      });
    });
  });
}
