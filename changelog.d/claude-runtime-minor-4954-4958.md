- Runtime (fix): Paper and Live refuse a runtime image that is not the execution image (`RUNTIME_NOT_EXECUTION`,
  read from its `org.opencontainers.image.title` label) before a run row or a Live manifest is written, and Live's
  main-build check also compares every `engine/*.py` file of the image with its build revision, the execution code
  the replay probe leaves out (#4954).
- Runtime (fix): a digest reference resolves to that digest when the local image carries several manifest digests
  (a manifest list's and its own), as `RUNTIME_DIGEST_AMBIGUOUS`'s next action says; a tag still needs exactly one
  (#4955).
- Runtime (fix): the runtime's docker client calls (inspect, pull, the identity probe) get only the docker client's
  own environment variables, as Paper's and Live's do (#4956).
- Runtime (fix): a container name Docker would not accept (one read as an option among them) and a stage memory limit
  that is not a positive number of bytes (Docker reads 0 as no limit) are refused `ARGV_INVALID` (#4958).
