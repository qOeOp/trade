- `candidate new` refuses an `--entry-class` that its scaffold would not declare as that class, a Python keyword
  (`class`, `None`, ...) or a spelling Python reads as another name (a fullwidth letter), with `ENTRY_CLASS_INVALID`
  instead of writing a scaffold that does not compile or does not load (#4218).
