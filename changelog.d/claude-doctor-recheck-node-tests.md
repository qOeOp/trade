- product-doctor's `recheck` also runs a repair's JavaScript and TypeScript tests (`x.test.mjs`, `.cjs`, `.ts` beside
  their code) with `node:test`, so an IDE or Node-service fix is confirmed or refuted instead of reading "no test". Only
  an assertion failure counts as `fail`; an import or other error says nothing. A tree reads each package's installed
  packages from the main checkout, and a test whose packages are not installed there reads `error`.
  A probe's or test run's child is stopped with everything it started (node:test's process per file) at its timeout
  or when the audit stops.
