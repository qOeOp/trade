# Projects

Use this when the user asks what to take from an outside project (an open-source repository, its
documentation and the papers it cites).

1. Read the project itself: its code, its documentation and the papers it cites (papers by the
   Search and Read steps), never a summary of it. Assume it holds several good ideas, and list every
   candidate idea, each with where it sits (file, page or section), before judging any of them.
2. Check each idea against what was already tried: the ledger's closed lines, read only as
   research-start's [earlier-generations.md](../../research-start/references/earlier-generations.md)
   bounds them (No look-ahead, No repeat), the open `agent-finding` issue that collects research
   directions from outside projects, and the open issue tracking inconclusive research-process
   experiments. For an idea one of them already holds, say so and where, instead of proposing it again.
3. Put each idea in one bin, with a one-line reason:
   - **A, product or infrastructure.** Judge it by AGENTS.md "Code or Agent" (Nautilus owns orders,
     fills, risk and account state). Most do not fit and are not done; a real defect it exposes in
     this product becomes its own `agent-finding` issue.
   - **B, research process** (how research selects, accepts, climbs or stops). AGENTS.md "Changing
     the research process" decides it; write down the smallest improvement the experiment would have
     to detect and the sample size that needs.
   - **C, trading method** (a signal, feature, model, sizing or risk rule). Add it to the open
     research-direction issue, merged with what is there; never open one issue per project. Each entry
     gives the source and its location, the mechanism, the kind of line it fits, a variant budget, its
     control, and the data it needs with whether the market directory holds it (`market coverage`) or
     it is outside data (data.md).
4. Report every idea with its bin and verdict, and say for each bin where its ideas go: A not done
   (a defect to its own issue), B to a preregistered experiment, C to the research-direction issue.
   The verdict at intake is only "worth trying" or "does not fit here", with the reason; never "does
   not work", which only variants tried on a line can show.
