- Fixed (registration): a failed source review now also refuses starting a line from, or registering, any published
  source whose code is the same once comments and layout are set aside (`START_REVIEW_REQUIRED`,
  `SOURCE_PRECHECK_FAILED`); a comment-only rewrite no longer escapes a failed causal, api or readiness review.
