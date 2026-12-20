import { readdir, readFile } from 'node:fs/promises';
import { dirname, join, relative, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';
import { entries } from './lib/docs-entries.mjs';
import { basePath, docsRoot, docsRoute } from './lib/docs-routes.mjs';
import { internalDocumentRoutes, navigationHrefs, navigationMarkup } from './lib/static-navigation.mjs';

const siteRoot = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const outputRoot = join(siteRoot, 'out');
const excludedPages = new Set(['404.html', '404/index.html', '_not-found/index.html']);
const toPosix = (path) => path.split(sep).join('/');

async function findFiles(directory) {
  const files = [];
  for (const entry of await readdir(directory, { withFileTypes: true })) {
    const path = join(directory, entry.name);
    if (entry.isDirectory()) files.push(...(await findFiles(path)));
    else files.push(toPosix(relative(outputRoot, path)));
  }
  return files;
}

function routeFromFile(path) {
  if (path === 'index.html') return `${basePath}/`;
  if (path.endsWith('/index.html')) return `${basePath}/${path.slice(0, -'index.html'.length)}`;
  if (path.endsWith('.html')) return `${basePath}/${path.slice(0, -'.html'.length)}`;
  if (!path.includes('.') && !path.startsWith('_next/')) return `${basePath}/${path}`;
  return null;
}

const files = new Map();
for (const path of await findFiles(outputRoot)) {
  const route = excludedPages.has(path) ? null : routeFromFile(path);
  if (route !== null) files.set(route, path);
}
{
  const routes = [...files.keys()].sort();
  if (routes.length === 0) throw new Error('No exported routes found in docs-site/out');

  const expectedRoutes = new Set([
    `${basePath}/`,
    `${basePath}/zh/`,
    `${basePath}/api/search`,
    ...entries.map(([slug]) => docsRoute(slug)),
  ]);
  const routeSet = new Set(routes);
  const missingRoutes = [...expectedRoutes].filter((route) => !routeSet.has(route)).sort();
  if (missingRoutes.length > 0) {
    throw new Error(`Expected routes missing from static export:\n${missingRoutes.join('\n')}`);
  }

  const failures = [];
  const responseBodies = new Map();
  for (const route of routes) {
    const body = await readFile(join(outputRoot, files.get(route)), 'utf8');
    responseBodies.set(route, body);
    if (route.endsWith('/')) {
      if (body.length < 200 || !/<html[\s>]/i.test(body) || !/<\/html>/i.test(body)) {
        failures.push(`${route}: response is not a non-empty HTML document`);
      }
    } else if (route === `${basePath}/api/search`) {
      try {
        const data = JSON.parse(body);
        if (!data || typeof data !== 'object' || Object.keys(data).length === 0) {
          failures.push(`${route}: search index is empty`);
        }
      } catch {
        failures.push(`${route}: response is not valid JSON`);
      }
    } else if (body.length === 0) failures.push(`${route}: response body is empty`);
  }

  const parentBody = responseBodies.get(docsRoot);
  const markup = parentBody && navigationMarkup(parentBody);
  const linked = navigationHrefs(markup, docsRoot);
  for (const [slug] of entries) {
    const childRoute = docsRoute(slug);
    if (!parentBody) failures.push(`${childRoute}: navigation parent was not exported (${docsRoot})`);
    else if (!markup) failures.push(`${childRoute}: navigation container missing from ${docsRoot}`);
    else if (!linked.has(childRoute)) {
      failures.push(`${childRoute}: not linked from navigation container in ${docsRoot}`);
    }
  }

  for (const [route, body] of responseBodies) {
    if (!route.endsWith('/') || !/<html[\s>]/i.test(body)) continue;
    for (const hrefRoute of internalDocumentRoutes(body, route, basePath)) {
      const target = hrefRoute.endsWith('/') ? hrefRoute : `${hrefRoute}/`;
      if (!routeSet.has(hrefRoute) && !routeSet.has(target)) {
        failures.push(`${route}: internal link does not resolve to an exported route (${hrefRoute})`);
      }
    }
  }

  if (failures.length > 0) {
    throw new Error(`Static route check failed:\n${failures.join('\n')}`);
  }
  console.log(
    `Static route check passed: ${expectedRoutes.size} expected routes and ${routes.length} exported routes exist; ${entries.length} chapters are linked from their navigation parent.`,
  );
}
