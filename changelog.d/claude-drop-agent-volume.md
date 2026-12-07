- Deploy (cleanup): the IDE image no longer declares `/data/agent` a volume, and the release host no longer mounts a
  tmpfs there to keep Docker from leaving an anonymous volume per Web; the workstation mounts its named volume
  explicitly and the release host's Web runs no chat service (#4932).
