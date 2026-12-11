import { getCollection, type CollectionEntry } from 'astro:content';

export type Note = CollectionEntry<'notes'>;

/** 최근에 손본 순서 */
export async function allNotes(): Promise<Note[]> {
  const notes = await getCollection('notes');
  return notes.sort(
    (a, b) => +(b.data.tended ?? b.data.planted) - +(a.data.tended ?? a.data.planted) || a.data.title.localeCompare(b.data.title),
  );
}

/** positions 시트의 '관련 노트' 칸: 노트 주소(slug)나 문서 제목 둘 다 받는다 */
export function findNote(notes: Note[], ref: string | null | undefined): Note | undefined {
  const r = (ref ?? '').trim();
  if (!r) return undefined;
  return notes.find((n) => n.id === r || n.data.title.trim() === r);
}
