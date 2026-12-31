# Roots from templates and user sources

## Templates

A template is a published strategy rule the user admits; there is no standing roster. Nominate one
with its mechanism, primary source, where each default parameter is located and open questions,
keeping originals in evidence bundles. The user's admission, for example choosing a line option
that starts from it, covers transcription, publishing, precheck, independent review and the first
report without asking again. One whose source cannot be verified waits with the reason; never
relax the source requirement or substitute another. A root you design yourself is not a template,
needs no admission and takes the same precheck, review and registration.

A template that needs cross-sectional selection, shared-capital allocation, membership changes or
two legs verifies those behaviours before its first report, with the native precheck, independent
review and the smallest probe that observes them (for two legs also one leg filling before the
other, an unfilled leg and loss of eligibility). Several contracts running together, two
independent replays or normal two-leg fills do not establish them. Legs coordinate through state
the source's instances share, such as a class variable. Probes never replace registration and the
first report. Defer a template lacking required data, instrument support or native evidence.

## Transcription

- Locate every default parameter (lookbacks, multiples, thresholds, entry and exit conditions) in
  the primary source: page, section, equation number or page anchor. Enter the original as an
  evidence bundle first. The parameter-to-location table goes into the header and the publish
  description. If any parameter cannot be located, drop the template.
- Rewrite the rules and defaults from the source into one strategy file. Do not copy code that
  came with the source or any third-party code, and do not add targets, filters, confirmation
  conditions or parameters the source does not have. What running needs and the source leaves
  open, the stop every strategy must have included, is an implementer choice: one line of reason
  each, labelled `implementer` in the header.
- The header gives the source: DOI, arXiv id or URL with its version or date, and the
  source bundle name. Then the 27 duty lines in nine groups, by their duty-directory.md ids (the header template `candidate_new` supplies), each with stance, reason and
  source label; a rule carried to another market, timeframe or instrument is labelled `researcher`, even when the source states it.
- A source the user gives goes through the same steps. A parameter it does not give is an
  implementer default, listed as such; never label it the source's own words in the header, notes
  or publish description, and do not drop the source for it. The source line names the user's
  source, the date it was given and its bundle.

## First report

- Choose the native precheck's smallest sufficient window and contract set for the technical
  behavior: a single-instrument defect may need one contract; allocation, membership transitions
  and two-leg exceptions need their relevant scenarios. Never choose a window for its return.
  Existing identity, exposure and independent-review requirements still apply: an order path
  unobserved in it, except one entered only after an order was denied or rejected, an exit scheduled
  7 days or more after its entry or an order that can only follow such an exit, leaves activity
  unresolved, so find its window on a `ledger_temp` ledger first. Report other unobserved behavior as
  unverified; a passed short precheck is not the formal first report or proof of a larger scope. Do not introduce a separate pilot-first-report stage.
- The formal first report covers the selected line's full development window and chosen contract
  scope, locked in the registration's input identity: all of the pool when chosen, or the explicit
  subset when chosen, not a universal all-pool requirement. If environment, data or capacity blocks
  it, report the concrete blocker and affected scope; never silently drop contracts, shorten the
  window or substitute a short run. The user may choose a contract subset through the existing
  line-selection and registration process. Its report applies only to that scope; expansion
  requires a new registration. Never reuse an old registration or extrapolate the bounded result to the full pool.
  New registration is necessary, not guaranteed: existing prior-exposure and retry checks still
  apply. A passed bounded run is not a retry exemption for expanding the same source.
- Publish the root without a parent (`candidate_publish`), precheck and review it. A repair
  before its first report is published again without `parent` (the repair in the description),
  prechecked and reviewed again; the line starts at the revision whose review passed
  (`line_select`). Register it as a root ([hypothesis.md](hypothesis.md)) on the
  line's development window and replay that point once (`replay_run`, purpose research): this run
  is its first report. An exploration never stands in for it. An invalid or interrupted replay
  consumes the point; another try is a new registration naming it in `retry_of`.
