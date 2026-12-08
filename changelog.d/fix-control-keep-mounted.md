- Release host (fix): a control handoff keeps every older `control/<revision>` directory that a container, running or
  stopped, still bind mounts a file from. Edge's Caddyfile and OAuth2 Proxy's settings come from the version that last
  moved those services, which may be two handoffs back while Live or Paper keeps the move waiting; deleting it left a
  restart or reboot unable to mount them (#5017).
