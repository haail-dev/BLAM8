'use strict';

const { WORKFLOWS } = require('./pr_review.cjs');
const sha = /^[0-9a-f]{40}$/;

// Read only GitHub metadata. Never download or execute a PR artifact on main.
async function verifiedMerge({ github, context, tree }) {
  const { eventName, ref, sha: after, payload, repo } = context;
  if (eventName !== 'push' || ref !== 'refs/heads/main' || payload.forced !== false ||
      payload.created !== false || payload.deleted !== false || payload.after !== after ||
      !Number.isSafeInteger(payload.repository.id) ||
      ![tree, after, payload.before].every(value => sha.test(value))) return null;

  const { data: prs } = await github.rest.repos.listPullRequestsAssociatedWithCommit({
    ...repo, commit_sha: after, per_page: 2,
  });
  if (prs.length !== 1) return null;
  const pr = prs[0];
  if (!Number.isSafeInteger(pr.number) || !pr.merged_at || pr.merge_commit_sha !== after || pr.base.ref !== 'main' ||
      pr.base.sha !== payload.before || pr.head.repo?.id !== payload.repository.id ||
      pr.base.repo.id !== payload.repository.id || !sha.test(pr.head.sha)) return null;

  const spec = WORKFLOWS.find(w => w.path === '.github/workflows/offline-tests.yml');
  const runs = await github.paginate(github.rest.actions.listWorkflowRuns, {
    ...repo, workflow_id: 'offline-tests.yml', event: 'pull_request', head_sha: pr.head.sha, per_page: 100,
  });
  // GitHub can clear run.pull_requests when a PR closes. Choose the latest run
  // for the head before checking its recorded PR number and test merge below.
  const [run] = runs.sort((a, b) => b.id - a.id);
  if (!run || run.event !== 'pull_request' || run.path !== spec.path ||
      run.head_sha !== pr.head.sha || run.head_repository?.id !== payload.repository.id ||
      run.status !== 'completed' || run.conclusion !== 'success') return null;
  if (run.pull_requests?.length && (run.pull_requests.length !== 1 ||
      run.pull_requests[0].number !== pr.number || run.pull_requests[0].base.sha !== payload.before ||
      run.pull_requests[0].base.ref !== 'main')) return null;
  const jobs = await github.paginate(github.rest.actions.listJobsForWorkflowRun, {
    ...repo, run_id: run.id, filter: 'latest', per_page: 100,
  });
  const matching = jobs.filter(j => j.name === spec.job && j.run_id === run.id);
  if (matching.length !== 1) return null;
  const [job] = matching;
  if (job.status !== 'completed' || job.conclusion !== 'success') return null;
  const passed = job.steps.filter(s => s.status === 'completed' && s.conclusion === 'success');
  const required = ['Product evidence, content and affected-surface coverage', 'Always run the agnostic guard',
    'Database tests must execute without skips', 'Build production styles for native layout tests', 'Full offline suite'];
  if (!required.every(name => passed.some(s => s.name === name))) return null;

  // The pull_request checkout is GitHub's test merge, not the feature branch.
  // Its commit ID can differ from a squash merge even with identical contents.
  const markers = passed.filter(s => s.name.startsWith('Tested merge '));
  if (markers.length !== 1) return null;
  const receipt = /^Tested merge ([0-9a-f]{40}) for PR ([0-9]+)$/.exec(markers[0].name);
  if (!receipt || receipt[2] !== String(pr.number)) return null;
  const tested = receipt[1];
  const { data: commit } = await github.rest.git.getCommit({ ...repo, commit_sha: tested });
  if (commit.sha !== tested || commit.parents.length !== 2 ||
      commit.parents[0].sha !== payload.before || commit.parents[1].sha !== pr.head.sha ||
      commit.tree.sha !== tree) return null;
  return { number: pr.number, run: run.id };
}

async function verify({ github, context, core, tree }) {
  try {
    const proof = await verifiedMerge({ github, context, tree });
    if (proof) {
      core.info(`Reusing PR #${proof.number}, run ${proof.run}, tested tree ${tree}.`);
      core.setOutput('reuse', 'true');
      return;
    }
  } catch (error) {
    core.warning(`Could not verify the PR result (${error.status || 'unavailable'}).`);
  }
  core.info('No matching successful PR result. Running all offline checks.');
}

module.exports = { verify };
