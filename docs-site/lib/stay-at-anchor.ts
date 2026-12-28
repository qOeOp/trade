/** Keeps the page at the anchor its address names while diagrams and fonts change its height, until the reader moves.
 * Chrome compensates such shifts by itself; Safari left the anchor a screen away. The layout runs it inline, from its
 * source, so that it sees a reader who moves before the page's scripts start: it can name nothing outside itself. */
export function stayAtAnchor() {
  // the address the reader last moved at: a link's click comes before its address, so its target is followed
  let moved: string | undefined;
  const move = () => { moved = location.href; };
  for (const name of ['wheel', 'touchmove', 'pointerdown', 'keydown']) {
    addEventListener(name, move, { capture: true, passive: true });
  }
  // a reload, and back or forward, return to where the reader was; Safari has no navigation entry yet at this point
  if (performance.navigation.type !== PerformanceNavigation.TYPE_NAVIGATE) move();
  addEventListener('popstate', (event) => { if (event.state) move(); });

  new ResizeObserver(() => {
    if (!location.hash || moved === location.href) return;
    document.getElementById(decodeURIComponent(location.hash.slice(1)))?.scrollIntoView({ behavior: 'instant' });
  }).observe(document.body);
}
