// Whether this page's server is an execution-plane Web (`ide.py serve --execution-plane`, the release host): it serves
// Paper, Live, the line index and the recommendations, and refuses the research graph and the reads behind it
// (RESEARCH_ON_WORKSTATION), which the workstation IDE serves.
export const executionPlane = () => !!document.querySelector('meta[name="trade-plane"][content="execution"]');

/** What the page says where the research graph would be. */
export const RESEARCH_ELSEWHERE = "This host runs Paper and Live. Research is read in the workstation IDE.";
