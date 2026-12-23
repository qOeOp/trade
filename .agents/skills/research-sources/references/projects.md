# Projects

Use this when the user asks what to take from outside work: a repository (GitHub or elsewhere)
with its documentation and the papers it cites, or a post, thread or video about one (X, a blog, a
forum).

1. Read the work itself, never a summary of it: a repository's code, documentation and cited papers
   (papers by the Search and Read steps). A post is a secondary account: read the
   code or paper it links first; one you cannot open, ask the user for its text. Assume the work
   holds several good ideas, and write every candidate idea into the report, each with where it sits
   (file, page or section), before judging any or opening any record step 2 names, so what was
   already tried does not shape the list.
2. Check each idea against what was already tried: the ledger's closed lines, read only as
   research-start's [earlier-generations.md](../../research-start/references/earlier-generations.md)
   bounds them (No look-ahead, No repeat), the open `qOeOp/trade` issue that collects research
   directions from outside projects, and the open issue tracking inconclusive research-process
   experiments. For an idea one of them already holds, say so and where, instead of proposing it again.
   A record you could not open (a refused command, a missing login) is a search limitation: name it in the report and mark the ideas it left unchecked, never "not tried".
3. Put each idea in one bin, with a one-line reason:
   - **A, product or infrastructure.** The product takes code only for a trust boundary, a fix to
     an existing defect, or what an Agent cannot do (atomic writes, concurrency, permissions);
     anything else is Agent work a skill guides, and Nautilus owns orders, fills, settlement, risk
     and account state, so no parallel engine, ledger, strategy language, scheduler or research
     workflow. Most ideas do not fit and are not done; a real defect it exposes in this product
     becomes a defect report for the user (research-round).
   - **B, research process** (how research selects, accepts, climbs or stops). It changes only
     after a preregistered, paired experiment beats the current process: objective, cells, pass
     rule and smallest detectable improvement fixed before the run, any simulation calibrated to
     the ledger's history; an underpowered result is inconclusive and changes nothing. Each entry
     gives the source and its location, the source's own evidence that the change helped, the
     result and sample of any earlier try here (step 2's issue and closed `qOeOp/trade` issues)
     instead of proposing it afresh, that experiment, drafted in full, and what it runs on: cases (the runs, rounds or
     recommendations it compares) that exist now (count them), the ledger's history (run
     `research_runs`; an empty list or a schema-version refusal means not yet), or cases still to
     accumulate (how many exist and how many it needs).
   - **C, trading method** (a signal, feature, model, sizing or risk rule, in the
     strategy's own source). Write it as an entry for the user to add to the open
     research-direction issue, merged with what is there; never one issue per project. Each
     entry gives the source and its location, the mechanism, the kind of line it fits, its control,
     and:
     - evidence: the mechanism's papers searched, not only those the project cites, recorded like any
       other source used; its strongest grade (idea only, in-sample, out-of-sample in the source, or
       replicated later by others on other data); and where a source (a paper, the project's
       benchmark or case study) shows it fails;
     - the gate it acts on (development Sharpe, a losing veto year or holdout robustness), with
       the reading on the line that shows that gate binds, or "not shown";
     - the effect it must detect on that line (from the source or research-round's gap) and a
       variant budget the line's sample can resolve at that effect, never a default count; an
       underpowered family is inconclusive;
     - the data, from the `market_coverage` output for the line's contracts and window (run it;
       never cite another issue's reading), naming the contracts a kind covers when it is not all of
       them, or outside data (data.md).
4. Rank the C entries to try first, by evidence, then a gate shown to bind, then data held, and
   the B experiments to run first, by how soon their cases exist, then the source's evidence; lead
   the report with those short lists. Report every idea with its bin and verdict, and say for
   each bin where its ideas go: A not done (a defect report for the user), B to a preregistered
   experiment, C to the user as an entry for the research-direction issue. The verdict at intake is only "worth trying" or
   "does not fit here", with the reason; never "does not work", which only variants tried on a line
   can show.
