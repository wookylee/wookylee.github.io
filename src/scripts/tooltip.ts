export interface TipRow {
  value: string;
  label?: string;
  swatch?: string; // a series class such as 'k-model'
  cls?: string; // tone class for the value
}

let tip: HTMLDivElement | null = null;

function node(): HTMLDivElement {
  if (!tip || !tip.isConnected) {
    tip = document.createElement('div');
    tip.className = 'tip';
    tip.setAttribute('role', 'status');
    document.body.appendChild(tip);
  }
  return tip;
}

/** Values go in as textContent only, so names from data are never parsed as HTML. */
export function showTip(title: string, rows: TipRow[], x: number, y: number): void {
  const t = node();
  t.replaceChildren();
  const head = document.createElement('div');
  head.className = 't';
  head.textContent = title;
  t.appendChild(head);
  for (const r of rows) {
    const row = document.createElement('div');
    row.className = 'row';
    const label = document.createElement('span');
    label.className = 'muted';
    if (r.swatch) {
      const sw = document.createElement('i');
      sw.className = `swatch ${r.swatch}`;
      sw.style.marginRight = '6px';
      label.appendChild(sw);
    }
    label.append(r.label ?? '');
    const value = document.createElement('strong');
    value.textContent = r.value;
    row.append(label, value);
    t.appendChild(row);
  }
  t.setAttribute('data-show', '');
  const pad = 10;
  const box = t.getBoundingClientRect();
  let left = x + 14;
  let top = y + 14;
  if (left + box.width > window.innerWidth - pad) left = x - box.width - 14;
  if (top + box.height > window.innerHeight - pad) top = y - box.height - 14;
  t.style.left = `${Math.max(pad, left)}px`;
  t.style.top = `${Math.max(pad, top)}px`;
}

export function hideTip(): void {
  tip?.removeAttribute('data-show');
}
