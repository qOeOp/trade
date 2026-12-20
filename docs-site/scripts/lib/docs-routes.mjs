export const basePath = '/trade';
export const docsRoot = `${basePath}/zh/docs/`;

export function docsRoute(slug) {
  return `${docsRoot}${slug === 'index' ? '' : `${slug}/`}`;
}
