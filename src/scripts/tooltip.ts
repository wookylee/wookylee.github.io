export interface TipRow {
  value: string;
  label?: string;
  keyCls?: string;
  cls?: string;
}

let tip: HTMLDivElement | null = null;

function node(): HTMLDivElement {
  if (!tip) {
    tip = document.createElement('div');
    tip.className = 'tip';
    tip.hidden = true;
    document.body.appendChild(tip);
  }
  return tip;
}

/** 값은 textContent로만 넣는다 (데이터에 들어온 이름이 HTML로 해석되지 않게). */
export function showTip(title: string, rows: TipRow[], x: number, y: number): void {
  const t = node();
  t.replaceChildren();
  const head = document.createElement('div');
  head.className = 'tip-title';
  head.textContent = title;
  t.appendChild(head);
  for (const r of rows) {
    const row = document.createElement('div');
    row.className = 'tip-row';
    if (r.keyCls) {
      const key = document.createElement('span');
      key.className = `tip-key ${r.keyCls}`;
      row.appendChild(key);
    }
    const value = document.createElement('strong');
    value.className = `tip-value ${r.cls ?? ''}`;
    value.textContent = r.value;
    const label = document.createElement('span');
    label.className = 'tip-label';
    label.textContent = r.label ?? '';
    row.append(value, label);
    t.appendChild(row);
  }
  t.hidden = false;
  const pad = 10;
  const box = t.getBoundingClientRect();
  let left = x + 16;
  let top = y + 16;
  if (left + box.width > window.innerWidth - pad) left = x - box.width - 16;
  if (top + box.height > window.innerHeight - pad) top = y - box.height - 16;
  t.style.left = `${Math.max(pad, left)}px`;
  t.style.top = `${Math.max(pad, top)}px`;
}

export function hideTip(): void {
  if (tip) tip.hidden = true;
}
