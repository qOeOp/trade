// CI owns eligibility. The host receives only the main source identity and tested native digest.
// Two channels share the checks and the record: main-ready follows every main build (staging), and
// deploy-ready, which the host reads, follows only the commit of the newest version tag (production), and of an
// earlier line's newest while that line has a branch `release/0.N` (patches).
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { execFileSync } = require('node:child_process');
const SHA = /^[0-9a-f]{40}$/;
// Admission serves the author's own deployment only: these are the author's GHCR image names, deliberately not
// settings (deploy/remote/README.md, Who this is for).
const IMAGE = /^ghcr\.io\/qoeop\/trade-ide@sha256:[0-9a-f]{64}$/;
const SERVICE = /^ghcr\.io\/qoeop\/trade-service@sha256:[0-9a-f]{64}$/;
const RUNTIME = /^ghcr\.io\/qoeop\/trade-runtime@sha256:[0-9a-f]{64}$/;
const ownJobs = new Set(['release-ready', 'eligibility-tests']);
// A version tag, vX.Y.Z without leading zeros: the form the release workflow tags.
const VERSION = /^v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$/;
// The branch an earlier line's fixes are released from; its commits pass the same checks as main's.
const LINE = /^release\/0\.(0|[1-9][0-9]*)$/;
const releasable = (branch) => branch === 'main' || LINE.test(branch);
const STAGING = 'main-ready', PRODUCTION = 'deploy-ready';
// The host never reports back, so the record says only what CI did.
const ADMITTED = 'admitted to deploy-ready; the host switches on its next release tick';
const outside = new Set(['docs-pages']);

function archive(bytes) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'web-image-'));
  try {
    const file = path.join(root, 'image.zip');
    fs.writeFileSync(file, Buffer.from(bytes));
    return JSON.parse(execFileSync('unzip', ['-p', file, 'release.json'], { encoding: 'utf8', maxBuffer: 4096 }));
  } finally { fs.rmSync(root, { recursive: true, force: true }); }
}
const forward = (comparison) => ['identical', 'ahead'].includes(comparison.data.status);

async function testedArtifact(github, repo, built, prefix, sha, readArchive, allowMissing = false) {
  const artifacts = await github.paginate(github.rest.actions.listWorkflowRunArtifacts, { ...repo, run_id: built.id, per_page: 100 });
  const native = artifacts.filter((item) => !item.expired && item.name.startsWith(`${prefix}-amd64-`)
    && /^[1-9][0-9]*$/.test(item.name.slice(`${prefix}-amd64-`.length))
    && Number(item.name.split('-').at(-1)) <= built.run_attempt);
  const artifact = native.sort((a, b) => Number(b.name.split('-').at(-1)) - Number(a.name.split('-').at(-1)))[0];
  if (!artifact && allowMissing) return null;
  if (!artifact || artifact.workflow_run?.head_sha !== sha) throw Error('Successful native run has no matching attempt artifact');
  const download = await github.rest.actions.downloadArtifact({ ...repo, artifact_id: artifact.id, archive_format: 'zip' });
  const record = readArchive(download.data);
  if (record.revision !== sha) throw Error('Native artifact identity does not match its admitted source');
  return record;
}

async function pushRuns(github, repo, sha) {
  const runs = await github.paginate(github.rest.actions.listWorkflowRunsForRepo, { ...repo, head_sha: sha, event: 'push', per_page: 100 });
  const latest = new Map();
  for (const run of runs) {
    if (run.event !== 'push' || !releasable(run.head_branch) || run.head_sha !== sha
        || run.head_repository?.full_name?.toLowerCase() !== 'qoeop/trade') continue;
    const previous = latest.get(run.workflow_id);
    if (!previous || run.id > previous.id || (run.id === previous.id && run.run_attempt > previous.run_attempt)) latest.set(run.workflow_id, run);
  }
  return [...latest.values()];
}

// `own`: the check suite of the release run deciding here (release.cjs), whose own check cannot wait for itself.
async function green(github, repo, sha, runs, own) {
  // The documentation site is not part of the release: neither its push run nor that run's jobs decide eligibility.
  const docs = new Set(runs.filter((run) => outside.has(run.name) && Number.isInteger(run.check_suite_id))
    .map((run) => run.check_suite_id));
  if (Number.isInteger(own)) docs.add(own);
  const values = runs.filter((run) => !outside.has(run.name));
  if (!values.some((run) => run.name === 'quality')
      || !values.every((run) => run.status === 'completed' && run.conclusion === 'success')) return false;
  const checks = await github.paginate(github.rest.checks.listForRef, { ...repo, ref: sha, filter: 'latest', per_page: 100 });
  const required = checks.filter((check) => !(check.app?.slug === 'github-actions'
    && (ownJobs.has(check.name) || docs.has(check.check_suite?.id))));
  return required.length > 0 && required.every((check) => check.status === 'completed' && ['success', 'skipped'].includes(check.conclusion));
}

function runtimeInputs(github, repo) {
  const cache = new Map();
  return async (sha) => {
    if (!cache.has(sha)) cache.set(sha, (async () => {
      const commit = await github.rest.git.getCommit({ ...repo, commit_sha: sha });
      if (commit.data.sha !== sha || !SHA.test(commit.data.tree?.sha)) throw Error('Invalid runtime input commit identity');
      const found = await github.rest.git.getTree({ ...repo, tree_sha: commit.data.tree.sha, recursive: '1' });
      if (found.data.truncated || found.data.sha !== commit.data.tree.sha || !Array.isArray(found.data.tree)) {
        throw Error('Runtime input tree is incomplete or invalid');
      }
      const tree = found.data.tree.map(({ path, mode, type, sha }) => ({ path, mode, type, sha }));
      const dockerfiles = tree.filter((entry) => entry.path === 'engine/runtime/Dockerfile');
      // An old commit built its runtime from another path (backtest/runtime/Dockerfile): it cannot match.
      if (!dockerfiles.length) return { dockerfileSha: null, project() { throw Error('Runtime Dockerfile is missing'); } };
      const dockerfile = dockerfiles[0];
      if (dockerfiles.length !== 1 || dockerfile.type !== 'blob'
          || !['100644', '100755'].includes(dockerfile.mode) || !SHA.test(dockerfile.sha)) {
        throw Error('Runtime Dockerfile is missing or invalid');
      }
      let projection;
      return { dockerfileSha: dockerfile.sha, project() {
        if (!projection) projection = (async () => {
          const blob = await github.rest.git.getBlob({ ...repo, file_sha: dockerfile.sha });
          if (blob.data.sha !== dockerfile.sha || blob.data.encoding !== 'base64' || typeof blob.data.content !== 'string') {
            throw Error('Invalid runtime Dockerfile blob');
          }
          const bytes = Buffer.from(blob.data.content, 'base64');
          const text = bytes.toString('utf8');
          if (bytes.length > 1024 * 1024 || !Buffer.from(text, 'utf8').equals(bytes)) throw Error('Invalid runtime Dockerfile encoding or size');
          const input = JSON.stringify({ tree, dockerfile: text });
          if (Buffer.byteLength(input) > 16 * 1024 * 1024) throw Error('Runtime input tree exceeds the projection limit');
          // Execute only the trusted publisher checkout's helper, never code from the candidate tree.
          const value = JSON.parse(execFileSync('python3', [path.resolve(__dirname, '../../deploy/runtime_inputs.py')], {
            input, encoding: 'utf8', stdio: ['pipe', 'pipe', 'pipe'], maxBuffer: 16 * 1024 * 1024,
          }));
          if (!Array.isArray(value) || !value.length) throw Error('Runtime input projection is empty or invalid');
          return JSON.stringify(value);
        })();
        return projection;
      } };
    })());
    return cache.get(sha);
  };
}

async function matchingRuntime(github, repo, sha, readArchive, inputs, own, branch) {
  const expected = await inputs(sha);
  if (!expected.dockerfileSha) throw Error('Runtime Dockerfile is missing or invalid');
  const expectedProjection = await expected.project();
  const candidates = [];
  // A release branch's commit may run on a runtime main built before the branch was cut.
  for (const from of new Set([branch, 'main'])) {
    candidates.push(...await github.paginate(github.rest.actions.listWorkflowRuns, { ...repo, workflow_id: 'runtime-image.yml',
      branch: from, event: 'push', status: 'success', per_page: 100 }));
  }
  for (const run of candidates) {
    if (run.event !== 'push' || !releasable(run.head_branch)
        || run.head_repository?.full_name?.toLowerCase() !== 'qoeop/trade' || !SHA.test(run.head_sha)
        || run.status !== 'completed' || run.conclusion !== 'success') continue;
    if (!forward(await github.rest.repos.compareCommitsWithBasehead({ ...repo, basehead: `${run.head_sha}...${sha}` }))) continue;
    const values = await pushRuns(github, repo, run.head_sha);
    const latest = values.find((item) => item.name === 'runtime-image');
    if (!latest || latest.id !== run.id || latest.run_attempt !== run.run_attempt
        || !await green(github, repo, run.head_sha, values, own)) continue;
    const candidate = await inputs(run.head_sha);
    // The Dockerfile itself participates in every projection. A different blob cannot
    // match, even if its historical syntax is outside the current parser contract.
    if (candidate.dockerfileSha !== expected.dockerfileSha) continue;
    if (await candidate.project() !== expectedProjection) continue;
    // Legacy workflow versions did not publish a digest artifact. Never infer it from a mutable tag.
    const artifact = await testedArtifact(github, repo, latest, 'runtime-image', run.head_sha, readArchive, run.head_sha !== sha);
    if (!artifact) continue;
    if (!RUNTIME.test(artifact.runtime)) throw Error('Native runtime artifact identity is invalid');
    return artifact.runtime;
  }
  return null;
}

function newer(a, b) {
  for (let i = 0; i < 3; i++) if (a[i] !== b[i]) return a[i] - b[i];
  return 0;
}

const compare = async (github, repo, before, after) =>
  forward(await github.rest.repos.compareCommitsWithBasehead({ ...repo, basehead: `${before}...${after}` }));

// The release.json a channel commit holds.
async function recordAt(github, repo, ref) {
  const file = await github.rest.repos.getContent({ ...repo, path: 'release.json', ref });
  return JSON.parse(Buffer.from(file.data.content, 'base64').toString('utf8'));
}

// The highest version tag, of line 0.`minor` when it is given, whose commit main contains, or null.
async function version(github, repo, main, minor) {
  const tags = await github.paginate(github.rest.repos.listTags, { ...repo, per_page: 100 });
  const ranked = tags.map((tag) => ({ name: tag.name, sha: tag.commit?.sha, parts: VERSION.exec(tag.name)?.slice(1).map(Number) }))
    .filter((tag) => tag.parts && SHA.test(tag.sha) && (minor === undefined || (tag.parts[0] === 0 && tag.parts[1] === minor)))
    .sort((a, b) => newer(b.parts, a.parts));
  for (const tag of ranked) if (await compare(github, repo, tag.sha, main)) return tag;
  return null;
}

// Whether the release list (deploy/release-list.md) withdraws a tag's version. A list that cannot be read decides
// nothing: the run fails and the channel stays. One not listed yet is not withdrawn: its tag comes before its entry.
async function withdrawn(github, tag) {
  const file = await github.rest.repos.getContent({ owner: 'qOeOp', repo: 'atelier', path: 'releases.json' });
  const { releases } = JSON.parse(Buffer.from(file.data.content, 'base64').toString('utf8'));
  return releases.some((entry) => `v${entry.version}` === tag.name && entry.withdrawn);
}

async function channel(github, repo, branch) {
  let previous = null;
  try {
    previous = await github.rest.git.getRef({ ...repo, ref: `heads/${branch}` });
  } catch (error) { if (error.status !== 404) throw error; }
  if (!previous) return { previous, previousRecord: null };
  const previousRecord = await recordAt(github, repo, previous.data.object.sha);
  if (!SHA.test(previousRecord.revision)) throw Error(`Invalid previous ${branch} eligibility source`);
  if (previousRecord.runtime != null && !RUNTIME.test(previousRecord.runtime)) throw Error(`Invalid previously admitted ${branch} runtime`);
  return { previous, previousRecord };
}

// The last decision main-ready appended about one commit, or null. main-ready only moves forward along main and
// decides about a commit only once its build exists, so its records from that build on are read oldest first until
// one is about a later commit.
async function staged(github, repo, sha, built) {
  const commits = await github.paginate(github.rest.repos.listCommits, { ...repo, sha: STAGING, since: built.created_at, per_page: 100 });
  let last = null;
  for (const commit of commits.reverse()) {
    const record = await recordAt(github, repo, commit.sha);
    if (!SHA.test(record.revision)) throw Error(`Invalid ${STAGING} eligibility source`);
    if (record.revision === sha) last = record;
    else if (!await compare(github, repo, record.revision, sha)) break;
  }
  if (!last?.image) return null;
  if (!IMAGE.test(last.image) || !SERVICE.test(last.service) || !RUNTIME.test(last.runtime)) {
    throw Error(`${STAGING} record of ${sha} is invalid`);
  }
  return { revision: sha, image: last.image, service: last.service, runtime: last.runtime };
}

// The record of one main or release branch commit, or null when that commit built no product image.
async function assess({ github, repo, readArchive, inputs, own }, sha, previousRecord, recordedOnStaging = false) {
  const values = await pushRuns(github, repo, sha);
  const built = values.find((run) => run.name === 'ide-image');
  if (!built) return null; // A documentation-only main commit has no new product image to release.
  const record = { revision: sha, image: null, service: null, runtime: null };
  if (await green(github, repo, sha, values, own)) {
    // A channel record keeps the tested digests it admitted: artifacts expire after 30 days, the records do not.
    if (previousRecord?.revision === sha && previousRecord.image) return previousRecord;
    // A version's commit main-ready admitted from its artifacts while they lasted, however long before the tag.
    const recorded = recordedOnStaging && await staged(github, repo, sha, built);
    if (recorded) return recorded;
    const image = await testedArtifact(github, repo, built, 'web-image', sha, readArchive);
    if (!IMAGE.test(image.image) || !SERVICE.test(image.service)) throw Error('Native service/IDE artifact identity is invalid');
    record.runtime = await matchingRuntime(github, repo, sha, readArchive, inputs, own, built.head_branch);
    if (record.runtime) {
      record.image = image.image; record.service = image.service;
    }
  }
  return record;
}

// Appends the records in order, as one move of the branch; false when a concurrent append won, and the caller re-reads source, checks and channel.
async function append(github, repo, branch, previous, ...records) {
  let tip = previous?.data.object.sha;
  for (const record of records) tip = await commit(github, repo, tip, record);
  try {
    if (previous) await github.rest.git.updateRef({ ...repo, ref: `heads/${branch}`, sha: tip, force: false });
    else await github.rest.git.createRef({ ...repo, ref: `refs/heads/${branch}`, sha: tip });
    return true;
  } catch (error) {
    if (![409, 422].includes(error.status)) throw error;
    return false; // Never force over a concurrent decision.
  }
}

async function commit(github, repo, parent, record) {
  const blob = await github.rest.git.createBlob({ ...repo, content: `${JSON.stringify(record)}\n`, encoding: 'utf-8' });
  const tree = await github.rest.git.createTree({ ...repo, tree: [{ path: 'release.json', mode: '100644', type: 'blob', sha: blob.data.sha }] });
  const made = await github.rest.git.createCommit({ ...repo, message: 'chore(deploy): publish CI eligibility',
    tree: tree.data.sha, parents: parent ? [parent] : [] });
  return made.data.sha;
}

// main-ready: the newest main build, or a late ancestor build that rechecks the channel's newer source.
async function staging(job, subjectSha) {
  const { github, repo, core } = job;
  for (let attempt = 0; attempt < 3; attempt++) {
    const main = await github.rest.git.getRef({ ...repo, ref: 'heads/main' });
    if (!await compare(github, repo, subjectSha, main.data.object.sha)) return;
    let sha = subjectSha;
    const { previous, previousRecord } = await channel(github, repo, STAGING);
    if (previousRecord && !await compare(github, repo, previousRecord.revision, sha)) {
      // A late ancestor build can unblock the newer service without rolling the channel back.
      if (!await compare(github, repo, sha, previousRecord.revision)) return;
      sha = previousRecord.revision;
      if (!await compare(github, repo, sha, main.data.object.sha)) return;
    }
    const record = await assess(job, sha, previousRecord);
    if (!record || (previousRecord && JSON.stringify(previousRecord) === JSON.stringify(record))) return;
    if (await append(github, repo, STAGING, previous, record)) {
      core.info(`${record.image ? 'Admitted' : 'Withheld'} main build ${sha} on ${STAGING}`);
      return;
    }
    if (attempt === 2) throw Error(`${STAGING} kept changing during publication`);
  }
}

// The commit to tag in place of a documentation-only one: the newest main-ready admitted at or before it.
async function admittedBefore(github, repo, sha) {
  const commits = await github.rest.repos.listCommits({ ...repo, sha: STAGING, per_page: 100 });
  for (const commit of commits.data) {
    const record = await recordAt(github, repo, commit.sha);
    if (record.image && SHA.test(record.revision) && await compare(github, repo, record.revision, sha)) return record.revision;
  }
  return `the newest commit ${STAGING} admitted before it (the revision in its release.json)`;
}

// deploy-ready: only the newest version's commit, decided on its own runs and checks whichever event woke the
// publisher. The concurrency group keeps one pending run, so a newer main build's callbacks can replace the release
// workflow's dispatch for the tag; each of them still admits the tag (#4900), and withholds it once it is withdrawn.
async function production(job) {
  const { github, repo, core } = job;
  for (let attempt = 0; attempt < 3; attempt++) {
    const main = await github.rest.git.getRef({ ...repo, ref: 'heads/main' });
    const tag = await version(github, repo, main.data.object.sha);
    if (!tag) return;
    const { previous, previousRecord } = await channel(github, repo, PRODUCTION);
    // No automatic rollback: going back is the host runbook (deploy/remote/README.md, Rolling back).
    if (previousRecord && !await compare(github, repo, previousRecord.revision, tag.sha)) {
      core.info(`${tag.name} (${tag.sha}) is behind ${PRODUCTION} ${previousRecord.revision}; nothing changed`);
      return;
    }
    const record = await withdrawn(github, tag) ? { revision: tag.sha, image: null, service: null, runtime: null }
      : await assess(job, tag.sha, previousRecord, true);
    if (!record) {
      // quality runs on every main push: without it the commit's push runs have not started yet.
      if (!(await pushRuns(github, repo, tag.sha)).some((run) => run.name === 'quality')) {
        core.warning(`${tag.name} (${tag.sha}) has no push runs yet; ${PRODUCTION} unchanged`);
        return;
      }
      throw Error(`${tag.name} (${tag.sha}) built no product image, so ${PRODUCTION} can never admit it. `
        + `Release ${tag.name} on ${await admittedBefore(github, repo, tag.sha)} instead, which carries the same product `
        + '(CHANGELOG.md, A commit that changes only documentation)');
    }
    if (previousRecord && JSON.stringify(previousRecord) === JSON.stringify(record)) return;
    if (await append(github, repo, PRODUCTION, previous, record)) {
      core.info(`${record.image ? 'Admitted' : 'Withheld'} ${tag.name} (${tag.sha}) on ${PRODUCTION}`);
      if (record.image) await deployed(github, repo, tag);
      return;
    }
    if (attempt === 2) throw Error(`${PRODUCTION} kept changing during publication`);
  }
}

async function deployed(github, repo, tag) {
  const deployment = await github.rest.repos.createDeployment({ ...repo, ref: tag.name, environment: 'production',
    auto_merge: false, required_contexts: [], production_environment: true, transient_environment: false,
    description: `${tag.name} ${ADMITTED}` });
  if (!Number.isInteger(deployment.data?.id)) throw Error('GitHub did not create the deployment record');
  await github.rest.repos.createDeploymentStatus({ ...repo, deployment_id: deployment.data.id, state: 'success',
    environment: 'production', description: ADMITTED });
}

// deploy-ready, for hosts that stay on an earlier line (deploy/release.py channel): the newest version of each line that
// has a release branch. The channel's newest record, of a later line, is repeated after it in the same move, so
// the channel's head, all that any other host reads, never goes back.
async function patches(job) {
  const { github, repo, core } = job;
  const branches = (await github.paginate(github.rest.git.listMatchingRefs, { ...repo, ref: 'heads/release/0.', per_page: 100 }))
    .map((branch) => LINE.exec(branch.ref.replace('refs/heads/', ''))?.[1]).filter((minor) => minor !== undefined).map(Number);
  for (const minor of branches) {
    for (let attempt = 0; ; attempt++) {
      const main = (await github.rest.git.getRef({ ...repo, ref: 'heads/main' })).data.object.sha;
      const newest = await version(github, repo, main), tag = await version(github, repo, main, minor);
      const { previous, previousRecord } = await channel(github, repo, PRODUCTION);
      // `production` decides the newest version, and first: until the channel names a later line, this one waits.
      if (!tag || !previousRecord || tag.name === newest.name || await compare(github, repo, previousRecord.revision, tag.sha)) break;
      const gone = await withdrawn(github, tag), last = await recorded(github, repo, tag.sha);
      // An admitted version the channel's newest contains is settled: only its withdrawal is new.
      if (!gone && last?.image && await compare(github, repo, tag.sha, previousRecord.revision)) break;
      const record = gone ? { revision: tag.sha, image: null, service: null, runtime: null } : await assess(job, tag.sha, last);
      if (!record || JSON.stringify(record) === JSON.stringify(last)) break;
      if (await append(github, repo, PRODUCTION, previous, record, previousRecord)) {
        core.info(`${record.image ? 'Admitted' : 'Withheld'} ${tag.name} (${tag.sha}) on ${PRODUCTION}, for hosts of its line`);
        if (record.image) await deployed(github, repo, tag);
        break;
      }
      if (attempt === 2) throw Error(`${PRODUCTION} kept changing during publication`);
    }
  }
}

// deploy-ready's last record of commit `sha`, or null. One query reads 100 records.
async function recorded(github, repo, sha) {
  for (let after = null; ;) {
    const { repository } = await github.graphql(`query ($owner: String!, $repo: String!, $ref: String!, $after: String) {
      repository(owner: $owner, name: $repo) { ref(qualifiedName: $ref) { target { ... on Commit {
        history(first: 100, after: $after) { pageInfo { hasNextPage endCursor }
          nodes { file(path: "release.json") { object { ... on Blob { text } } } } } } } } } }`,
    { ...repo, ref: `refs/heads/${PRODUCTION}`, after });
    const { nodes, pageInfo } = repository.ref.target.history;
    for (const node of nodes) {
      const record = JSON.parse(node.file.object.text);
      if (record.revision === sha) return record;
    }
    if (!pageInfo.hasNextPage) return null;
    after = pageInfo.endCursor;
  }
}

// The decision main-ready would make about one main or release branch commit (release.cjs, once its push runs have ended), leaving out
// the deciding release run's own check suite `own`.
const decide = ({ github, repo, readArchive = archive, own }, sha) =>
  assess({ github, repo, readArchive, inputs: runtimeInputs(github, repo), own }, sha, null);

module.exports = async function publish({ github, context, core, readArchive = archive }) {
  const repo = context.repo;
  if (`${repo.owner}/${repo.repo}`.toLowerCase() !== 'qoeop/trade') throw Error('Unexpected publishing repository');
  let subject = context.payload.workflow_run;
  if (subject) {
    // Only a push run on main stages its commit. Any other callback still decides deploy-ready, which reads only main,
    // the tags and the channel: it may have replaced the release workflow's dispatch in the one pending slot (#4900).
    if (subject.event !== 'push' || subject.head_branch !== 'main'
        || subject.head_repository?.full_name?.toLowerCase() !== 'qoeop/trade') subject = null;
  } else {
    // A tag push, a schedule or a dispatch reconciles both channels from their newest sources.
    const found = await github.rest.actions.listWorkflowRuns({ ...repo, workflow_id: 'ide-image.yml', branch: 'main',
      event: 'push', per_page: 1 });
    subject = found.data.workflow_runs[0];
  }
  if (subject && !SHA.test(subject.head_sha)) throw Error('Invalid main source identity');
  const job = { github, repo, core, readArchive, inputs: runtimeInputs(github, repo) };
  // One channel's failure does not keep the other from its decision; the run still fails.
  const errors = [];
  if (subject) await staging(job, subject.head_sha).catch((error) => errors.push(error));
  await production(job).catch((error) => errors.push(error));
  await patches(job).catch((error) => errors.push(error));
  if (errors.length) throw errors[0];
};
Object.assign(module.exports, { assess: decide, pushRuns, compare, recordAt, SHA, VERSION, LINE, STAGING, PRODUCTION });
