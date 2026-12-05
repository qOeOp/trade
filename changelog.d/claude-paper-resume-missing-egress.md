- `paper resume` of a run whose egress proxy container was removed while its runner is kept is refused
  `PAPER_RECOVERY_UNAVAILABLE` ("the run's egress proxy container is missing"), not `RUNTIME_UNAVAILABLE` from a
  failed `docker inspect`, which told the user Docker was down (#4206).
