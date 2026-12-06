// lib/format.ts: how old an observation reads (ago), a contract price (price), a dollar amount (usd), and which runs of
// text without spaces the detail prose shows as copyable chips (isToken).
import assert from "node:assert/strict";
import { test } from "node:test";
import { loader } from "./load.mjs";

const { ago, isToken, MISSING, price, usd } = await loader().namespace("lib/format.ts");

test("hashes, IDs and paths are chips; code a reviewer quotes stays text", () => {
  for (const id of ["b0nc6rjgjo66ders6s82q8edgvlgu3cp", "sha256:3f2a9c0d1e4b5a6f7c8d9e0f1a2b3c4d",
    "add_judgment:63099925064f47f757a7fe9b41427f11193edd590ae21cf780fa33e9e8a4a033", "/tmp/research-01c4/report.json",
    "https://qoeop.github.io/trade/rd/design"]) assert.ok(isToken(id), id);
  for (const code of ["BarType.from_bar_spec_and_standard,", "subscribe_bars(bar_type),", "portfolio.equity(venue=)",
    "Money/Price/Quantity.as_decimal", "2023-04-11T00:00:59.999000+00:00", "repair-staged-entry-add-position"]) assert.ok(!isToken(code), code);
});

test("ago is in the largest whole unit: seconds, then minutes, hours and days", () => {
  const now = Date.UTC(2026, 11, 6), at = (s) => ago(now - s * 1000, now);
  assert.equal(at(0), "0 s");
  assert.equal(at(59), "59 s");
  assert.equal(at(60), "1 min");
  assert.equal(at(3599), "59 min");
  assert.equal(at(3600), "1 h");
  assert.equal(at(5400), "1 h");
  assert.equal(at(86_399), "23 h");
  assert.equal(at(86_400), "1 d");
  assert.equal(at(3 * 86_400 + 7200), "3 d");
  assert.equal(ago(now + 5000, now), "0 s");
});

test("price keeps four significant figures without exponents, whole and grouped from 1,000", () => {
  assert.equal(price(null), MISSING);
  assert.equal(price(109_420.4), "109,420");
  assert.equal(price(1234.5), "1,235");
  assert.equal(price(3.41249), "3.412");
  assert.equal(price(0.000012341), "0.00001234");
});

test("usd is compact in the largest unit, two places by default", () => {
  assert.equal(usd(null), MISSING);
  assert.equal(usd(1.5612e12), "$1.56T");
  assert.equal(usd(8.2e8), "$820M");
  assert.equal(usd(4.1e9, 1), "$4.1B");
  assert.equal(usd(4100), "$4.1K");
  assert.equal(usd(1000), "$1K");
  assert.equal(usd(999.5), "$999.5");
  assert.equal(usd(0), "$0");
});

test("usd moves up a unit when rounding reaches 1000 of the smaller one", () => {
  assert.equal(usd(999_996_000), "$1B");
  assert.equal(usd(999_960_000, 1), "$1B");
  assert.equal(usd(999_999), "$1M");
  assert.equal(usd(999.996), "$1K");
  assert.equal(usd(999_500), "$999.5K");
  assert.equal(usd(999.996e12), "$1000T");
});
