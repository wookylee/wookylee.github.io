import { pct, tone, kdateDow } from '../lib/format';
import { showTip, hideTip } from './tooltip';

interface ChartSeries {
  key: string;
  label: string;
  short: string;
  role: 'model' | 'bench';
  cls: string;
  values: (number | null)[];
}
interface ChartData {
  year: number;
  domain: [string, string];
  dates: string[];
  series: ChartSeries[];
}

const SVG = 'http://www.w3.org/2000/svg';
const make = (tag: string, attrs: Record<string, string | number>, parent?: Element): SVGElement => {
  const n = document.createElementNS(SVG, tag);
  for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, String(v));
  if (parent) parent.appendChild(n);
  return n;
};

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

function render(host: HTMLElement, data: ChartData): void {
  const series = data.series.filter((s) => s.values.some((v) => v !== null));
  if (!data.dates.length || !series.length) return;

  const W = Math.max(280, Math.round(host.clientWidth));
  const H = Math.max(240, Math.round(host.clientHeight));
  const narrow = W < 560;
  const m = { t: 12, r: narrow ? 66 : 92, b: 28, l: narrow ? 46 : 54 };
  const iw = W - m.l - m.r;
  const ih = H - m.t - m.b;
  const t0 = Date.parse(`${data.domain[0]}T00:00:00Z`);
  const t1 = Date.parse(`${data.domain[1]}T00:00:00Z`);
  const xOf = (t: number) => m.l + ((t - t0) / (t1 - t0)) * iw;
  const xs = data.dates.map((d) => xOf(Date.parse(`${d}T00:00:00Z`)));

  let lo = 0;
  let hi = 0;
  for (const s of series) for (const v of s.values) if (v !== null) { lo = Math.min(lo, v); hi = Math.max(hi, v); }
  const { ticks, step } = niceTicks(lo, hi, narrow ? 4 : 5);
  const y0 = ticks[0];
  const y1 = ticks[ticks.length - 1];
  const yOf = (v: number) => m.t + (1 - (v - y0) / (y1 - y0)) * ih;
  const digits = step < 0.01 ? 1 : 0;

  const svg = make('svg', { width: W, height: H, viewBox: `0 0 ${W} ${H}`, class: 'line-chart', 'aria-hidden': 'true' }) as SVGSVGElement;
  svg.style.position = 'absolute';
  svg.style.inset = '0';

  for (const t of ticks) {
    make('line', { x1: m.l, x2: W - m.r, y1: yOf(t), y2: yOf(t), class: Math.abs(t) < 1e-9 ? 'zero-line' : 'grid-line' }, svg);
    make('text', { x: m.l - 10, y: yOf(t), class: 'tick', 'text-anchor': 'end', 'dominant-baseline': 'middle' }, svg).textContent = pct(t, digits);
  }
  for (let mo = 0; mo < 12; mo += narrow ? 3 : 1) {
    const x = xOf(Date.UTC(data.year, mo, 1));
    if (x < m.l - 0.5 || x > W - m.r + 0.5) continue;
    make('line', { x1: x, x2: x, y1: H - m.b, y2: H - m.b + 5, class: 'tick-mark' }, svg);
    make('text', { x, y: H - m.b + 19, class: 'tick', 'text-anchor': 'middle' }, svg).textContent = `${mo + 1}월`;
  }

  // 비교 지수를 먼저 그리고 모델을 맨 위에
  const ordered = [...series].sort((a, b) => Number(a.role === 'model') - Number(b.role === 'model'));
  for (const s of ordered) {
    let d = '';
    let pen = false;
    s.values.forEach((v, i) => {
      if (v === null) { pen = false; return; }
      d += `${pen ? 'L' : 'M'}${xs[i].toFixed(1)} ${yOf(v).toFixed(1)}`;
      pen = true;
    });
    make('path', { d, class: `series ${s.cls}` }, svg);
  }

  // 끝점: 점 + 이름과 값. 겹치는 비교 지수 라벨은 생략 (범례가 대신함)
  const priority = [...series].sort((a, b) => Number(b.role === 'model') - Number(a.role === 'model'));
  const placed: number[] = [];
  for (const s of priority) {
    let i = s.values.length - 1;
    while (i >= 0 && s.values[i] === null) i -= 1;
    if (i < 0) continue;
    const v = s.values[i] as number;
    const x = xs[i];
    const y = yOf(v);
    make('circle', { cx: x, cy: y, r: 6, class: 'ring' }, svg);
    make('circle', { cx: x, cy: y, r: 4, class: `dot ${s.cls}` }, svg);
    if (placed.some((p) => Math.abs(p - y) < 15)) continue;
    placed.push(y);
    const text = make('text', { x: x + 10, y, class: 'end-label', 'dominant-baseline': 'middle' }, svg);
    make('tspan', { class: 'end-name' }, text).textContent = `${s.short} `;
    make('tspan', {}, text).textContent = pct(v);
  }

  // 마우스·키보드로 날짜별 값 보기
  const cross = make('line', { class: 'crosshair', y1: m.t, y2: H - m.b, visibility: 'hidden' }, svg);
  const rings = ordered.map(() => make('circle', { r: 6.5, class: 'ring', visibility: 'hidden' }, svg));
  const dots = ordered.map((s) => make('circle', { r: 4.5, class: `dot ${s.cls}`, visibility: 'hidden' }, svg));
  const overlay = make('rect', { x: m.l, y: m.t, width: iw, height: ih, class: 'overlay' }, svg);
  let active: number | null = null;

  const show = (i: number, cx?: number, cy?: number) => {
    active = i;
    const x = xs[i];
    cross.setAttribute('x1', String(x));
    cross.setAttribute('x2', String(x));
    cross.setAttribute('visibility', 'visible');
    ordered.forEach((s, k) => {
      const v = s.values[i];
      const vis = v === null ? 'hidden' : 'visible';
      for (const c of [dots[k], rings[k]]) {
        c.setAttribute('visibility', vis);
        if (v !== null) { c.setAttribute('cx', String(x)); c.setAttribute('cy', String(yOf(v))); }
      }
    });
    const box = svg.getBoundingClientRect();
    showTip(
      kdateDow(data.dates[i]),
      priority.map((s) => ({ value: pct(s.values[i]), label: s.label, keyCls: s.cls, cls: tone(s.values[i]) })),
      cx ?? box.left + x,
      cy ?? box.top + m.t + 8,
    );
  };
  const hide = () => {
    active = null;
    cross.setAttribute('visibility', 'hidden');
    for (const c of [...dots, ...rings]) c.setAttribute('visibility', 'hidden');
    hideTip();
  };
  overlay.addEventListener('pointermove', (e) => {
    const ev = e as PointerEvent;
    const box = svg.getBoundingClientRect();
    show(nearest(xs, ev.clientX - box.left), ev.clientX, ev.clientY);
  });
  overlay.addEventListener('pointerleave', hide);
  host.onkeydown = (e) => {
    const last = data.dates.length - 1;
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
  host.onfocus = () => show(active ?? data.dates.length - 1);
  host.onblur = hide;
  host.replaceChildren(svg);
}

export function mountLineCharts(): void {
  document.querySelectorAll<HTMLElement>('[data-line-chart]').forEach((host) => {
    const src = document.getElementById(host.dataset.source ?? '');
    if (!src?.textContent) return;
    const data = JSON.parse(src.textContent) as ChartData;
    let size = '';
    const draw = () => {
      const next = `${Math.round(host.clientWidth)}x${Math.round(host.clientHeight)}`;
      if (next === size) return;
      size = next;
      render(host, data);
    };
    draw();
    new ResizeObserver(() => requestAnimationFrame(draw)).observe(host);
  });
}
