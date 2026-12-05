- A release rollback finishes when the previous Paper controller cannot stay up on its own image. That means it does
  not answer within its warm window, and Docker's restart policy has restarted it since it was last started. The
  Paper rollback ends on its route, container and protected checks. The Web rollback leaves out its two Paper reads
  (`/api/paper/runs` and `/api/paper/health`) and warms the newest line, and the version is marked failed. Before,
  such a rollback never cleared its journal, so every tick failed on the same probe and no newer version, including
  the one that fixes the controller, was released (#4575).
