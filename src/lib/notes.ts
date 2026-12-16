import { getCollection, type CollectionEntry } from 'astro:content';

export type Note = CollectionEntry<'notes'>;

const tended = (n: Note) => (n.data.tended ?? n.data.planted).getTime();

export async function allNotes(): Promise<Note[]> {
  return (await getCollection('notes')).sort((a, b) => tended(b) - tended(a));
}

export function byKind(notes: Note[], kind: Note['data']['kind']): Note[] {
  return notes.filter((n) => n.data.kind === kind);
}

export function forTicker(notes: Note[], ticker: string): Note[] {
  const t = ticker.toUpperCase();
  return notes.filter((n) => n.data.tickers.some((x) => x.toUpperCase() === t));
}

export function findNote(notes: Note[], ref?: string | null): Note | undefined {
  if (!ref) return undefined;
  const r = ref.trim().toLowerCase();
  return notes.find((n) => n.id === r || n.data.title.toLowerCase() === r);
}

/** Notes whose body links to this note. */
export function backlinks(notes: Note[], target: Note): Note[] {
  const needle = `/notes/${target.id}/`;
  return notes.filter((n) => n.id !== target.id && (n.body ?? '').includes(needle));
}

export const lastTended = (n: Note) => n.data.tended ?? n.data.planted;
