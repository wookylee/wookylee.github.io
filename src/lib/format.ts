type N = number | null | undefined;
const ok = (v: N): v is number => typeof v === 'number' && Number.isFinite(v);

/** 수익률: 12.3% / (4.5%). 음수는 괄호. */
export function pct(v: N, digits = 1): string {
  if (!ok(v)) return '—';
  const x = Math.abs(v) < 0.5 * 10 ** -(digits + 2) ? 0 : v;
  const s = `${(Math.abs(x) * 100).toLocaleString('en-US', { minimumFractionDigits: digits, maximumFractionDigits: digits })}%`;
  return x < 0 ? `(${s})` : s;
}

/** 퍼센트포인트: 4.1%p / (2.0%p). */
export function pctp(v: N, digits = 1): string {
  if (!ok(v)) return '—';
  const x = Math.abs(v) < 0.5 * 10 ** -(digits + 2) ? 0 : v;
  const s = `${(Math.abs(x) * 100).toLocaleString('en-US', { minimumFractionDigits: digits, maximumFractionDigits: digits })}%p`;
  return x < 0 ? `(${s})` : s;
}

/** 한국식 색: 상승 빨강, 하락 파랑 */
export function tone(v: N): string {
  if (!ok(v) || Math.abs(v) < 5e-5) return '';
  return v > 0 ? 'text-up' : 'text-down';
}

const DOW = ['일', '월', '화', '수', '목', '금', '토'];

function parts(d: string | Date): [number, number, number, number] {
  const date = typeof d === 'string' ? new Date(`${d.slice(0, 10)}T00:00:00Z`) : d;
  return [date.getUTCFullYear(), date.getUTCMonth() + 1, date.getUTCDate(), date.getUTCDay()];
}

export function kdate(d?: string | Date | null): string {
  if (!d) return '—';
  const [y, m, day] = parts(d);
  return `${y}.${String(m).padStart(2, '0')}.${String(day).padStart(2, '0')}`;
}

export function kdateLong(d?: string | Date | null): string {
  if (!d) return '—';
  const [y, m, day] = parts(d);
  return `${y}년 ${m}월 ${day}일`;
}

export function kdateDow(d?: string | Date | null): string {
  if (!d) return '—';
  const [, , , w] = parts(d);
  return `${kdate(d)} (${DOW[w]})`;
}

export function iso(d: Date): string {
  return d.toISOString().slice(0, 10);
}

export const STAGES = {
  seed: { label: '씨앗', hint: '첫 아이디어' },
  sprout: { label: '새싹', hint: '숫자로 검증 중' },
  evergreen: { label: '상록', hint: '확정된 thesis' },
} as const;

export type Stage = keyof typeof STAGES;
