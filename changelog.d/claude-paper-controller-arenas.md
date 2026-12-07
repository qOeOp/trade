- Deploy (change): the Paper controller runs with `MALLOC_ARENA_MAX=2` on the release host and in the Mac compose.
  Each request thread no longer takes its own glibc arena and keeps that arena's peak. Measured in the release image
  after four waves of a page's concurrent streams: 134 MiB RSS instead of 477.
