// #3879: before its first read of Live the phone's Runs tab says it is reading, not "Not connected · No Live run",
// which is what a failed read says.
import assert from "node:assert/strict";
import { test } from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { loader } from "./load.mjs";

async function home(read, availability) {
  const view = { runs: [], availability, notify: null };
  const { namespace } = loader({ stubs: {
    "state/liveTrading": { useLiveTrading: () => ({ view, actions: {}, read }) },
    "state/paper": { usePaperRuns: () => ({ runs: [] }), usePaperService: () => "present" },
    "state/phone": { usePhoneRun: () => null },
    "state/timeZone": { useTimeZone: () => "UTC" },
    "ui/hooks/useNow": { useNow: () => 0 },
    "icons/Icon": { Icon: () => null },
    "shell/phone/RunCards": { clock: () => "", LiveCard: () => null, PaperCard: () => null, UnresolvedNotice: () => null },
    "shell/phone/PhoneTop": { PhoneTop: () => null },
    "shell/phone/LivePage": { LivePage: () => null },
    "shell/phone/PaperPage": { PaperPage: () => null },
    "ui/PhoneBar": { PhonePage: ({ children }) => createElement("div", null, children) },
  } });
  const { RunsTab } = await namespace("shell/phone/RunsTab.tsx");
  return renderToStaticMarkup(createElement(RunsTab));
}

test("an unread Live is reading, a failed read is not connected", async () => {
  const unread = await home(false, "unavailable");
  assert.match(unread, /Reading/);
  assert.doesNotMatch(unread, /Not connected|No Live run/);
  const failed = await home(true, "unavailable");
  assert.match(failed, /Not connected/);
  assert.match(failed, /No Live run/);
});
