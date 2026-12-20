import { loader } from 'fumadocs-core/source';
import { metaSchema, pageSchema } from 'fumadocs-core/source/schema';
import { defineDocs } from 'fumadocs-mdx/macro';
import type * as PageTree from 'fumadocs-core/page-tree';
import entries from '@/lib/generated/rd-entries.json';
import groups from '@/lib/generated/rd-groups.json';

const docs = defineDocs({
  dir: 'content/docs',
  docs: {
    schema: pageSchema,
  },
  meta: {
    schema: metaSchema,
  },
});

export const source = loader({
  baseUrl: '/zh/docs',
  source: docs.toFumadocsSource(),
});

/** Group the existing routes without moving pages or duplicating their definitions. */
export function docsTree(): PageTree.Root {
  const original = source.getPageTree();
  const pages = (group: string): PageTree.Item[] => entries
    .filter((entry) => entry[3] === group)
    .map(([slug]) => {
      const page = source.getPage(slug === 'index' ? [] : [slug])!;
      return { type: 'page', name: page.data.title, description: page.data.description, url: page.url };
    });
  const children: PageTree.Node[] = pages('');
  for (const [id, title, parent] of groups) {
    if (parent) continue;
    children.push({ type: 'separator', name: title }, ...pages(id));
    for (const [childId, childTitle, childParent] of groups) {
      if (childParent !== id) continue;
      children.push({ type: 'folder', name: childTitle, defaultOpen: true, children: pages(childId) });
    }
  }
  return { ...original, children };
}
