- The release workflow decides about a version's commit main-ready has not admitted once every push run and check of
  that commit has ended, as main-ready would. It no longer gives up while a late check (the runtime image's `sbom`)
  is still going after main-ready moved past the commit, nor on a failed `docs-pages` run or a failed run a later run
  of its workflow superseded; on the commit the run itself started on, it leaves out only its own running check,
  which before kept it from ever admitting that commit. A commit whose ended checks do not admit it now fails the
  run at once instead of waiting out the three hours (#4693).
