- Live (fix): a preparation reads the ledger, Docker and the control's wallet replays before the account lock is
  taken, and holds the lock only to check the request again and publish the staged run, so STOP and the Live page no
  longer wait behind a preparation (up to minutes). A refusal met while staging is still reported after the request's
  own checks, as before (#4995).
