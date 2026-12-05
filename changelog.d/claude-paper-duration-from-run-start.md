- A Paper run's `--duration-seconds` counts from the run's start, which a resumed runner keeps; each resumed process
  used to count it again from its own start, so a resumed run outlived its set duration (#4177 item 4).
