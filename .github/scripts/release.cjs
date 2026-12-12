// The release workflow's last step: once main-ready admitted the commit that carries a version's product, create the
// GitHub release (and with it the version tag) on that commit and wake release-ready, which admits it to deploy-ready.
// A tag created with the workflow's token starts no workflow, so release-ready is dispatched instead of woken by it.
const SHA = /^[0-9a-f]{40}$/;
const VERSION = /^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$/;
const STAGING = 'main-ready';
const ready = require('./release-ready.cjs');
const MINUTE = 60 * 1000;
// Only the owner may waive the release rules, each time with a reason the notes carry (the owner, 2026-12-12).
const OWNER = 'qoeop';

// The version tag released on the UTC day of `at`, or null: no two versions are released on one UTC day (the owner,
// 2026-12-12, 「补丁版也过门槛、不同日连发」).
async function releasedOn(github, repo, at) {
  const day = new Date(at).toISOString().slice(0, 10);
  const releases = (await github.rest.repos.listReleases({ ...repo, per_page: 30 })).data;
  return releases.find((item) => /^v[0-9]+\.[0-9]+\.[0-9]+$/.test(item.tag_name) && !item.draft
    && (item.published_at ?? item.created_at)?.slice(0, 10) === day)?.tag_name ?? null;
}

// The rules a release must pass, or what the owner's emergency waives: the notes the release carries. `soaked` is whether
// the commit carries its soak's success (release-ready.cjs soaked); the check before the bump passes true.
async function admissible(github, repo, actor, emergency, notes, at, soaked = true) {
  const reason = emergency.trim();
  if (reason && actor.toLowerCase() !== OWNER) throw Error(`Only the owner (${OWNER}) may start an emergency release, not ${actor}`);
  const today = await releasedOn(github, repo, at);
  const waived = [!soaked && 'the soak', today && `the one-version-a-day rule after ${today}`].filter(Boolean);
  if (!waived.length) return notes;
  if (!reason) {
    if (today) throw Error(`${today} was released on this UTC day; release again after 00:00 UTC`);
    return null;
  }
  return `${notes.trimEnd()}\n\n${ready.WAIVED} ${waived.join(' and ')}): ${reason}\n`;
}

const atOrAfter = async (github, repo, before, after) => ['identical', 'ahead'].includes(
  (await github.rest.repos.compareCommitsWithBasehead({ ...repo, basehead: `${before}...${after}` })).data.status);

// The newest main commit at or before `merged` that built the product images. A commit that changes only documentation
// builds none (CHANGELOG.md), so a version raised earlier is released on the newest commit that did.
async function product(github, repo, merged) {
  for (let page = 1; page <= 5; page++) {
    const runs = (await github.rest.actions.listWorkflowRuns({ ...repo, workflow_id: 'ide-image.yml', branch: 'main',
      event: 'push', per_page: 100, page })).data.workflow_runs;
    for (const run of runs) {
      if (run.event === 'push' && run.head_branch === 'main' && SHA.test(run.head_sha)
          && run.head_repository?.full_name?.toLowerCase() === 'qoeop/trade'
          && await atOrAfter(github, repo, run.head_sha, merged)) return run.head_sha;
    }
    if (runs.length < 100) break;
  }
  throw Error(`No main commit at or before ${merged} built the product images`);
}

// Whether every push run (each workflow's latest) and every check of `sha` has ended, but this run's own (check suite
// `own`).
async function ended(github, repo, sha, own) {
  if (!(await ready.pushRuns(github, repo, sha)).every((run) => run.status === 'completed')) return false;
  const checks = await github.paginate(github.rest.checks.listForRef, { ...repo, ref: sha, filter: 'latest', per_page: 100 });
  return checks.every((check) => check.status === 'completed' || check.check_suite?.id === own);
}

// Whether main-ready's last decision about `sha` admitted it. Records are read newest first until one is about an
// earlier commit; records made after `before` are left out.
async function admitted(github, repo, sha, before) {
  const commits = (await github.rest.repos.listCommits({ ...repo, sha: STAGING, per_page: 30 })).data;
  for (const commit of commits) {
    if (before && Date.parse(commit.commit.committer.date) > before) continue;
    const file = await github.rest.repos.getContent({ ...repo, path: 'release.json', ref: commit.sha });
    const record = JSON.parse(Buffer.from(file.data.content, 'base64').toString('utf8'));
    if (!SHA.test(record.revision)) throw Error(`Invalid ${STAGING} record`);
    if (record.revision === sha) return Boolean(record.image);
    if (!await atOrAfter(github, repo, sha, record.revision)) break;
  }
  return false;
}

module.exports = async function release({ github, context, core, version, merged, notes, emergency = '',
  sleep = (ms) => new Promise((done) => setTimeout(done, ms)), now = Date.now, minutes = 180, assess = ready.assess }) {
  const repo = context.repo;
  if (`${repo.owner}/${repo.repo}`.toLowerCase() !== 'qoeop/trade') throw Error('Unexpected repository');
  if (!VERSION.test(version) || !SHA.test(merged) || !notes.trim()) throw Error('A version, its merged commit and its notes are required');
  const deadline = now() + minutes * MINUTE;
  const wait = async (what) => {
    if (now() > deadline) throw Error(`Gave up after ${minutes} minutes waiting for ${what}`);
    await sleep(MINUTE);
  };
  // quality runs on every main push: once it exists, so do the commit's other push runs.
  while (!(await ready.pushRuns(github, repo, merged)).some((run) => run.name === 'quality')) await wait(`the push runs of ${merged}`);
  const sha = await product(github, repo, merged);
  const file = await github.rest.repos.getContent({ ...repo, path: 'pyproject.toml', ref: sha });
  const carried = /^version = "([^"]+)"$/m.exec(Buffer.from(file.data.content, 'base64').toString('utf8'))?.[1];
  if (carried !== version) throw Error(`${sha}, the newest commit that built the product, carries ${carried}, not ${version}`);
  // This run's own check lands on the commit it was started on, and release-ready admits a commit only when every
  // check of it passed: while it runs, main-ready withholds that commit. When that commit is the one to release, the
  // decision that counts is the last one made before this run started, and deciding here leaves this run's own check
  // out (it cannot end before this decision); release-ready admits the version once this run has ended.
  const self = (await github.rest.actions.getWorkflowRun({ ...repo, run_id: context.runId })).data;
  const before = sha === context.sha ? Date.parse(self.run_started_at) : null;
  const own = sha === context.sha ? self.check_suite_id : undefined;
  core.info(`Releasing v${version} on ${sha}, once ${STAGING} admits it`);
  // main-ready decides only when a main build or the schedule wakes it, so a late check (sbom) or a newer main commit
  // can leave it without a decision to admit: once every check of the commit has ended, decide here as it would.
  while (!await admitted(github, repo, sha, before)) {
    if (await ended(github, repo, sha, own)) {
      if ((await assess({ github, repo, own }, sha))?.image) break;
      throw Error(`${sha}'s checks and tested artifacts do not admit it to ${STAGING}; release it by hand once they do`);
    }
    await wait(`${STAGING} to admit ${sha}`);
  }
  const body = await admissible(github, repo, context.actor, emergency, notes, now(), await ready.soaked(github, repo, sha));
  if (body === null) {
    core.notice(`v${version} on ${sha} waits for its soak (${ready.SOAK}): run \`.github/scripts/release-soak.py ${sha}\` `
      + 'on the workstation, then start this workflow again with the same version (CHANGELOG.md, To release a version)');
    return;
  }
  await github.rest.repos.createRelease({ ...repo, tag_name: `v${version}`, target_commitish: sha, name: `v${version}`,
    body, make_latest: 'true' });
  await github.rest.actions.createWorkflowDispatch({ ...repo, workflow_id: 'release-ready.yml', ref: 'main' });
  core.info(`Released v${version} on ${sha}; release-ready admits it to deploy-ready`);
};
module.exports.admissible = admissible;
