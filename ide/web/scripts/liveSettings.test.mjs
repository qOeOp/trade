// A Live run's settings as the page sends them (model/liveSettings.ts): what Live's run_config takes.
import assert from "node:assert/strict";
import { test } from "node:test";
import { namespace } from "./load.mjs";

const { brakeFraction, durationSeconds } = await namespace("model/liveSettings.ts", { sources: [], packages: [] });

test("the brake is sent as a fraction and the duration field's 0 as no duration", () => {
  assert.deepEqual(["15", "15.00001", ".5"].map(brakeFraction), [0.15, 0.15, 0.005]);
  assert.deepEqual(["", "0", "60"].map(durationSeconds), [null, null, 60], "0 is the field's empty value, never a refused 0 s");
  assert.deepEqual(["-5", "1.5", "x"].map(durationSeconds), [undefined, undefined, undefined]);
});
