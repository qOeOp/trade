- product-doctor: every worktree `doctor.py` makes links each package's installed `node_modules`, from the checkout it
  runs in or else the main one, so a probe can load and render the IDE's TypeScript and React modules
  (`ide/web/scripts/load.mjs`) as a recheck's node tests already could; before, a probe's tree had no packages.
