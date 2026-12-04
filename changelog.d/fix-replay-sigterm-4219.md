- A replay that receives SIGTERM (a host or IDE restart, `kill`) stops its running container and seals its capture as
  interrupted, as Ctrl-C does, and exits 143. It used to die at once, leaving the container running and its trial
  with neither a capture nor a run, so the registration could neither run again nor be retried with `retry_of`. A
  comparison's replay (`paper compare`, `live compare`) also stops its running container on SIGTERM (#4219).
