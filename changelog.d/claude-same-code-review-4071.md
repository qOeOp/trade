- Fixed (registration): a failed source review now also refuses registration of any published source whose code is
  the same once comments, layout and docstrings are set aside (`SOURCE_PRECHECK_FAILED`); a comment-only rewrite no
  longer escapes a failed causal, api or readiness review.
