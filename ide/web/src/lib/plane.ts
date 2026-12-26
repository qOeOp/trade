// Whether this page's server is an execution-plane Web (`ide.py serve --execution-plane`, the release host): it serves
// Paper, Live, the line index and the recommendations, and refuses the research graph and the reads behind it
// (RESEARCH_ON_WORKSTATION), which the workstation IDE serves.
export const executionPlane = () => !!document.querySelector('meta[name="trade-plane"][content="execution"]');

// Whether this page's Live is a remote machine's (`ide.py serve --remote` without a Live of its own, the workstation):
// the page's Live requests go there over SSH (/api/exec/remote/<machine>/live), and its research reads to this
// computer's research-only Live control.
export const remoteLive = () => document.querySelector<HTMLMetaElement>('meta[name="trade-live"]')?.content === "remote";

/** What the page says where the research graph would be. */
export const RESEARCH_ELSEWHERE = "This host runs Paper and Live. Research is read in the workstation IDE.";
/** What Details says there: a version's research record is read where research is (#4913). */
export const VERSION_ELSEWHERE = "A version's research record is read in the workstation IDE.";
