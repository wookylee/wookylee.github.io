import { defineCollection } from 'astro:content';
import { glob } from 'astro/loaders';
import { z } from 'astro/zod';

// 노트: 구글 드라이브 notes 폴더의 문서가 동기화되어 들어온다 (scripts/sync_drive.py)
const notes = defineCollection({
  loader: glob({ pattern: '**/*.md', base: './src/content/notes' }),
  schema: z.object({
    title: z.string(),
    stage: z.enum(['seed', 'sprout', 'evergreen']).default('sprout'),
    summary: z.string().optional(),
    tags: z.array(z.string()).default([]),
    tickers: z.array(z.string()).default([]),
    planted: z.coerce.date(),
    tended: z.coerce.date().optional(),
  }),
});

// 고정 페이지: 드라이브 pages 폴더의 '운용 원칙', '소개' 문서
const pages = defineCollection({
  loader: glob({ pattern: '*.md', base: './src/content/pages' }),
  schema: z.object({
    title: z.string(),
    summary: z.string().optional(),
  }),
});

export const collections = { notes, pages };
