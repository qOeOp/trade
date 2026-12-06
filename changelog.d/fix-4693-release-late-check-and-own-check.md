- The release workflow no longer gives up on a version's commit that main-ready moved past while a late check of it
  (the runtime image's `sbom`, which starts once runtime-image ends) is still going: it waits for that check and
  decides once it ends. Released on the commit the run itself started on, the workflow's decision leaves out only its
  own running check, which before kept it from ever admitting that commit (#4693).
