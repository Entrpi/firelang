"""Offline GitHub transport checks. Run /usr/bin/python3 -ISB bench/test_climb_github.py."""
import base64
from hashlib import sha1, sha256
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import climb_github as gh

DATA = b'{"steps":[2]}\n'
NAME = sha256(DATA).hexdigest() + '.json'
BLOB = sha1(b'blob %d\0' % len(DATA) + DATA).hexdigest()
BASE, HEAD, TIP, OLD, NEW, PREV, NEXT = (i * 40 for i in 'abcdef0')
REPO = 'justrach/firelang'
REPO_ID = 1497229557


def tree(oid, entries):
    return dict(sha=oid, truncated=False, tree=entries)


def entry(name, oid, directory=False):
    if directory:
        return dict(path=name, type='tree', mode='040000', sha=oid)
    return dict(path=name, type='blob', mode='100644', sha=oid, size=len(DATA))


class Transport(unittest.TestCase):
    def setUp(self):
        self.pr = dict(number=7, commits=1, changed_files=1, state='open', draft=True,
                       head=dict(sha=HEAD), base=dict(sha=BASE, ref='main', repo=dict(id=REPO_ID)),
                       html_url=f'https://github.com/{REPO}/pull/7')
        self.commit = dict(sha=HEAD, parents=[dict(sha=BASE)], tree=dict(sha=NEW))
        self.addition = entry(NAME, BLOB)
        self.root = [entry('fire', TIP), entry('climbs', NEXT, True)]
        self.child = [entry('old.json', OLD), self.addition]
        self.repo = dict(id=REPO_ID, owner=dict(id=54503978, login='justrach'), private=True,
                         visibility='private', default_branch='main', archived=False,
                         permissions=dict(push=True))
        self.refs = []
        self.routes = {
            REPO: self.repo,
            f'{REPO}/pulls/7': self.pr,
            f'{REPO}/git/commits/{HEAD}': self.commit,
            f'{REPO}/git/commits/{BASE}': dict(sha=BASE, tree=dict(sha=OLD)),
            f'{REPO}/git/trees/{OLD}': tree(OLD, [entry('fire', TIP), entry('climbs', PREV, True)]),
            f'{REPO}/git/trees/{NEW}': tree(NEW, self.root),
            f'{REPO}/git/trees/{PREV}': tree(PREV, [entry('old.json', OLD)]),
            f'{REPO}/git/trees/{NEXT}': tree(NEXT, self.child),
            f'{REPO}/git/blobs/{BLOB}': dict(size=len(DATA), encoding='base64', sha=BLOB,
                                              content=base64.encodebytes(DATA).decode()),
            f'{REPO}/git/matching-refs/heads/{gh.PREFIX}{NAME[:24]}': self.refs,
            f'{REPO}/git/trees': dict(sha=NEW),
            f'{REPO}/git/commits': self.commit,
            f'{REPO}/git/refs': dict(object=dict(sha=HEAD)),
            f'{REPO}/pulls': self.pr,
        }
        self.writes = []
        for key, replacement in [('api', self.request), ('current', lambda: BASE)]:
            mock = patch.object(gh, key, replacement)
            mock.start()
            self.addCleanup(mock.stop)

    def request(self, path, data=None):
        if data is not None:
            self.writes.append((path, data))
        return self.routes[path]

    def test_valid_before_and_after_main_advances(self):
        for tip in (BASE, TIP):
            self.pr['base']['sha'] = tip
            self.routes[f'{REPO}/compare/{BASE}...{TIP}?per_page=1'] = dict(merge_base_commit=dict(sha=BASE))
            data, result = gh.fetch(7, HEAD, tip)
            self.assertEqual(data, DATA)
            self.assertEqual((result['head'], result['base']), (HEAD, BASE))
        self.assertFalse(self.writes)

    def test_stale_event_and_unrelated_history(self):
        for head, base in [(TIP, BASE), (HEAD, TIP)]:
            with self.assertRaises(ValueError):
                gh.fetch(7, head, base)
        self.pr['base']['sha'] = TIP
        self.routes[f'{REPO}/compare/{BASE}...{TIP}?per_page=1'] = dict(merge_base_commit=dict(sha=OLD))
        with self.assertRaises(ValueError):
            gh.fetch(7)

    def test_extra_parent(self):
        self.commit['parents'].append(dict(sha=TIP))
        with self.assertRaises(ValueError):
            gh.fetch(7)

    def test_tree_integrity(self):
        # The PR summary alone still says one changed file in each example.
        for obj, edit in [
            (self.root[0], dict(sha=BASE)), (self.root[1], dict(mode='120000')),
            (self.child[0], dict(mode='100755')), (self.addition, dict(mode='120000')),
            (self.addition, dict(mode='100755')), (self.addition, dict(type='commit')),
            (self.addition, dict(size=gh.MAX_BYTES+1)), (self.addition, dict(path='test.py')),
            (self.addition, dict(path='0'*64+'.json')),
            (self.routes[f'{REPO}/git/trees/{NEXT}'], dict(truncated=True)),
        ]:
            with self.subTest(edit=edit, obj=obj), patch.dict(obj, edit), self.assertRaises(ValueError):
                gh.fetch(7)

    def test_other_additions_and_duplicates(self):
        for entries in (self.root, self.child):
            for extra in (entry('other', OLD), entries[0]):
                entries.append(extra)
                with self.assertRaises(ValueError):
                    gh.single_addition(OLD, NEW)
                entries.pop()

    def test_tampered_recipe(self):
        self.routes[f'{REPO}/git/blobs/{BLOB}']['content'] = base64.b64encode(DATA.replace(b'2', b'4')).decode()
        with self.assertRaises(ValueError):
            gh.fetch(7)

    def test_fake_fork(self):
        for edit in [dict(source=dict(id=1)), dict(private=False), dict(full_name='other/firelang')]:
            repo = dict(self.repo, fork=True, source=dict(id=REPO_ID), full_name='guest/firelang')
            repo.update(edit)
            self.routes['guest/firelang'] = repo
            with self.assertRaises(ValueError):
                gh.submit(DATA, fork='guest')
        self.assertFalse(self.writes)

    def test_ref_collision_never_overwrites(self):
        self.refs.append(dict(ref='refs/heads/'+gh.PREFIX+NAME[:24]))
        with self.assertRaises(ValueError):
            gh.submit(DATA)
        self.assertFalse(self.writes)

    def test_existing_path_or_non_directory_blocks_creation(self):
        self.routes[f'{REPO}/git/trees/{PREV}']['tree'].append(entry(NAME, OLD))
        with self.assertRaises(ValueError):
            gh.submit(DATA)
        self.routes[f'{REPO}/git/trees/{OLD}']['tree'][1] = entry('climbs', PREV)
        with self.assertRaises(ValueError):
            gh.submit(DATA)
        self.assertFalse(self.writes)

    def test_first_recipe(self):
        self.routes[f'{REPO}/git/trees/{OLD}']['tree'].pop()
        self.child.pop(0)
        self.assertEqual(gh.fetch(7)[0], DATA)
        self.assertEqual(gh.submit(DATA)['pr'], 7)

    def test_approved_private_fork(self):
        self.routes['guest/firelang'] = dict(self.repo, fork=True, source=dict(id=REPO_ID),
                                              full_name='guest/firelang', owner=dict(login='guest'))
        for key, value in list(self.routes.items()):
            if key.startswith(REPO+'/git/'):
                self.routes[key.replace(REPO, 'guest/firelang')] = value
        gh.submit(DATA, fork='guest')
        self.assertEqual([p for p, _ in self.writes],
                         [f'guest/firelang/git/{verb}' for verb in ('trees', 'commits', 'refs')]
                         + [f'{REPO}/pulls'])
        self.assertEqual(self.writes[-1][1]['head'], 'guest:'+gh.PREFIX+NAME[:24])

    def test_data_only_draft(self):
        self.assertEqual(gh.submit(DATA, parent_pr=2)['pr'], 7)
        self.assertEqual([p for p, _ in self.writes],
                         [f'{REPO}/{path}' for path in ('git/trees', 'git/commits', 'git/refs', 'pulls')])
        change, commit, ref, pr = [data for _, data in self.writes]
        self.assertEqual(change, dict(base_tree=OLD, tree=[dict(path='climbs/'+NAME, mode='100644',
                                                              type='blob', content=DATA.decode())]))
        self.assertEqual(commit['parents'], [BASE])
        self.assertEqual(commit['tree'], NEW)
        self.assertEqual(ref, dict(ref='refs/heads/'+gh.PREFIX+NAME[:24], sha=HEAD))
        self.assertTrue(pr['draft'])
        self.assertEqual(pr['base'], 'main')


if __name__ == '__main__':
    unittest.main()
