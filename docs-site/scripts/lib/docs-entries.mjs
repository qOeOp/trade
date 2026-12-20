// One table drives content preparation and the static route check.
// This file lives in docs-site/scripts/lib; the table is generated with the document (docs/rd/entries.json):
// [slug, source under docs/ (without extension), title, sidebar group]
import { readFileSync } from 'node:fs';
import { readFile } from 'node:fs/promises';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const repositoryRoot = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..', '..');
export const entries = JSON.parse(readFileSync(join(repositoryRoot, 'docs', 'rd', 'entries.json'), 'utf8'));
export const groups = [
  ['start', '开始'],
  ['begin', '一、研究怎样开始'],
  ['iterate', '二、一轮迭代'],
  ['close', '三、收尾与底座'],
  ['design', '四、平台架构'],
  ['code', '4.1 Code｜代码', 'design'],
  ['database', '4.2 Database｜数据库', 'design'],
  ['appendices', '附录'],
];

/** A chapter's source: `<chapter>.zh.mdx` under docs/ (plain `.zh.md` still works). */
export async function chapterSource(docsRoot, source) {
  for (const file of [`${source}.zh.mdx`, `${source}.zh.md`]) {
    try { return { file, markdown: await readFile(join(docsRoot, file), 'utf8') }; } catch {}
  }
  throw new Error(`Missing chapter source: ${source}.zh.mdx`);
}
