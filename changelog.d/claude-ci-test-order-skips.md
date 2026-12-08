- CI (fix): the four slow modules the test order left out (`test_delisting`, `test_own_margin`, `test_history`,
  `test_calibration`) start first and alternate between the two parts, and a Live loopback module the order does
  not name still starts before the rest (#4943). A test the `quality` run skips fails it unless another workflow
  runs that module's skipped tests, and the replay image's build runs the real-container memory-limit test on its
  Docker host (#4944).
