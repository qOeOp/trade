- The runtime probe checks an image's hashed source paths against the `RUNTIME_SOURCE_PATHS` the image's own
  `engine/config.py` declares, read by a second isolated command in the image, and a main or CI build against the
  declaration at its own revision, instead of against the checkout's. An image built before a source-closure change of
  the same contract (such as the v8 images built before #4598) passes again, so `line history` and `replay reproduce`
  can replay the runs sealed on it; hashed paths that differ from the image's declaration are still refused
  `RUNTIME_MISMATCH` (#4620).
