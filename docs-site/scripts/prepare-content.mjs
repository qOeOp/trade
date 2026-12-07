import { copyFile, mkdir, readdir, readFile, rm, writeFile } from 'node:fs/promises';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { entries, groups } from './lib/docs-entries.mjs';
import { chapterSource } from './lib/docs-pages.mjs';
import { buildRdIndex } from './lib/rd-index.mjs';

const siteRoot = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const repositoryRoot = resolve(siteRoot, '..');
const outputRoot = join(siteRoot, 'content', 'docs');
const description = { en: 'The research chain: candidates, registered hypotheses, comparison evidence and the trust boundaries enforced in code', zh: '研发长链：候选、登记的假设、比较证据与代码强制的信任边界' };

await rm(outputRoot, { recursive: true, force: true });
await mkdir(outputRoot, { recursive: true });
for (const [slug, source, englishTitle, chineseTitle] of entries) {
  for (const [locale, suffix, title] of [['en', '', englishTitle], ['zh', '.zh', chineseTitle]]) {
    // Chapters are authored as MDX (components for capabilities, references and tables); plain Markdown still works.
    const { markdown } = await chapterSource(join(repositoryRoot, 'docs'), source, locale);
    const heading = markdown.match(/^# (.+)\r?\n/);
    const content = markdown.replace(/^# .+\r?\n/, '');
    // Page description: the half-sentence after the colon in the chapter heading, else the site description.
    const subtitle = heading ? heading[1].split(/[：:]\s*/).slice(1).join(': ').trim() : '';
    await writeFile(join(outputRoot, `${slug}${suffix}.mdx`), `---\ntitle: ${JSON.stringify(title)}\ndescription: ${JSON.stringify(subtitle || description[locale])}\n---\n\n${content}`);
  }
}
// The sidebar is docsTree (lib/source.ts); meta.json only names the root.
await writeFile(join(outputRoot, 'meta.json'), JSON.stringify({ title: 'Research Chain' }));
await writeFile(join(outputRoot, 'meta.zh.json'), JSON.stringify({ title: '研发长链' }));
// Definition index for <Ref> hover previews, built from the chapter sources; a dangling ref or a duplicate id fails here.
const index = await buildRdIndex(entries, join(repositoryRoot, 'docs'));
await mkdir(join(siteRoot, 'lib', 'generated'), { recursive: true });
await writeFile(join(siteRoot, 'lib', 'generated', 'rd-index.json'), JSON.stringify(index));
await writeFile(join(siteRoot, 'lib', 'generated', 'rd-groups.json'), JSON.stringify(groups));
await copyFile(join(repositoryRoot, 'docs', 'rd', 'entries.json'), join(siteRoot, 'lib', 'generated', 'rd-entries.json'));
await copyFile(join(repositoryRoot, 'docs', 'assets', 'icon.svg'), join(siteRoot, 'public', 'icon.svg'));
await copyFile(join(repositoryRoot, 'docs', 'assets', 'icon-dark.svg'), join(siteRoot, 'public', 'icon-dark.svg'));
// The trade IDE's faces (ide/web/fonts): PP Supply Mono served beside the pages, and HarmonyOS Sans SC's
// unicode-range slices on jsDelivr at the IDE's pinned version, so a browser fetches only the slices on screen.
const ideFonts = join(repositoryRoot, 'ide', 'web', 'fonts');
await mkdir(join(siteRoot, 'public', 'fonts'), { recursive: true });
for (const weight of ['Regular', 'Medium', 'Bold']) {
  await copyFile(join(ideFonts, `Supply-${weight}.otf`), join(siteRoot, 'public', 'fonts', `Supply-${weight}.otf`));
}
// PP Supply Mono is the site's face (AGENTS.md: changing fonts needs the user), as ide/web/scripts/check-rules.mjs
// holds it for the IDE: every family token and the Chinese body put Supply first, global.css declares its three
// weights from the files copied above, and no other rule or source names a family (#4853).
const globalCss = (await readFile(join(siteRoot, 'app', 'global.css'), 'utf8')).replace(/\/\*[\s\S]*?\*\//g, '');
const fontFailures = [];
const families = [...globalCss.matchAll(/--(font-(?!weight-)[\w-]+):\s*([^;]*);/g)];
for (const token of ['font-sans', 'font-mono']) if (!families.some((m) => m[1] === token)) fontFailures.push(`app/global.css  no --${token} token`);
for (const [, token, value] of families) if (!value.startsWith('"Supply",')) fontFailures.push(`app/global.css  --${token} does not start with "Supply" (PP Supply Mono)`);
for (const family of ['Supply', 'Supply Text']) for (const weight of ['Regular', 'Medium', 'Bold']) {
  const face = new RegExp(`@font-face \\{ font-family: "${family}";[^}]*url\\("/trade/fonts/Supply-${weight}\\.otf"\\)`);
  if (!face.test(globalCss)) fontFailures.push(`app/global.css  no "${family}" @font-face from /trade/fonts/Supply-${weight}.otf`);
}
for (const [, value] of globalCss.matchAll(/(?<![\w-])font-family\s*:\s*([^;}]*)/g)) {
  const v = value.trim();
  if (!/^(var\(--font-[\w-]+\)|inherit|"Supply( Text)?"|"Supply Text",.*)$/.test(v)) fontFailures.push(`app/global.css  font-family ${v} outside the --font-* tokens`);
}
for (const [, value] of globalCss.matchAll(/(?<![\w-])font\s*:\s*([^;}]*)/g)) {
  if (!/^inherit$|var\(--font-[\w-]+\)$/.test(value.trim())) fontFailures.push(`app/global.css  font shorthand ${value.trim()} without a --font-* family`);
}
const sources = async (dir) => (await readdir(dir, { withFileTypes: true, recursive: true }))
  .filter((e) => e.isFile() && /\.(tsx?|css)$/.test(e.name) && !e.parentPath.includes('generated')).map((e) => join(e.parentPath, e.name));
for (const path of (await Promise.all(['app', 'components', 'lib'].map((dir) => sources(join(siteRoot, dir))))).flat()) {
  if (path.endsWith(join('app', 'global.css'))) continue;
  const text = await readFile(path, 'utf8');
  if (/\bfontFamily\s*:(?!\s*['"]inherit['"])|(?<![\w-])font-family\s*:(?!\s*inherit\b)|(?<![\w-])font-(?:\[(?!\d+\])|\(|serif\b)/.test(text))
    fontFailures.push(`${path.slice(siteRoot.length + 1)} names a font family outside the --font-* tokens`);
}
if (fontFailures.length) throw new Error(`PP Supply Mono font rule (AGENTS.md):\n  ${fontFailures.join('\n  ')}`);
const harmony = 'https://cdn.jsdelivr.net/npm/harmonyos-sans-sc-webfont-splitted@1.1.0/dist/';
const harmonyFaces = [];
for (const [name, range] of [['Regular', '100 449'], ['Medium', '450 900']]) {
  const css = await readFile(join(ideFonts, 'harmonyos-sans-sc', `${name}.css`), 'utf8');
  for (const [, slice, unicodes] of css.matchAll(/url\("\.\/([^"]+\.woff2)"\)[^;]*;[\s\S]*?unicode-range:([^;]+);/g)) {
    harmonyFaces.push(`@font-face{font-family:"HarmonyOS Sans SC";font-style:normal;font-weight:${range};font-display:swap;size-adjust:96%;src:url("${harmony}${slice}") format("woff2");unicode-range:${unicodes};}`);
  }
}
if (!harmonyFaces.length) throw new Error('No HarmonyOS Sans SC slices found');
await writeFile(join(siteRoot, 'lib', 'generated', 'harmonyos-sans-sc.css'), `${harmonyFaces.join('\n')}\n`);
console.log(`Prepared ${entries.length} bilingual chapters and ${Object.keys(index.zh).length} index entries.`);
