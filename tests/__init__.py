import os

# Every Dolt service a test starts ends with the test process (ledger.server.OWNER, #3932); a process a test
# starts inherits its test's process as the owner.
os.environ.setdefault("TRADE_LEDGER_SERVICE_OWNER", str(os.getpid()))
