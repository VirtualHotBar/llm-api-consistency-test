import unittest

from behavior_cases import cases


class BehaviorCasesTest(unittest.TestCase):
    def test_batch_order_and_fresh_results(self):
        batch = cases()
        groups = [f"F{i:02d}" for i in range(1, 9)]
        self.assertEqual([row["group"] for row in batch], groups * 2)
        self.assertEqual([row["id"] for row in batch], [g + v for v in "ab" for g in groups])
        self.assertEqual(batch, cases())
        batch[0].clear()
        self.assertEqual(cases()[0]["id"], "F01a")

    def test_semantic_mapping(self):
        letters = "ABCDEFGH"
        batch = cases()
        for first, second in zip(batch[:8], batch[8:]):
            with self.subTest(group=first["group"]):
                self.assertEqual(first["labels"], letters)
                original = first["prompt"].splitlines()
                for row in (first, second):
                    self.assertEqual(set(row), {"id", "group", "prompt", "labels"})
                    self.assertCountEqual(row["labels"], letters)
                    lines = row["prompt"].splitlines()
                    self.assertEqual(len(lines), 10)
                    self.assertEqual(lines[::9], original[::9])
                    self.assertIn("只输出一个大写字母", lines[-1])
                    self.assertEqual(len({line[3:] for line in lines[1:-1]}), 8)
                    for shown, key, line in zip(letters, row["labels"], lines[1:-1]):
                        self.assertTrue(line.startswith(shown + ". "))
                        self.assertTrue(line[3:].strip())
                        self.assertEqual(line[3:], original[1 + letters.index(key)][3:])
                        if row is second:
                            self.assertNotEqual(shown, key)

    def test_positions_cover_all_other_choices(self):
        permutations = [row["labels"] for row in cases()[8:]]
        for shown, keys in zip("ABCDEFGH", zip(*permutations)):
            self.assertEqual(set(keys), set("ABCDEFGH") - {shown})


if __name__ == "__main__":
    unittest.main()
