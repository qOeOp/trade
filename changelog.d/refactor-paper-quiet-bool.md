- Release (refactor): the compose-service follow's Paper check answers only whether a Paper operation is in progress;
  the set of runs with a recovery failure it also returned was always empty, since only an ended or unsealed run, which
  it waits for, carries one (#5016). No behaviour changes.
