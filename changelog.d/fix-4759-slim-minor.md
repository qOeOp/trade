- The Market page's data service refuses `GET /api/overview/minutes` with a missing, empty or blank `from` or `to` (400
  `BAD_REQUEST`) instead of reading it as 0, 1970-01-01; each is decimal digits only (#4759).
