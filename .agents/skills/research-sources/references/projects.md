# Projects

Use this when the user asks what to take from outside work: a repository (GitHub or elsewhere)
with its documentation and the papers it cites, or a post, thread or video about one (X, a blog, a
forum).

1. Read the work itself, never a summary of it: a repository's code, documentation and cited papers
   (papers by the Search and Read steps). A post is a secondary account (SKILL.md step 4): read the
   code or paper it links first; one you cannot open, ask the user for its text. Assume the work
   holds several good ideas, and list every candidate idea, each with where it sits (file, page or
   section), before judging any of them. Write that list into the report before opening any record
   step 2 names, so what was already tried does not shape it.
2. Check each idea against what was already tried: the ledger's closed lines, read only as
   research-start's [earlier-generations.md](../../research-start/references/earlier-generations.md)
   bounds them (No look-ahead, No repeat), the open `agent-finding` issue that collects research
   directions from outside projects, and the open issue tracking inconclusive research-process
   experiments. For an idea one of them already holds, say so and where, instead of proposing it again.
   A record you could not open (a refused command, a missing key) is a search limitation (SKILL.md
   step 2): name it in the report and mark the ideas it left unchecked, never "not tried".
3. Put each idea in one bin, with a one-line reason:
   - **A, product or infrastructure.** Judge it by AGENTS.md "Code or Agent" (Nautilus owns orders,
     fills, risk and account state). Most do not fit and are not done; a real defect it exposes in
     this product becomes its own `agent-finding` issue.
   - **B, research process** (how research selects, accepts, climbs or stops). AGENTS.md "Changing
     the research process" decides it. Each entry gives the source and its location, the source's
     own evidence that the change helped, the result and sample of any earlier try here (step 2's
     issue, `docs/plans/`, closed issues) instead of proposing it afresh, the experiment that
     section requires, drafted in full, and what it runs on: cases (the runs, rounds or
     recommendations it compares) that exist now (count them), the ledger's history (run
     `research runs`; an empty list or a schema-version refusal means not yet), or cases still to
     accumulate (how many exist and how many it needs).
   - **C, trading method** (a signal, feature, model, sizing or risk rule). Add it to the open
     research-direction issue, merged with what is there; never open one issue per project. Each
     entry gives the source and its location, the mechanism, the kind of line it fits, its control,
     and:
     - evidence: the mechanism's papers searched, not only those the project cites, recorded as in
       SKILL.md step 5; its strongest grade (idea only, in-sample, out-of-sample in the source, or
       replicated later by others on other data); and where a source (a paper, the project's
       benchmark or case study) shows it fails;
     - the target it acts on (maximum drawdown, annual return or holdout robustness), with
       research-round's gap on the line that shows that target binds, or "not shown";
     - the effect it must detect on that line (from the source or the gap to the target) and a
       variant budget the line's sample can resolve at that effect, never a default count; an
       underpowered family is inconclusive;
     - the data, from the `market coverage` output for the line's contracts and window (run it;
       never cite another issue's reading), naming the contracts a kind covers when it is not all of
       them, or outside data (data.md).
4. Rank the C entries to try first, by evidence, then a target shown to bind, then data held, and
   the B experiments to run first, by how soon their cases exist, then the source's evidence; lead
   the report with those short lists. Report every idea with its bin and verdict, and say for
   each bin where its ideas go: A not done (a defect to its own issue), B to a preregistered
   experiment, C to the research-direction issue. The verdict at intake is only "worth trying" or
   "does not fit here", with the reason; never "does not work", which only variants tried on a line
   can show.
