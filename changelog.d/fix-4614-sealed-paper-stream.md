- Paper: opening a long sealed run no longer reads its whole journal into the paper controller's memory. A sealed
  run's stream now decompresses and parses its capture a block at a time and sends its first batch in parts, as a
  running run's does. On a 1.2M-line capture the peak fell from 2.2 GiB to under 200 MiB, under the controller's
  1 GiB limit (#4614).
