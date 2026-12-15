"""Offline protocol tests. Real compiler scores come from tools/climb_trial.py."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'tools'))
import climb

SCORES = {n: dict(route=4 if n & 2 else 17, stamps=5 if n & 4 else 17, passed=352)
          for n in range(8)}
for row in SCORES.values():
    row['total'] = row['route'] + row['stamps']


class Protocol(unittest.TestCase):
    def test_two_searches(self):
        first = climb.advance((), SCORES)
        self.assertEqual(first['steps'], [2])
        second = climb.advance(climb.decode(climb.encode(first['steps'])), SCORES)
        self.assertEqual(second['steps'], [2, 6])
        self.assertEqual(second['totals'], [34, 21, 9])
        self.assertEqual(climb.advance((2, 6), SCORES)['status'], 'no improvement')

    def test_partition(self):
        self.assertEqual(climb.advance((), SCORES, (4,))['steps'], [4])
        self.assertEqual(climb.advance((4,), SCORES)['steps'], [4, 6])
        self.assertEqual(climb.advance((), SCORES, (1,))['status'], 'no improvement')

    def test_each_generation_must_improve(self):
        for chain in [(1,), (1, 3), (2, 3), (2, 6, 4), (4, 6, 7)]:
            with self.subTest(chain=chain), self.assertRaises(ValueError):
                climb.verify(climb.decode(climb.encode(chain)), SCORES)
        regression = dict(total=20, route=18, stamps=2, passed=352)
        self.assertFalse(climb.better(regression, SCORES[0]))

    def test_invalid_paths(self):
        for steps in [[], [0], [6], [2, 4], [2, 2], [2, 6, 2], [-1], [8], ['2'], [True], [2.0]]:
            with self.subTest(steps=steps), self.assertRaises(ValueError):
                climb.decode(climb.encode(steps))

    def test_canonical(self):
        recipe = climb.encode([2])
        for data in [recipe.rstrip(), recipe+b'\n', recipe.replace(b'"v":1', b'"v":1,"v":1'),
                     recipe.replace(climb.INPUTS.encode(),b'1'*64), recipe.replace(b'"v":',b'"score":0,"v":'),
                     b'x'*257, b'\0', b'\xff']:
            with self.assertRaises(ValueError):
                climb.decode(data)

    def test_no_links(self):
        with tempfile.TemporaryDirectory() as tmp:
            data, link = Path(tmp)/'data', Path(tmp)/'link'
            data.write_bytes(climb.encode([2, 6]))
            self.assertEqual(climb.read_file(data), (2, 6))
            link.symlink_to(data)
            with self.assertRaises(OSError):
                climb.read_file(link)

    def test_verify_before_publish(self):
        pr = dict(pr=55, head='d'*40, state='open')
        with patch.object(climb.hub, 'identity'), patch.object(climb, 'measure', return_value=SCORES), \
                patch.object(climb.hub, 'submit') as submit, patch.object(climb.hub, 'fetch') as fetch:
            args = climb.parse(['step','--from','55','--push'])
            fetch.return_value = climb.encode([1]), pr
            with self.assertRaises(ValueError):
                climb.run(args)
            fetch.return_value = climb.encode([2, 6]), pr
            self.assertEqual(climb.run(args)['status'], 'no improvement')
            fetch.side_effect = [(climb.encode([2]), pr), (climb.encode([4]), pr)]
            with self.assertRaises(ValueError):
                climb.run(args)
            submit.assert_not_called()

    def test_local_board(self):
        with patch.object(climb.hub, 'identity'), patch.object(climb, 'measure', return_value=SCORES), \
                patch.object(climb.hub, 'discover', return_value=[5, 6, 7]), \
                patch.object(climb.hub, 'fetch', side_effect=[
                    (climb.encode(path), dict(pr=i, state='open')) for i,path in
                    [(5,[1]), (6,[4]), (7,[2])]]):
            result, _ = climb.board()
            self.assertEqual([r['pr'] for r in result['verified']], [7, 6])
            self.assertEqual(result['rejected'][0]['pr'], 5)


if __name__ == '__main__':
    unittest.main()
