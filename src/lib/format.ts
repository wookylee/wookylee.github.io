type N = number | null | undefined;
const ok = (v: N): v is number => typeof v === 'number' && Number.isFinite(v);

const fixed = (v: number, digits: number) =>
  v.toLocaleString('en-US', { minimumFractionDigits: digits, maximumFractionDigits: digits });

/** Returns: 12.3% and (4.5%). Negatives in parentheses; `signed` adds + to gains. */
export function pct(v: N, digits = 1, signed = false): string {
  if (!ok(v)) return '—';
  const x = Math.abs(v) < 0.5 * 10 ** -(digits + 2) ? 0 : v;
  const s = `${fixed(Math.abs(x) * 100, digits)}%`;
  return x < 0 ? `(${s})` : signed && x > 0 ? `+${s}` : s;
}

/** Excess return in percentage points. */
export function pts(v: N, digits = 1): string {
  if (!ok(v)) return '—';
  const x = Math.abs(v) < 0.5 * 10 ** -(digits + 2) ? 0 : v;
  const s = `${fixed(Math.abs(x) * 100, digits)} pts`;
  return x < 0 ? `(${s})` : x > 0 ? `+${s}` : s;
}

/** Basis points: +12 bp, (8 bp). */
export function bp(v: N, digits = 0): string {
  if (!ok(v)) return '—';
  const x = Math.abs(v) < 0.5 * 10 ** -digits ? 0 : v;
  const s = `${fixed(Math.abs(x), digits)} bp`;
  return x < 0 ? `(${s})` : x > 0 ? `+${s}` : s;
}

/** Signed change in the instrument's own unit: +0.85, (1.20). */
export function delta(v: N, digits = 2): string {
  if (!ok(v)) return '—';
  const x = Math.abs(v) < 0.5 * 10 ** -digits ? 0 : v;
  const s = fixed(Math.abs(x), digits);
  return x < 0 ? `(${s})` : x > 0 ? `+${s}` : s;
}

export function level(v: N, digits = 2, prefix = ''): string {
  if (!ok(v)) return '—';
  return `${prefix}${fixed(v, digits)}`;
}

/** Price with sensible decimals for its size. */
export function price(v: N): string {
  if (!ok(v)) return '—';
  const a = Math.abs(v);
  return fixed(v, a >= 1000 ? 0 : a >= 100 ? 1 : 2);
}

export function tone(v: N): string {
  if (!ok(v) || Math.abs(v) < 5e-5) return '';
  return v > 0 ? 'up' : 'down';
}

export const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const MONTHS_LONG = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
const DOW = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];

function parts(d: string | Date): [number, number, number, number] {
  const date = typeof d === 'string' ? new Date(`${d.slice(0, 10)}T00:00:00Z`) : d;
  return [date.getUTCFullYear(), date.getUTCMonth(), date.getUTCDate(), date.getUTCDay()];
}

/** Dec 16, 2026 */
export function fmtDate(d?: string | Date | null): string {
  if (!d) return '—';
  const [y, m, day] = parts(d);
  return `${MONTHS[m]} ${day}, ${y}`;
}

/** Dec 16 */
export function fmtShort(d?: string | Date | null): string {
  if (!d) return '—';
  const [, m, day] = parts(d);
  return `${MONTHS[m]} ${day}`;
}

/** Wed, Dec 16, 2026 */
export function fmtDateDow(d?: string | Date | null): string {
  if (!d) return '—';
  const [, , , w] = parts(d);
  return `${DOW[w]}, ${fmtDate(d)}`;
}

export function monthName(m: number, long = false): string {
  return (long ? MONTHS_LONG : MONTHS)[(m - 1 + 12) % 12];
}

/** "2026-12-16T15:20+09:00" -> "Dec 16, 15:20 KST" */
export function fmtStamp(s?: string | null): string {
  if (!s) return '—';
  const m = s.match(/^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/);
  if (!m) return s;
  return `${MONTHS[Number(m[2]) - 1]} ${Number(m[3])}, ${m[4]}:${m[5]} KST`;
}

export function iso(d: Date): string {
  return d.toISOString().slice(0, 10);
}

export const STAGES = {
  seed: { label: 'Seed', hint: 'A first idea, not yet tested' },
  sprout: { label: 'Sprout', hint: 'Being tested against the numbers' },
  evergreen: { label: 'Evergreen', hint: 'A settled view I keep tending' },
} as const;
export type Stage = keyof typeof STAGES;

export const KINDS = {
  macro: { label: 'Macro', href: '/macro/' },
  company: { label: 'Company', href: '/companies/' },
  note: { label: 'Note', href: '/notes/' },
} as const;
export type Kind = keyof typeof KINDS;

export function plural(n: number, one: string, many = `${one}s`): string {
  return `${n} ${n === 1 ? one : many}`;
}
