- The `release` workflow no longer waits indefinitely on a bump commit `main-ready` withheld. Once that commit's push
  runs have ended, it decides as `main-ready` would, from the same checks and tested artifacts, and releases it when
  they admit it. Its last check (`runtime-image-sbom`'s `sbom`) ends after release-ready's last callback, and GitHub
  may skip release-ready's 15-minute schedule for hours, so `main-ready` kept withholding v0.6.7 and v0.6.9 until the
  release was created by hand (#4621).
