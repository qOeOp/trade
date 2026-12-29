/** Keeps the page at the anchor its address names while diagrams and fonts change its height, until they are in or the
 * reader moves. Chrome compensates such shifts by itself; Safari left the anchor a screen away. The layout runs it
 * inline, from its source, so that it sees a reader who moves before the page's scripts start: it can name nothing
 * outside itself. */
export function stayAtAnchor() {
  // the address the reader last moved at: a link's click comes before its address, so its target is followed
  let moved: string | undefined;
  const move = () => { moved = location.href; };
  for (const name of ['wheel', 'touchmove', 'pointerdown', 'keydown']) {
    addEventListener(name, move, { capture: true, passive: true });
  }
  // a reload, and back or forward, return to where the reader was, and a link to a highlight goes to its text; Safari
  // has no navigation entry yet at this point
  if (performance.navigation.type !== PerformanceNavigation.TYPE_NAVIGATE
    || performance.getEntriesByType('navigation')[0]?.name.includes(':~:')) move();
  addEventListener('popstate', (event) => { if (event.state) move(); });

  const drawing = () => document.readyState !== 'complete' || document.querySelector('[data-mermaid-status=loading]') !== null;
  let busy = true; // whether something was still to be drawn at the last look: a later change of height is the reader's
  // of what is drawn now the observer hears within this frame, after its callbacks
  addEventListener('load', () => setTimeout(() => {
    if (!drawing()) requestAnimationFrame(() => setTimeout(() => { busy = drawing(); }));
  }, 1000));
  let width = innerWidth;
  new ResizeObserver(() => {
    const before = busy, turned = innerWidth !== width;
    busy = drawing();
    width = innerWidth;
    if (!location.hash || moved === location.href || (!before && !busy)) return;
    let target: HTMLElement | null = null;
    try {
      target = document.getElementById(decodeURIComponent(location.hash.slice(1)));
    } catch { /* a malformed hash names no anchor */ }
    if (!target) return;
    // at one width what is drawn pushes an anchor down: one a screen above was left on purpose, as Safari does for a
    // highlight far below it
    if (!turned && target.getBoundingClientRect().top < -innerHeight) move();
    else target.scrollIntoView({ behavior: 'instant' });
  }).observe(document.body);
}
