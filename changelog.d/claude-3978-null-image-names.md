- Deploy: an update's image cleanup no longer stops with a `TypeError` on Docker Engine before 28, whose classic image
  store reports `RepoTags` / `RepoDigests` as `null` for an image with no tag or no digest (#3978).
