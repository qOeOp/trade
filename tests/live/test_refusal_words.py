"""If this fails, a Live refusal has no words on the page (ide/web/src/lib/liveRefusals.ts): the user would read its code
alone. Give it words there, or name it in UNSEEN if it can reach no page."""

import re
import unittest
from pathlib import Path

from engine.live_errors import REFUSALS

ROOT = Path(__file__).resolve().parents[2]
# A code reaches the page in a control's answer (live/control.py error), as a failed account check's or key check's (live/views.py)
# or as the reason that Live takes no command (write_reason). These do not.
UNSEEN = frozenset({
    # the runner's after an account check: it writes them to the journal, or the run ends unresolved
    "LIVE_ENTRY_STOPPED", "LIVE_ORDER_OWNERSHIP", "LIVE_ORDER_UNSUPPORTED", "LIVE_CONNECTION_UNVERIFIED", "LIVE_COLD_RESTART",
    "LIVE_CACHE_MISSING", "LIVE_CACHE_RUNTIME", "LIVE_CACHE_UNAVAILABLE", "LIVE_CACHE_STOP", "LIVE_CACHE_HEALTH",
    # a caller's own mistake, which the page and the control before it never make
    "LIVE_REQUEST_ID", "LIVE_RUN_ID", "LIVE_CREDENTIAL_REF", "LIVE_MODE", "LIVE_READ_PATH", "LIVE_LOG_LIMIT",
})


class RefusalWordTests(unittest.TestCase):
    def test_the_page_words_every_refusal_that_can_reach_it(self):
        text = (ROOT / "ide/web/src/lib/liveRefusals.ts").read_text()
        words = re.findall(r'^  ([A-Z_]+): "[^"]+",$', text, re.M)
        self.assertEqual(len(words), text.count('",\n'), "a line this test cannot read")
        self.assertLessEqual(UNSEEN, REFUSALS)
        live = {code for code in words if not code.startswith("EXEC_")}
        self.assertEqual(sorted(live), sorted(REFUSALS - UNSEEN))


if __name__ == "__main__":
    unittest.main()
