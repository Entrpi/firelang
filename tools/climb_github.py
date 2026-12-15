"""Transport for Fire Climbs. Read Git objects as data, never check out a PR."""
import base64
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
REPO = 'justrach/firelang'
REPO_ID = 1497229557
PREFIX = 'codex/climb-'
MAX_BYTES = 256


def require(ok, message):
    if not ok:
        raise ValueError(message)


def oid(s):
    require(isinstance(s, str) and re.fullmatch('[a-f0-9]{40}', s), 'invalid Git object ID')
    return s


def api(path, data=None):
    args = ['gh', 'api', '--hostname', 'github.com', '/repos/'+path]
    if data is not None:
        args += ['--method', 'POST', '--input', '-']
    r = subprocess.run(args, cwd=ROOT, input=json.dumps(data).encode() if data else b'',
                       capture_output=True, timeout=60)
    if r.returncode:
        raise RuntimeError(f'GitHub API failed on {path}: {r.stderr.decode(errors="replace")[:300]}')
    return json.loads(r.stdout)


def identity():
    repo = api(REPO)
    require(repo['id'] == REPO_ID and repo['owner']['id'] == 54503978 and
            repo['private'] is True and repo['visibility'] == 'private' and
            repo['default_branch'] == 'main' and not repo['archived'], 'unexpected Fire repository')
    return repo


def directory(tree):
    if tree is None:
        return {}
    result = api(f'{REPO}/git/trees/{oid(tree)}')
    require(result['truncated'] is False and result['sha'] == tree, 'cannot inspect complete Git tree')
    entries = {e['path']: (e['mode'], e['type'], oid(e['sha']), e.get('size'))
               for e in result['tree']}
    require(len(entries) == len(result['tree']), 'ambiguous Git tree')
    return entries


def single_addition(base, head):
    """Check *every* sibling, mode and object. A diff file list can be truncated."""
    old, new = directory(base), directory(head)
    before, after = old.pop('climbs', None), new.pop('climbs', None)
    require(old == new and after and after[:2] == ('040000', 'tree') and
            (not before or before[:2] == ('040000', 'tree')), 'only a climbs/ addition is allowed')
    prior = directory(before[2] if before else None)
    proposed = directory(after[2])
    added = proposed.keys() - prior.keys()
    require(len(added) == 1, 'expected one new recipe')
    name, = added
    mode, kind, blob, size = proposed.pop(name)
    require(prior == proposed and mode == '100644' and kind == 'blob' and
            isinstance(size, int) and 0 < size <= MAX_BYTES and re.fullmatch('[0-9a-f]{64}[.]json', name),
            'expected one small regular JSON addition and no other changes')
    result = api(f'{REPO}/git/blobs/{blob}')
    require(result['size'] == size and result['encoding'] == 'base64', 'invalid recipe blob')
    data = base64.b64decode(result['content'].replace('\n',''), validate=True)
    require(len(data) == size and name == sha256(data).hexdigest()+'.json', 'recipe hash mismatch')
    return data


def fetch(number, expected_head=None, expected_base=None):
    pr = api(f'{REPO}/pulls/{int(number)}')
    require(pr['base']['repo']['id'] == REPO_ID and pr['base']['ref'] == 'main' and
            pr['number'] == number and pr['commits'] == 1 and pr['changed_files'] == 1,
            'expected a single commit on Fire main with one change')
    head, base = oid(pr['head']['sha']), oid(pr['base']['sha'])
    require((expected_head is None or head == expected_head) and
            (expected_base is None or base == expected_base), 'pull request changed during review')
    commit = api(f'{REPO}/git/commits/{head}')
    require(len(commit['parents']) == 1 and commit['sha'] == head, 'expected one parent')
    parent = oid(commit['parents'][0]['sha'])
    # Main can advance while a recipe is waiting for review.
    if parent != base:
        history = api(f'{REPO}/compare/{parent}...{base}?per_page=1')
        require(history['merge_base_commit']['sha'] == parent, 'parent is outside main history')
    original = api(f'{REPO}/git/commits/{parent}')
    data = single_addition(original['tree']['sha'], commit['tree']['sha'])
    return data, dict(pr=number, head=head, base=parent, url=pr['html_url'],
                      state='merged' if pr.get('merged') else pr['state'])


def discover():
    """Bound the network work per invocation. Explicit PR numbers also work."""
    seen = set()
    for page in range(1, 4):
        pulls = api(f'{REPO}/pulls?base=main&state=all&sort=updated&direction=desc&per_page=50&page={page}')
        for p in pulls:
            if (p['state'] == 'open' or p['merged_at']) and p['head']['ref'].startswith(PREFIX):
                if p['number'] not in seen:
                    seen.add(p['number'])
                    yield p['number']
                    if len(seen) == 20:
                        return
        if len(pulls) < 50:
            return


def current():
    git = ['/usr/bin/git', '--no-replace-objects']
    head = oid(subprocess.check_output(git+['rev-parse', 'HEAD'], cwd=ROOT, text=True).strip())
    require(api(f'{REPO}/git/ref/heads/main')['object']['sha'] == head,
            'publish from the current trusted main revision')
    subprocess.run(git+['diff', '--quiet', head, '--', 'tools/climb.py', 'tools/climb_github.py',
                         'tools/climb_trial.py'], check=True, cwd=ROOT)
    return head


def submit(data, parent_pr=None, fork=None):
    """Create a data-only draft. Never update a branch, merge or upload source."""
    repo = identity()
    target = REPO
    if fork:
        require(re.fullmatch('[a-zA-Z0-9-]{1,39}', fork), 'expected an existing private fork owner')
        target = f'{fork}/firelang'
        repo = api(target)
        require(repo.get('fork') and repo['source']['id'] == REPO_ID and repo['private'] is True and
                repo['visibility'] == 'private' and repo['full_name'].lower() == target.lower(),
                'expected a private fork of Fire')
    require(repo['permissions']['push'] and not repo['archived'], 'no write access to selected repository')
    base = current()
    digest = sha256(data).hexdigest()
    branch = PREFIX + digest[:24]
    path = 'climbs/'+digest+'.json'
    require(not api(f'{target}/git/matching-refs/heads/{branch}'), f'branch exists: {branch}')
    tree = api(f'{REPO}/git/commits/{base}')['tree']['sha']
    existing = directory(tree).get('climbs')
    if existing:
        require(existing[:2] == ('040000','tree') and digest+'.json' not in directory(existing[2]),
                'expected a new recipe under climbs/')
    change = dict(path=path, mode='100644', type='blob', content=data.decode('ascii'))
    new = api(f'{target}/git/trees', dict(base_tree=tree, tree=[change]))
    require(new['sha'] != tree, 'recipe already on main')
    commit = api(f'{target}/git/commits', dict(tree=new['sha'], parents=[base],
                 message='Share a Fire Climb recipe for independent replay'))
    head = oid(commit['sha'])
    ref = api(f'{target}/git/refs', dict(ref='refs/heads/'+branch, sha=head))
    require(ref['object']['sha'] == head, 'unexpected proposal ref')
    source = f'Continues #{parent_pr}.' if parent_pr else 'Starts from the unmodified compiler.'
    body = (source+' This data-only proposal includes every step from the seed. '
            'Run the Fire Climb verifier from trusted main. No automatic installation or merge.')
    pr = api(REPO+'/pulls', dict(head=repo['owner']['login']+':'+branch, base='main', draft=True,
             title='Fire Climb · ARM64 recipe '+digest[:12], body=body))
    require(pr['draft'] and pr['head']['sha'] == head and pr['base']['sha'] == base,
            'draft refs changed; inspect the new pull request before review')
    return dict(pr=pr['number'], url=pr['html_url'], head=head, base=base, state='open')
