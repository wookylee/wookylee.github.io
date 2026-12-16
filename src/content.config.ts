import { defineCollection } from 'astro:content';
import { glob } from 'astro/loaders';
import { z } from 'astro/zod';

// Writing: Google Docs from the Drive folders Macro, Companies and Notes (scripts/sync_drive.py)
const notes = defineCollection({
  loader: glob({ pattern: '**/*.md', base: './src/content/notes' }),
  schema: z.object({
    title: z.string(),
    kind: z.enum(['macro', 'company', 'note']).default('note'),
    stage: z.enum(['seed', 'sprout', 'evergreen']).default('sprout'),
    summary: z.string().optional(),
    tags: z.array(z.string()).default([]),
    tickers: z.array(z.string()).default([]),
    planted: z.coerce.date(),
    tended: z.coerce.date().optional(),
  }),
});

// Fixed pages: the Drive documents "Process" and "About"
const pages = defineCollection({
  loader: glob({ pattern: '*.md', base: './src/content/pages' }),
  schema: z.object({
    title: z.string(),
    summary: z.string().optional(),
  }),
});

export const collections = { notes, pages };
