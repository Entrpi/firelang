// Trusted maintainer entry point. Untrusted bytes are compared to seven possible
// recipes and never enter the trial, an interpreter, or a compiler command line.
import { spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { closeSync, constants, fstatSync, mkdirSync, mkdtempSync, openSync, readFileSync,
  readdirSync, readSync, rmSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = dirname(dirname(fileURLToPath(import.meta.url)));
const sha = data => createHash('sha256').update(data).digest('hex');
// Changing any compiler, generator, sandbox, test or bootstrap input requires
// a new review. Do not derive this trust anchor from a submitted proposal.
const inputs = 'f47509b9b99df46079a56676221bf7cbd1c5c9d307c018160da8f512eb743095';
const target = 'macos-arm64';
const recipe = mask => Buffer.from(JSON.stringify({ format: 1, target, rule: 'select-leaf', inputs, mask }) + '\n');

function requirePass(ok, message) {
  if (!ok) throw new Error(message);
}

function readRecipe(path) {
  const fd = openSync(path, constants.O_RDONLY | constants.O_NOFOLLOW | constants.O_NONBLOCK);
  try {
    const info = fstatSync(fd);
    const limit = recipe(1).length;
    requirePass(info.isFile() && info.size === limit, 'expected a regular, fixed-size proposal');
    const buf = Buffer.alloc(limit + 1);
    const n = readSync(fd, buf, 0, buf.length, 0);
    for (let mask = 1; mask <= 7; mask++) {
      if (n === limit && recipe(mask).equals(buf.subarray(0, n))) return mask;
    }
    throw new Error('invalid or stale proposal');
  } finally { closeSync(fd); }
}

function snapshot(dir) {
  const files = readdirSync(join(root, 'bootstrap')).filter(n => n.endsWith('.fire')).map(n => `bootstrap/${n}`);
  files.push('bootstrap/build.sh', 'bootstrap/link.sh', 'bootstrap/seed.c', 'bootstrap/console.tbd',
    'bootstrap/build-cache.sh', 'film/compiler_trial.py', 'film/evolution_trial.py', 'film/compiler_select.patch',
    'film/before_eight.fire', 'film/stamps.fire', 'tools/evolution.sb');
  for (const sub of ['bootstrap', 'film', 'tmp']) mkdirSync(join(dir, sub));
  const manifest = files.sort().map(name => {
    const bytes = readFileSync(join(root, name));
    writeFileSync(join(dir, name === 'tools/evolution.sb' ? 'native.sb' : name), bytes, { flag: 'wx' });
    return `${sha(bytes)}  ${name}\n`;
  }).join('');
  requirePass(sha(manifest) === inputs, 'trial inputs changed; review before updating the trusted digest');
}

function run(file, args, options) {
  const result = spawnSync(file, args, { encoding: 'utf8', timeout: 30000, maxBuffer: 1 << 20, ...options });
  if (result.error) throw result.error;
  if (result.status !== 0) throw new Error(`${file} failed (${result.signal || result.status}): ${result.stderr.slice(-800)}`);
  return result.stdout;
}

function reproduce() {
  requirePass(process.platform === 'darwin' && process.arch === 'arm64', 'requires native Apple Silicon macOS');
  const dir = mkdtempSync('/private/tmp/fire-evolution.');
  try {
    snapshot(dir);
    // Only the trusted bootstrap and fixed host tools run unsandboxed. Rebuild
    // from the C seed, never an executable or cache from the project.
    const opts = { cwd: dir, timeout: 120000, env: { PATH: '/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin',
      HOME: dir, TMPDIR: join(dir, 'tmp'), LC_ALL: 'C', FIRE_CACHE: '0', FIRE_TRIAL_SANDBOX: '1' } };
    run('/bin/sh', ['bootstrap/build.sh', '--seed'], opts);
    run('/usr/bin/python3', ['-ISB', '-c',
      `import sys; sys.path.insert(0, 'film'); import evolution_trial; evolution_trial.run()`], opts);
    const report = JSON.parse(readFileSync(join(dir, '.fire-build/compiler-generations.json')));
    const { builds, winner, generations } = report;
    requirePass(report.target === target && report.cases_per_compiler === 352 &&
      generations.length > 1 && generations.at(-1).winner.mask === winner.mask &&
      generations.slice(1).every(g => g.candidates.length === 3 &&
        g.candidates.every(c => !c.disqualified && builds[c.mask]?.mask === c.mask)) &&
      Object.values(builds).every(b => b.passed === 352 && b.deadline_rejected === true && b.self_rebuild_identical === true),
      'incomplete validation; no submission');
    const best = builds[winner.mask];
    requirePass(Number.isInteger(winner.mask) && winner.mask >= 1 && winner.mask <= 7 &&
      best.total < builds[0].total && best.route <= builds[0].route && best.stamps <= builds[0].stamps,
      'no strictly smaller, regression-free policy');
    console.error(`${Object.keys(builds).length} compilers, 352 cases each; ${builds[0].total} -> ${best.total} static instructions`);
    return winner.mask;
  } finally { rmSync(dir, { recursive: true, force: true }); }
}

// No repository, ref, patch, or upload path can be supplied by a proposal.
// Construct a single-file addition on GitHub, never push the local worktree.
function submit(data) {
  const repository = 1497229557;
  function api(path, body) {
    const args = ['api', '--hostname', 'github.com', `/repositories/${repository}${path}`];
    if (body) args.push('--method', 'POST', '--input', '-');
    return JSON.parse(run('gh', args, { cwd: root, input: JSON.stringify(body) }));
  }
  const repo = api('');
  requirePass(repo.id === repository && repo.owner.id === 54503978 && repo.private === true &&
    repo.visibility === 'private' && repo.default_branch === 'main' && !repo.archived,
    'refusing to submit outside the private Fire repository');
  const git = (...args) => run('/usr/bin/git', ['--no-replace-objects', ...args], { cwd: root }).trim();
  const base = api('/git/ref/heads/main').object.sha;
  requirePass(git('rev-parse', 'HEAD') === base, 'submit from the current main commit');
  git('diff', '--quiet', base, '--', 'fire', 'firec', 'tools/evolution.mjs', 'tools/evolution.sb',
    'bootstrap', 'film/compiler_trial.py', 'film/evolution_trial.py', 'film/compiler_select.patch',
    'film/before_eight.fire', 'film/stamps.fire');
  const id = sha(data);
  const branch = `evolution/select-leaf-${id.slice(0, 16)}`;
  const path = `proposals/${id}.json`;
  const head = encodeURIComponent(`${repo.owner.login}:${branch}`);
  requirePass(!git('ls-tree', base, '--', path) &&
    api(`/pulls?state=all&head=${head}`).length === 0 &&
    api(`/git/matching-refs/heads/${branch}`).length === 0,
    `proposal already recorded or pending; inspect ${branch}`);

  const tree = api('/git/trees', { base_tree: git('rev-parse', `${base}^{tree}`),
    tree: [{ path, mode: '100644', type: 'blob', content: data.toString('ascii') }] });
  const commit = api('/git/commits', { message: 'Propose checked ARM64 select-leaf policy',
    tree: tree.sha, parents: [base] });
  // Create only. Never update an existing branch, even after a partial failure.
  api('/git/refs', { ref: `refs/heads/${branch}`, sha: commit.sha });
  console.error(`Created ${branch} at ${commit.sha}`);
  const pr = api('/pulls', { title: `Review ARM64 select-leaf policy ${id.slice(0, 16)}`,
    head: branch, base: 'main', draft: true,
    body: 'Data only. Verify the single added JSON file with `./fire evolve verify FILE` from the trusted base checkout. Merging does not activate the policy.' });
  requirePass(pr.draft === true && pr.head.sha === commit.sha && pr.base.sha === base,
    'review refs changed; inspect the draft before proceeding');
  console.log(pr.html_url);
}

function main(args) {
  const [action, arg] = args;
  const verify = action === 'verify' && args.length === 2;
  const push = action === 'propose' && arg === '--push';
  requirePass(verify || (action === 'propose' && (args.length === 1 || (push && args.length === 2))),
    'usage: fire evolve propose [--push] | verify FILE');
  const expected = verify ? readRecipe(arg) : null;
  const mask = reproduce();
  requirePass(!verify || mask === expected, 'the submitted mask did not win locally');
  const data = recipe(mask);
  if (push) submit(data);
  else process.stdout.write(data);
}

try { main(process.argv.slice(2)); }
catch (err) { console.error(`fire evolve: ${err.message}`); process.exitCode = 1; }
