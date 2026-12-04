- The daily GHCR retention deletes the image versions of a pull request's earlier pushes after 30 days. A later push
  moved their `pr-N` tags on, leaving only a `sha-` tag of GitHub's merge commit, and the job kept them for good
  (about 1,000 per package). A `sha-` tag of a commit any branch or tag holds still keeps its version (#4249).
