- CI (fix): the IDE image's native check starts its chat service and Market overview as the entrypoint does and waits
  until each listens, so an image whose service cannot load is refused before it is admitted (#4939).
