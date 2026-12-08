- Release host (fix): a failure notice Telegram refuses for the bot token or chat (HTTP 401, 403 or 404: a revoked
  token, a blocked bot) waits with every later one and is sent once a new token or chat is saved on the Live page,
  instead of being marked sent and dropped; only a refusal of the message itself is final (#5021). A settled tick's
  image cleanup asks GHCR for one anonymous token instead of one per unused runtime image (#5022).
