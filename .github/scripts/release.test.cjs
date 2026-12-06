const assert = require('node:assert/strict');
const { test } = require('node:test');
const release = require('./release.cjs');
// Commits in main order: A before B before C (the fake compare orders them by name).
const A = 'a'.repeat(40), B = 'b'.repeat(40), C = 'c'.repeat(40);
const run = (name, sha, fields = {}) => ({ name, event: 'push', head_branch: 'main', head_sha: sha,
  head_repository: { full_name: 'qOeOp/trade' }, status: 'completed', conclusion: 'success', ...fields });
const encode = (value) => ({ data: { content: Buffer.from(value).toString('base64') } });

function fixture() {
  const f = { runs: { [A]: [run('quality', A), run('ide-image', A)], [B]: [run('quality', B), run('ide-image', B)] },
    images: [run('ide-image', B), run('ide-image', A)], versions: { [A]: '0.4.4', [B]: '0.5.0' },
    staged: [{ revision: B, image: 'ide' }], releases: [], dispatches: [], sleeps: 0, onSleep() {},
    assessed: [], admits: false, checks: {} };
  const actions = {
    listWorkflowRunsForRepo() {},
    async listWorkflowRuns({ workflow_id, page }) {
      assert.equal(workflow_id, 'ide-image.yml');
      return { data: { workflow_runs: page === 1 ? f.images : [] } };
    },
    async createWorkflowDispatch(args) { f.dispatches.push(args.workflow_id); },
    async getWorkflowRun({ run_id }) { assert.equal(run_id, 77); return { data: { run_started_at: '2026-11-22T10:00:00Z', check_suite_id: 9 } }; },
  };
  const checks = { listForRef() {} };
  const repos = {
    async compareCommitsWithBasehead({ basehead }) {
      const [before, after] = basehead.split('...');
      return { data: { status: before === after ? 'identical' : before < after ? 'ahead' : 'behind' } };
    },
    async listCommits({ sha }) {
      assert.equal(sha, 'main-ready');
      return { data: f.staged.map((record, i) => ({ sha: `staged-${i}`, commit: { committer: { date: record.at ?? '2026-11-22T09:00:00Z' } } })) };
    },
    async getContent({ path, ref }) {
      if (path === 'pyproject.toml') return encode(`[project]\nname = "x"\nversion = "${f.versions[ref]}"\n`);
      return encode(JSON.stringify(f.staged[Number(ref.slice('staged-'.length))]));
    },
    async createRelease(args) { f.releases.push(args); },
  };
  f.github = { rest: { actions, checks, repos }, async paginate(method, args) {
    if (method === checks.listForRef) return f.checks[args.ref] ?? [];
    assert.equal(method, actions.listWorkflowRunsForRepo); return f.runs[args.head_sha] ?? [];
  } };
  let clock = 0;
  f.go = (merged = B, started = A) => release({ github: f.github, context: { repo: { owner: 'qOeOp', repo: 'trade' }, sha: started, runId: 77 },
    core: { info() {} }, version: '0.5.0', merged, notes: '- An entry.\n', now: () => clock,
    sleep: async () => { f.sleeps++; clock += 60 * 1000; f.onSleep(f); },
    assess: async (job, sha) => { f.assessed.push([sha, job.own]); return { revision: sha, image: f.admits ? 'ide' : null }; } });
  return f;
}

test('the merged bump is released once main-ready admits it, and release-ready is dispatched', async () => {
  const f = fixture(); f.staged = [];
  f.onSleep = (g) => { if (g.sleeps === 2) g.staged = [{ revision: B, image: null }]; if (g.sleeps === 3) g.staged = [{ revision: B, image: 'ide' }]; };
  await f.go();
  assert.equal(f.sleeps, 3);
  assert.deepEqual(f.releases.map(({ tag_name, target_commitish, name, body }) => [tag_name, target_commitish, name, body]),
    [['v0.5.0', B, 'v0.5.0', '- An entry.\n']]);
  assert.deepEqual(f.dispatches, ['release-ready.yml']);
});

test('a documentation-only merge releases the newest commit that built the product', async () => {
  const f = fixture(); f.runs[C] = [run('quality', C)]; f.staged = [{ revision: B, image: 'ide' }];
  await f.go(C);
  assert.equal(f.releases[0].target_commitish, B);
});

test('nothing is released while the merge has no push runs, nor when the product carries another version', async () => {
  const f = fixture(); f.runs[B] = [];
  await assert.rejects(f.go(), /Gave up after 180 minutes waiting for the push runs/);
  const g = fixture(); g.versions[B] = '0.4.4';
  await assert.rejects(g.go(), /carries 0.4.4, not 0.5.0/);
  for (const h of [f, g]) assert.deepEqual([h.releases, h.dispatches], [[], []]);
});

test('a failed run, or main-ready passing the commit by, ends the wait without a release', async () => {
  const f = fixture(); f.staged = [{ revision: B, image: null }]; f.runs[B].push(run('ide-web', B, { conclusion: 'failure' }));
  await assert.rejects(f.go(), /main-ready cannot admit .*: ide-web failure/);
  const g = fixture(); g.staged = [{ revision: C, image: 'ide' }, { revision: A, image: 'ide' }];
  await assert.rejects(g.go(), /moved past .* without admitting it/);
  const h = fixture(); h.staged = [{ revision: A, image: 'ide' }];
  await assert.rejects(h.go(), /Gave up after 180 minutes waiting for main-ready/);
  for (const k of [f, g, h]) assert.deepEqual(k.releases, []);
});

test('on the commit this run started on, main-ready withholding it while the run is going does not count', async () => {
  const f = fixture(); f.staged = [{ revision: B, image: null, at: '2026-11-22T10:15:00Z' }, { revision: B, image: 'ide' }];
  await f.go(B, B);
  assert.equal(f.releases[0].target_commitish, B); assert.equal(f.sleeps, 0);
  const g = fixture(); g.staged = [{ revision: B, image: null, at: '2026-11-22T10:15:00Z' }, { revision: B, image: 'ide' }];
  await assert.rejects(g.go(B, A), /Gave up/);
});

test('a commit main-ready withheld and then moved past is decided here, once its push runs have ended', async () => {
  const f = fixture(); f.staged = [{ revision: C, image: 'ide' }, { revision: B, image: null }]; f.admits = true;
  await f.go();
  assert.deepEqual([f.assessed, f.releases[0].target_commitish, f.sleeps], [[[B, undefined]], B, 0]);
  const g = fixture(); g.staged = [{ revision: C, image: 'ide' }, { revision: B, image: null }];
  await assert.rejects(g.go(), /moved past .* without admitting it, and its checks and tested artifacts do not admit/);
  const h = fixture(); h.staged = [{ revision: C, image: 'ide' }, { revision: B, image: null }]; h.admits = true;
  h.runs[B].push(run('runtime-image', B, { status: 'in_progress', conclusion: null }));
  h.onSleep = (k) => { if (k.sleeps === 2) k.runs[B].pop(); };
  await h.go();
  assert.deepEqual([h.assessed.map(([sha]) => sha), h.sleeps], [[B], 2], 'never decided while a push run is still going');
  const k = fixture(); k.staged = [{ revision: B, image: null }]; k.onSleep = (m) => { m.admits = m.sleeps === 2; };
  await k.go().catch((error) => assert.fail(`a withheld newest source its checks admit is released here: ${error}`));
  assert.deepEqual([g.releases, k.assessed.map(([sha]) => sha), k.releases[0].target_commitish], [[], [B, B, B], B]);
});

test('a commit main-ready moved past is not given up while a late check of it (sbom) is still going', async () => {
  const f = fixture(); f.staged = [{ revision: C, image: 'ide' }, { revision: B, image: null }];
  f.checks[B] = [{ name: 'sbom', status: 'in_progress', check_suite: { id: 5 } }];
  f.onSleep = (g) => { if (g.sleeps === 2) { g.checks[B][0].status = 'completed'; g.admits = true; } };
  await f.go();
  assert.deepEqual([f.assessed.length, f.sleeps, f.releases[0].target_commitish], [3, 2, B]);
  const g = fixture(); g.staged = [{ revision: C, image: 'ide' }, { revision: B, image: null }];
  g.checks[B] = [{ name: 'sbom', status: 'in_progress', check_suite: { id: 5 } }];
  g.onSleep = (h) => { if (h.sleeps === 1) h.checks[B][0].status = 'completed'; };
  await assert.rejects(g.go(), /moved past .* without admitting it/);
  assert.deepEqual([g.sleeps, g.releases], [1, []]);
});

test('on the commit this run started on, the decision here leaves out only this run\'s own check', async () => {
  const f = fixture(); f.staged = [{ revision: C, image: 'ide' }, { revision: B, image: null }]; f.admits = true;
  f.checks[B] = [{ name: 'release', status: 'in_progress', check_suite: { id: 9 } }];
  await f.go(B, B);
  assert.deepEqual([f.assessed, f.releases[0].target_commitish], [[[B, 9]], B]);
  const g = fixture(); g.staged = [{ revision: C, image: 'ide' }, { revision: B, image: null }];
  g.checks[B] = [{ name: 'release', status: 'in_progress', check_suite: { id: 9 } }];
  await assert.rejects(g.go(B, B), /moved past .* without admitting it/, 'its own check is not a late check to wait for');
  const h = fixture(); h.staged = [{ revision: C, image: 'ide' }, { revision: B, image: null }]; h.admits = true;
  await h.go(B, A);
  assert.deepEqual(h.assessed, [[B, undefined]], 'another commit\'s decision leaves no check out');
});
