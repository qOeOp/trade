// The release workflow's release step: once main-ready admitted the commit that carries a version's product, create the
// GitHub release (and with it the version tag) on that commit and wake release-ready, which admits it to deploy-ready.
// A tag created with the workflow's token starts no workflow, so release-ready is dispatched instead of woken by it.
const { execFileSync } = require('node:child_process');
const ready = require('./release-ready.cjs');
const { SHA, VERSION, LINE, STAGING, PRODUCTION, compare } = ready;
const MINUTE = 60 * 1000;

// The newest commit of `branch` at or before `merged` that built the product images. A commit that changes only documentation
// builds none (deploy/remote/README.md, Releasing a version), so a version raised earlier is released on the newest
// commit that did.
async function product(github, repo, merged, branch) {
  for (let page = 1; page <= 5; page++) {
    const runs = (await github.rest.actions.listWorkflowRuns({ ...repo, workflow_id: 'ide-image.yml', branch,
      event: 'push', per_page: 100, page })).data.workflow_runs;
    for (const run of runs) {
      if (run.event === 'push' && run.head_branch === branch && SHA.test(run.head_sha)
          && run.head_repository?.full_name?.toLowerCase() === 'qoeop/trade'
          && await compare(github, repo, run.head_sha, merged)) return run.head_sha;
    }
    if (runs.length < 100) break;
  }
  throw Error(`No ${branch} commit at or before ${merged} built the product images`);
}

// Whether every push run (each workflow's latest) and every check of `sha` has ended, but this run's own (check suite
// `own`).
async function ended(github, repo, sha, own) {
  if (!(await ready.pushRuns(github, repo, sha)).every((run) => run.status === 'completed')) return false;
  const checks = await github.paginate(github.rest.checks.listForRef, { ...repo, ref: sha, filter: 'latest', per_page: 100 });
  return checks.every((check) => check.status === 'completed' || check.check_suite?.id === own);
}

// main-ready's last decision about `sha` when it admitted it, else null. Records are read newest first until one is
// about an earlier commit; records made after `before` are left out.
async function admitted(github, repo, sha, before) {
  const commits = (await github.rest.repos.listCommits({ ...repo, sha: STAGING, per_page: 30 })).data;
  for (const commit of commits) {
    if (before && Date.parse(commit.commit.committer.date) > before) continue;
    const record = await ready.recordAt(github, repo, commit.sha);
    if (!SHA.test(record.revision)) throw Error(`Invalid ${STAGING} record`);
    if (record.revision === sha) return record.image ? record : null;
    if (!await compare(github, repo, sha, record.revision)) break;
  }
  return null;
}

// The replay runtime a service image pairs with (deploy/Dockerfile), '' when it was built without one (replay-pair.py).
const pairOf = (service) => execFileSync('docker', ['run', '--rm', '--network', 'none', '--entrypoint', 'cat', service,
  '/etc/trade/replay-runtime'], { encoding: 'utf8' }).trim();

module.exports = async function release({ github, context, core, version, merged, notes, latest = true,
  sleep = (ms) => new Promise((done) => setTimeout(done, ms)), now = Date.now, minutes = 180, assess = ready.assess,
  pair = pairOf }) {
  const repo = context.repo;
  if (`${repo.owner}/${repo.repo}`.toLowerCase() !== 'qoeop/trade') throw Error('Unexpected repository');
  if (!VERSION.test(`v${version}`) || !SHA.test(merged) || !notes.trim()) throw Error('A version, its merged commit and its notes are required');
  const branch = context.ref.replace('refs/heads/', '');
  if (branch !== 'main' && !LINE.test(branch)) throw Error(`${branch} is not main or a release branch`);
  const deadline = now() + minutes * MINUTE;
  const wait = async (what) => {
    if (now() > deadline) throw Error(`Gave up after ${minutes} minutes waiting for ${what}`);
    await sleep(MINUTE);
  };
  // quality runs on every push to these branches: once it exists, so do the commit's other push runs.
  while (!(await ready.pushRuns(github, repo, merged)).some((run) => run.name === 'quality')) await wait(`the push runs of ${merged}`);
  const sha = await product(github, repo, merged, branch);
  const file = await github.rest.repos.getContent({ ...repo, path: 'pyproject.toml', ref: sha });
  const carried = /^version = "([^"]+)"$/m.exec(Buffer.from(file.data.content, 'base64').toString('utf8'))?.[1];
  if (carried !== version) throw Error(`${sha}, the newest commit that built the product, carries ${carried}, not ${version}`);
  // deploy-ready never goes back, so a version that lacks the one it names, an earlier line's fix, could never follow it.
  // Asked again right before the release: that fix can join main during the wait.
  const follows = async () => {
    if (branch !== 'main') return;
    const { revision } = await ready.recordAt(github, repo, PRODUCTION);
    if (!await compare(github, repo, revision, sha)) {
      throw Error(`${sha} does not contain ${revision}, the version ${PRODUCTION} names, so it could never be admitted after it: `
        + `once a change that builds the product merged after ${revision} joined main, start the workflow again with ${version}`);
    }
  };
  await follows();
  // This run's own check lands on the commit it was started on, and release-ready admits a commit only when every
  // check of it passed: while it runs, main-ready withholds that commit. When that commit is the one to release, the
  // decision that counts is the last one made before this run started, and deciding here leaves this run's own check
  // out (it cannot end before this decision); release-ready admits the version once this run has ended.
  const self = (await github.rest.actions.getWorkflowRun({ ...repo, run_id: context.runId })).data;
  const before = sha === context.sha ? Date.parse(self.run_started_at) : null;
  const own = sha === context.sha ? self.check_suite_id : undefined;
  core.info(`Releasing v${version} on ${sha}, once ${STAGING} admits it`);
  // main-ready decides only when a main build or the schedule wakes it, so a late check (sbom) or a newer main commit
  // can leave it without a decision to admit: once every check of the commit has ended, decide here as it would. A
  // release branch's commit is never on it, so that one is always decided here.
  let record;
  while (!(record = branch === 'main' ? await admitted(github, repo, sha, before) : null)) {
    if (await ended(github, repo, sha, own)) {
      record = await assess({ github, repo, own }, sha);
      if (record?.image) break;
      throw Error(`${sha}'s checks and tested artifacts do not admit it to ${STAGING}; release it by hand once they do`);
    }
    await wait(`${STAGING} to admit ${sha}`);
  }
  let runtime;
  for (let read = 1; runtime === undefined; read++) {  // it pulls the image: a registry's transient error ends no release
    try { runtime = pair(record.service); } catch (error) { if (read === 5) throw error; await sleep(MINUTE); }
  }
  if (!runtime) {
    throw Error(`${sha}'s service image pairs with no replay runtime (the warnings of its ide-image run's job pair say `
      + `why), so no research could run on it: once a change with a changelog.d entry merged, start the workflow again with ${version}`);
  }
  await follows();
  await github.rest.repos.createRelease({ ...repo, tag_name: `v${version}`, target_commitish: sha, name: `v${version}`,
    body: notes, make_latest: latest ? 'true' : 'false' });
  await github.rest.actions.createWorkflowDispatch({ ...repo, workflow_id: 'release-ready.yml', ref: 'main' });  // a branch's version is admitted once main contains it
  core.info(`Released v${version} on ${sha}; release-ready admits it to deploy-ready`);
  // The release list names the indexes of the admitted amd64 images (job atelier).
  return { revision: sha, ide: record.image, service: record.service, runtime: record.runtime };
};
