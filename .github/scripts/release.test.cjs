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
    assessed: [], admits: false, checks: {}, published: [], actor: 'someone', soaked: true, notices: [] };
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
    async listReleases() { return { data: f.published }; },
    listCommitStatusesForRef() {},
  };
  f.github = { rest: { actions, checks, repos }, async paginate(method, args) {
    if (method === checks.listForRef) return f.checks[args.ref] ?? [];
    if (method === repos.listCommitStatusesForRef) {
      return f.soaked ? [{ context: 'release-gate/soak', state: 'success', creator: { login: 'qOeOp' } }] : [];
    }
    assert.equal(method, actions.listWorkflowRunsForRepo); return f.runs[args.head_sha] ?? [];
  } };
  let clock = Date.parse('2026-12-12T08:00:00Z');
  f.go = (merged = B, started = A, emergency = '') => release({ github: f.github,
    context: { repo: { owner: 'qOeOp', repo: 'trade' }, sha: started, runId: 77, actor: f.actor },
    core: { info() {}, notice: (text) => f.notices.push(text) }, version: '0.5.0', merged, notes: '- An entry.\n', emergency, now: () => clock,
    sleep: async () => { f.sleeps++; clock += 60 * 1000; f.onSleep(f); },
    assess: async (job, sha) => { f.assessed.push([sha, job.own]); return { revision: sha, image: f.admits ? 'ide' : null }; } });
  return f;
}

test('the merged bump is released once main-ready admits it, and release-ready is dispatched', async () => {
  const f = fixture(); f.staged = []; f.runs[B].push(run('runtime-image', B, { status: 'in_progress', conclusion: null }));
  f.onSleep = (g) => { if (g.sleeps === 2) g.staged = [{ revision: B, image: null }]; if (g.sleeps === 3) g.staged = [{ revision: B, image: 'ide' }]; };
  await f.go();
  assert.deepEqual([f.sleeps, f.assessed], [3, []]);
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
  await h.go(B, B);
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

test('no second version on one UTC day, unless the owner states an emergency, whose reason the notes carry', async () => {
  const today = [{ tag_name: 'v0.4.4', draft: false, published_at: '2026-12-12T00:30:00Z' }];
  const f = fixture(); f.published = today;
  await assert.rejects(f.go(), /v0.4.4 was released on this UTC day; release again after 00:00 UTC/);
  const g = fixture(); g.published = today;
  await assert.rejects(g.go(B, A, 'the release host cannot start Paper'), /Only the owner \(qoeop\) may start an emergency release, not someone/);
  for (const h of [f, g]) assert.deepEqual([h.releases, h.dispatches], [[], []]);
  const k = fixture(); k.published = today; k.actor = 'qOeOp';
  await k.go(B, A, 'the release host cannot start Paper');
  assert.equal(k.releases[0].body, '- An entry.\n\nEmergency release (the owner waived the one-version-a-day rule after v0.4.4): the release host cannot start Paper\n');
  // With no version released that UTC day there is nothing to waive, and the notes claim no waiver.
  const n = fixture(); n.actor = 'qOeOp';
  await n.go(B, A, 'the release host cannot start Paper');
  assert.equal(n.releases[0].body, '- An entry.\n');
  // The day before, a draft or another tag shape does not count.
  const m = fixture(); m.published = [{ tag_name: 'v0.4.4', draft: false, published_at: '2026-12-11T23:59:59Z' },
    { tag_name: 'v0.5.0', draft: true, created_at: '2026-12-12T01:00:00Z' }, { tag_name: 'line/v0', published_at: '2026-12-12T01:00:00Z' }];
  await m.go();
  assert.equal(m.releases[0].body, '- An entry.\n');
});

test('a version is released only once its commit carries the soak success; the owner\'s emergency waives the soak', async () => {
  const f = fixture(); f.soaked = false;
  await f.go();
  assert.deepEqual([f.releases, f.dispatches], [[], []]);
  assert.match(f.notices[0], new RegExp(`v0.5.0 on ${B} waits for its soak \\(release-gate/soak\\): run .*release-soak.py ${B}`));
  const g = fixture(); g.soaked = false; g.actor = 'qOeOp';
  await g.go(B, A, 'the release host cannot start Paper');
  assert.equal(g.releases[0].body, '- An entry.\n\nEmergency release (the owner waived the soak): the release host cannot start Paper\n');
  const h = fixture(); h.soaked = false; h.actor = 'qOeOp'; h.published = [{ tag_name: 'v0.4.4', published_at: '2026-12-12T00:30:00Z' }];
  await h.go(B, A, 'down');
  assert.equal(h.releases[0].body,
    '- An entry.\n\nEmergency release (the owner waived the soak and the one-version-a-day rule after v0.4.4): down\n');
});
