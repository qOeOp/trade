const assert = require('node:assert/strict');
const { test } = require('node:test');
const release = require('./release.cjs');
// Commits in main order: A before B before C (the fake compare orders them by name).
const A = 'a'.repeat(40), B = 'b'.repeat(40), C = 'c'.repeat(40);
const run = (name, sha, fields = {}) => ({ name, id: 1, workflow_id: name, event: 'push', head_branch: 'main', head_sha: sha,
  head_repository: { full_name: 'qOeOp/trade' }, status: 'completed', conclusion: 'success', ...fields });
const encode = (value) => ({ data: { content: Buffer.from(value).toString('base64') } });

function fixture() {
  const f = { runs: { [A]: [run('quality', A), run('ide-image', A)], [B]: [run('quality', B), run('ide-image', B)] },
    images: [run('ide-image', B), run('ide-image', A)], versions: { [A]: '0.4.4', [B]: '0.5.0' },
    staged: [{ revision: B, image: 'ide' }], releases: [], dispatches: [], sleeps: 0, onSleep() {},
    ref: 'refs/heads/main', deployed: A, latest: undefined, assessed: [], admits: false, checks: {}, pair: 'runtime' };
  const actions = {
    listWorkflowRunsForRepo() {},
    async listWorkflowRuns({ workflow_id, page, branch }) {
      assert.equal(`refs/heads/${branch}`, f.ref);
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
      if (ref === 'deploy-ready') return encode(JSON.stringify({ revision: f.deployed }));
      if (path === 'pyproject.toml') return encode(`[project]\nname = "x"\nversion = "${f.versions[ref]}"\n`);
      return encode(JSON.stringify(f.staged[Number(ref.slice('staged-'.length))]));
    },
    async createRelease(args) { f.releases.push(args); },
  };
  f.github = { rest: { actions, checks, repos }, async paginate(method, args) {
    if (method === checks.listForRef) return f.checks[args.ref] ?? [];
    assert.equal(method, actions.listWorkflowRunsForRepo); return f.runs[args.head_sha] ?? [];
  } };
  let clock = Date.parse('2026-12-12T08:00:00Z');
  f.go = (merged = B, started = A) => release({ github: f.github,
    context: { repo: { owner: 'qOeOp', repo: 'trade' }, sha: started, runId: 77, ref: f.ref },
    core: { info() {} }, version: '0.5.0', merged, notes: '- An entry.\n', now: () => clock,
    pair: () => f.pair, latest: f.latest,
    sleep: async () => { f.sleeps++; clock += 60 * 1000; f.onSleep(f); },
    assess: async (job, sha) => { f.assessed.push([sha, job.own]); return { revision: sha, image: f.admits ? 'ide' : null, service: 'assessed', runtime: 'r' }; } });
  return f;
}

test('the merged bump is released once main-ready admits it, and release-ready is dispatched', async () => {
  const f = fixture(); f.staged = []; f.runs[B].push(run('runtime-image', B, { status: 'in_progress', conclusion: null }));
  f.onSleep = (g) => { if (g.sleeps === 2) g.staged = [{ revision: B, image: null }]; if (g.sleeps === 3) g.staged = [{ revision: B, image: 'ide', service: 'staged', runtime: 'r' }]; };
  assert.deepEqual(await f.go(), { revision: B, ide: 'ide', service: 'staged', runtime: 'r' }, 'the admitted images name the release list entry');
  assert.deepEqual([f.sleeps, f.assessed], [3, []]);
  assert.deepEqual(f.releases.map(({ tag_name, target_commitish, name, body }) => [tag_name, target_commitish, name, body]),
    [['v0.5.0', B, 'v0.5.0', '- An entry.\n']]);
  assert.deepEqual(f.dispatches, ['release-ready.yml']);
});

test('a commit whose service image pairs with no replay runtime is not released', async () => {
  const f = fixture(); f.pair = '';
  await assert.rejects(f.go(), /pairs with no replay runtime/);
  assert.deepEqual([f.releases, f.dispatches], [[], []]);
  for (const [failures, released] of [[4, 1], [5, 0]]) {
    const g = fixture(); let reads = 0;
    Object.defineProperty(g, 'pair', { get() { if (++reads <= failures) throw Error('502 Bad Gateway'); return 'runtime'; } });
    await (released ? g.go() : assert.rejects(g.go(), /502/));
    assert.equal(g.releases.length, released, 'a transient pull error ends no release');
  }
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

test('a commit whose checks have all ended and do not admit it ends the wait without a release', async () => {
  const f = fixture(); f.staged = [{ revision: B, image: null }]; f.runs[B].push(run('ide-web', B, { conclusion: 'failure' }));
  await assert.rejects(f.go(), /checks and tested artifacts do not admit it/);
  const g = fixture(); g.staged = [{ revision: C, image: 'ide' }, { revision: A, image: 'ide' }];
  await assert.rejects(g.go(), /checks and tested artifacts do not admit it/);
  // A late check (sbom, started once runtime-image ends) keeps the wait, also once main-ready moved past the commit.
  const h = fixture(); h.staged = [{ revision: C, image: 'ide' }, { revision: A, image: 'ide' }];
  h.checks[B] = [{ name: 'sbom', status: 'in_progress', check_suite: { id: 5 } }];
  await assert.rejects(h.go(), /Gave up after 180 minutes waiting for main-ready/);
  for (const k of [f, g, h]) assert.deepEqual([k.releases, k.dispatches], [[], []]);
  assert.deepEqual([f.assessed, g.assessed, h.assessed], [[[B, undefined]], [[B, undefined]], []]);
});

test('on the commit this run started on, main-ready withholding it while the run is going does not count', async () => {
  const f = fixture(); f.staged = [{ revision: B, image: null, at: '2026-11-22T10:15:00Z' }, { revision: B, image: 'ide' }];
  await f.go(B, B);
  assert.equal(f.releases[0].target_commitish, B); assert.equal(f.sleeps, 0);
  const g = fixture(); g.staged = [{ revision: B, image: null, at: '2026-11-22T10:15:00Z' }, { revision: B, image: 'ide' }];
  await assert.rejects(g.go(B, A), /do not admit/);
  // Deciding here leaves out this run's own check, which cannot end first, and only on the commit it started on.
  const h = fixture(); h.staged = []; h.admits = true;
  h.checks[B] = [{ name: 'release', status: 'in_progress', check_suite: { id: 9 } }];
  assert.deepEqual(await h.go(B, B), { revision: B, ide: 'ide', service: 'assessed', runtime: 'r' });
  assert.deepEqual([h.assessed, h.releases[0].target_commitish], [[[B, 9]], B]);
  const k = fixture(); k.staged = []; k.admits = true; k.checks[B] = h.checks[B];
  await assert.rejects(k.go(B, A), /Gave up/);
});

test('a commit main-ready withheld and then moved past is decided here, once its push runs and checks have ended', async () => {
  const f = fixture(); f.staged = [{ revision: C, image: 'ide' }, { revision: B, image: null }]; f.admits = true;
  await f.go();
  assert.deepEqual([f.assessed, f.releases[0].target_commitish, f.sleeps], [[[B, undefined]], B, 0]);
  const g = fixture(); g.staged = [{ revision: C, image: 'ide' }, { revision: B, image: null }];
  await assert.rejects(g.go(), /checks and tested artifacts do not admit it/);
  const h = fixture(); h.staged = [{ revision: C, image: 'ide' }, { revision: B, image: null }]; h.admits = true;
  h.runs[B].push(run('runtime-image', B, { status: 'in_progress', conclusion: null }));
  h.onSleep = (k) => { if (k.sleeps === 2) k.runs[B].pop(); };
  await h.go();
  assert.deepEqual([h.assessed.map(([sha]) => sha), h.sleeps], [[B], 2], 'never decided while a push run is still going');
  // The decision is release-ready's: a failed docs-pages run, or a failed run a later run of its workflow superseded,
  // does not end the wait.
  const k = fixture(); k.staged = [{ revision: C, image: 'ide' }, { revision: B, image: null }]; k.admits = true;
  k.runs[B].push(run('docs-pages', B, { conclusion: 'failure' }), run('quality', B, { id: 0, conclusion: 'failure' }));
  k.checks[B] = [{ name: 'sbom', status: 'in_progress', check_suite: { id: 5 } }];
  k.onSleep = (m) => { if (m.sleeps === 2) m.checks[B][0].status = 'completed'; };
  await k.go();
  assert.deepEqual([g.releases, k.assessed, k.sleeps, k.releases[0].target_commitish], [[], [[B, undefined]], 2, B]);
});


test('a release branch releases its own newest build, decided here, and leaves "latest" with the newest version', async () => {
  const f = fixture(); f.ref = 'refs/heads/release/0.5'; f.latest = false; f.admits = true;
  for (const item of [...f.images, ...f.runs[A], ...f.runs[B]]) item.head_branch = 'release/0.5';
  await f.go();  // main-ready's record of B is no decision about this branch
  assert.deepEqual([f.assessed, f.releases[0].target_commitish, f.releases[0].make_latest], [[[B, undefined]], B, 'false']);
  const main = fixture(); await main.go(); assert.equal(main.releases[0].make_latest, 'true');
  const late = fixture(); late.deployed = C; // an earlier line's fix the version to release does not contain
  await assert.rejects(late.go(), /does not contain c{40}/); assert.deepEqual(late.releases, []);
  const during = fixture(); during.staged = []; during.runs[B].push(run('runtime-image', B, { status: 'in_progress', conclusion: null }));
  during.onSleep = (g) => { g.deployed = C; g.staged = [{ revision: B, image: 'ide' }]; };
  await assert.rejects(during.go(), /does not contain c{40}/); assert.deepEqual([during.sleeps, during.releases], [1, []]);
  const other = fixture(); other.ref = 'refs/heads/feature';
  await assert.rejects(other.go(), /not main or a release branch/); assert.deepEqual(other.releases, []);
});
