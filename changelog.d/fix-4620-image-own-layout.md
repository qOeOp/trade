- The runtime probe checks the source paths an image hashes against the `RUNTIME_SOURCE_PATHS` the image declares
  itself (its own `engine/config.py`, read from the image without running it and matched to the probe's recorded
  hash), not against the checkout's, and a main or CI build check takes the layout its build revision declares. Runs
  sealed on images built before a closure change of the same contract (#4598, released in 0.6.9) replay, reproduce,
  enter a history test and compare again instead of `RUNTIME_MISMATCH` or `RUNTIME_NOT_MAIN`. A declaration must
  name distinct `engine/` Python files including `engine/__init__.py`, `engine/config.py`, `engine/run.py` and
  `engine/compare.py`; hashed paths that differ from it are still refused `RUNTIME_MISMATCH`.
