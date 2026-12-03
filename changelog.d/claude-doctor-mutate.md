- product-doctor: `doctor.py mutate DIR PATH TESTS...` measures whether a product Python file's tests fail for wrong
  versions of it: up to `--most` mutants spread over the file, each changing one comparison, boolean operator, `not`,
  `if` condition, constant or returned value on a scratch tree; a mutant survives when every test that passed still
  passes. `report` lists each file's killed count and survivors, which the `checks` perspective judges.
