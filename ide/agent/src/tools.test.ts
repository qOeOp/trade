import assert from "node:assert/strict";
import { test } from "node:test";
import { argv, COMMANDS, CONCURRENT, LIMIT, outcome, productTools, type ToolName } from "./tools.ts";

const product = { root: "/opt/trade", ledger: "research", market: "market" };

// The product's read-only commands. A tool for any other command would let the model write.
const READ_ONLY = new Set(["research state", "research status", "research runs", "candidate list", "candidate show", "replay report", "ledger sql", "market coverage"]);

test("every tool runs a read-only product command", () => {
  for (const [name, spec] of Object.entries(COMMANDS)) {
    const sample = { candidate: "x@1", trial_id: 1, query: "SELECT 1", start: "2026-01-01T00:00:00Z", end: "2026-02-01T00:00:00Z" };
    const [noun, verb] = (spec.argv as (i: unknown) => string[])(sample);
    assert.ok(READ_ONLY.has(`${noun} ${verb}`), `${name} runs ${noun} ${verb}`);
  }
});

test("the profiles follow the noun and verb, and options are --name=value", () => {
  assert.deepEqual(argv(product, "research_state", { line: "ema-cross", full: true } as never),
    ["research", "state", "--ledger=research", "--line=ema-cross", "--full", "--without-image"], "a read pulls no runtime image");
  const runs = COMMANDS.research_runs.input.parse({ by: "sharpe_365" });
  assert.deepEqual(argv(product, "research_runs", runs as never),
    ["research", "runs", "--ledger=research", "--by=sharpe_365", "--limit=30"], "30 runs unless the model asks for more");
  assert.deepEqual(argv(product, "market_coverage", { start: "2026-01-01T00:00:00Z", end: "2026-02-01T00:00:00Z", symbols: ["BTCUSDT"], market_day: "2026-02-01" } as never),
    ["market", "coverage", "--ledger=research", "--market=market", "--start=2026-01-01T00:00:00Z", "--end=2026-02-01T00:00:00Z", "--market-day=2026-02-01", "--symbols", "BTCUSDT"]);
});

test("input that could read as an option is refused", () => {
  const refused: [ToolName, unknown][] = [
    ["ledger_sql", { query: "-- comment\nSELECT 1" }],
    ["candidate_show", { candidate: "--at=x@1" }],
    ["research_status", { at: "-x" }],
    ["market_coverage", { start: "2026-01-01T00:00:00Z", end: "2026-02-01T00:00:00Z", symbols: ["--help"] }],
  ];
  for (const [name, input] of refused) assert.equal(COMMANDS[name].input.safeParse(input).success, false, `${name} ${JSON.stringify(input)}`);
});

test("candidate_show takes every candidate name the ledger takes", () => {
  const shown = COMMANDS.candidate_show.input;
  assert.ok(shown.safeParse({ candidate: `a${"b".repeat(99)}@12` }).success, "a strategy ID is up to 100 characters");
  assert.equal(shown.safeParse({ candidate: `a${"b".repeat(100)}@12` }).success, false);
  assert.equal(shown.safeParse({ candidate: "-x@1" }).success, false, "it starts with a letter or digit");
  assert.ok(shown.safeParse({ candidate: "x@123456789" }).success, "a revision is up to nine digits");
  for (const revision of ["0", "01", "1234567890"]) assert.equal(shown.safeParse({ candidate: `x@${revision}` }).success, false, revision);
});

test("long JSON loses items of its largest arrays, keeps every key and says what it left out", () => {
  const runs = Array.from({ length: 400 }, (_, i) => ({ trial_id: i, note: "x".repeat(100) }));
  const big = JSON.stringify({ excluded: Array.from({ length: 50 }, (_, i) => i), comparison: { runs, measures: ["sharpe_365"] } });
  const cut = outcome("research status", { code: 0, stdout: big, stderr: "" });
  const output = cut.output as { excluded: number[]; comparison: { runs: unknown[]; measures: string[] } };
  assert.ok(JSON.stringify(output).length <= LIMIT);
  assert.equal(cut.truncated, big.length);
  assert.deepEqual(output.excluded, Array.from({ length: 50 }, (_, i) => i));
  assert.deepEqual(output.comparison.measures, ["sharpe_365"]);
  const kept = output.comparison.runs.length - 1;
  assert.deepEqual(output.comparison.runs.slice(0, kept), runs.slice(0, kept));
  assert.equal(output.comparison.runs.at(-1), `[${400 - kept} of 400 items left out to fit ${LIMIT} characters]`);
});

test("long text, or JSON with nothing to cut, keeps its first LIMIT characters", () => {
  for (const big of ["x".repeat(LIMIT * 2), JSON.stringify({ rows: "x".repeat(LIMIT * 2) })]) {
    const cut = outcome("ledger sql", { code: 0, stdout: big, stderr: "" });
    assert.equal(cut.output, big.slice(0, LIMIT));
    assert.equal(cut.truncated, big.length);
  }
});

test("a refusal reaches the model as the product's refusal JSON", async () => {
  const tools = productTools(product, async () => ({ code: 2, stdout: "", stderr: '{"code": "LEDGER_UNAVAILABLE", "message": "down"}' }));
  const result = await tools.research_status.execute!({}, { toolCallId: "1", messages: [] } as never);
  assert.deepEqual(result, { command: "research status --ledger=research", ok: false, output: { code: "LEDGER_UNAVAILABLE", message: "down" }, truncated: null });
});

test("at most CONCURRENT product commands run at once; the rest wait and keep their answers", async () => {
  let running = 0;
  let most = 0;
  const release: (() => void)[] = [];
  const tools = productTools(product, async (args) => {
    running += 1;
    most = Math.max(most, running);
    await new Promise<void>((done) => release.push(done));
    running -= 1;
    return { code: 0, stdout: JSON.stringify({ trial: args.at(-1) }), stderr: "" };
  });
  const calls = Array.from({ length: 6 }, (_, i) =>
    tools.replay_report.execute!({ trial_id: i + 1 }, { toolCallId: String(i), messages: [] } as never));
  for (let released = 0; released < 6; released += 1) {
    while (release.length === 0) await new Promise((tick) => setImmediate(tick));
    assert.ok(running <= CONCURRENT, `${running} commands running at once`);
    release.shift()!();
  }
  const results = await Promise.all(calls);
  assert.equal(most, CONCURRENT);
  assert.deepEqual(results.map((r) => (r as { output: unknown }).output),
    Array.from({ length: 6 }, (_, i) => ({ trial: `--trial-id=${i + 1}` })));
});

test("an aborted call stops its command and frees its slot; a queued one never starts", { timeout: 2000 }, async () => {
  const started: string[] = [];
  const tools = productTools(product, (args, signal) => new Promise((resolve) => {
    started.push(args.at(-1)!);
    signal?.addEventListener("abort", () => resolve({ code: 1, stdout: "", stderr: "aborted" }), { once: true });
  }));
  const turns = Array.from({ length: CONCURRENT + 1 }, () => new AbortController());
  const calls = turns.map((turn, i) =>
    tools.replay_report.execute!({ trial_id: i + 1 }, { toolCallId: String(i), messages: [], abortSignal: turn.signal } as never));
  while (started.length < CONCURRENT) await new Promise((tick) => setImmediate(tick));
  for (const turn of turns) turn.abort();
  const settled = await Promise.allSettled(calls);
  assert.deepEqual(started, Array.from({ length: CONCURRENT }, (_, i) => `--trial-id=${i + 1}`), "the queued call never starts");
  assert.equal(settled.at(-1)!.status, "rejected");
  const later = new AbortController();
  const next = tools.replay_report.execute!({ trial_id: 9 }, { toolCallId: "9", messages: [], abortSignal: later.signal } as never);
  while (started.length === CONCURRENT) await new Promise((tick) => setImmediate(tick));
  assert.equal(started.at(-1), "--trial-id=9", "a later call gets a slot");
  later.abort();
  await next;
});
