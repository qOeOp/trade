- product-doctor: every worktree `doctor.py` makes links each package's installed `node_modules`, from a checkout of
  this repository (the one it runs in first) whose versions match the tree's lock, so a probe can load and render the IDE's TypeScript and React modules
  (`ide/web/scripts/load.mjs`) as a recheck's node tests already could; before, a probe's tree had no packages.
