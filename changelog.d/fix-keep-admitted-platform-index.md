- CI (fix): rerunning an image workflow on a commit whose images a channel already admitted leaves that commit's
  `sha-REV` platform index alone instead of republishing it with the rerun's digests, so workstation updates to that
  version keep finding their CPU's image of the admitted amd64 digest (#5029). A publish that cannot read the
  `deploy-ready` and `main-ready` channels fails instead of overwriting.
