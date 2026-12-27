import json
import unittest
from fractions import Fraction
from itertools import combinations, permutations, product

import met_stats as met


def word(x):
    return [x] + [0] * 127


def fixed(n, labels):
    return {arm: [word(label)] * n for arm, label in zip(met.ARMS, labels)}


def direct(x, y):
    """Independent eq. 4 using ordered pairs and exact arithmetic."""
    def k(a, b):
        return sum(u == v for u, v in zip(a, b))

    n = len(x)
    same = sum(k(a, b) for group in (x, y) for a, b in permutations(group, 2))
    cross = sum(k(a, b) for a, b in product(x, y))
    return Fraction(same, n * (n - 1)) - Fraction(2 * cross, n * n)


class HammingTests(unittest.TestCase):
    def test_identical_and_ties(self):
        out = met.analyze({"a": fixed(4, [1] * 4), "b": fixed(4, [2] * 4)})
        self.assertEqual(len(out["comparisons"]), 6)
        self.assertEqual(json.loads(json.dumps(out, allow_nan=False)), out)
        for row in out["comparisons"].values():
            self.assertEqual(row["mmd2"], 0)
            self.assertEqual(row["p_raw"], 1)
            self.assertEqual(row["p_holm"], 1)
            self.assertEqual(row["exceedances"], 9999)

    def test_separated_and_stratified(self):
        groups = {arm: [[i] * 128] * 4 for i, arm in enumerate(met.ARMS, 1)}
        out = met.analyze({"a": groups, "b": groups})
        for row in out["comparisons"].values():
            self.assertEqual(row["mmd2"], 256)
            self.assertEqual(row["mmd2_normalized"], 2)
            self.assertEqual(row["p_raw"], (1 + row["exceedances"]) / 10000)
            # Per prompt P(perfect split) = 2 / choose(8, 4).
            self.assertAlmostEqual(row["p_raw"], (2 / 70) ** 2, delta=0.002)
            self.assertLess(row["p_holm"], 0.05)

    def test_same_empirical_distribution_can_be_negative(self):
        groups = {a: [word(1), word(2)] * 2 for a in met.ARMS}
        row = met.analyze({"q": groups})["comparisons"]["O4-O3"]
        self.assertEqual(row["mmd2"], -1 / 3)
        self.assertEqual(row["p_raw"], 1)

    def test_exhaustive_splits(self):
        rows = [word(i) for i in (4, 1, 3, 1, 2, 1, 2, 5)]
        splits = list(combinations(range(8), 4))
        observed, simulated = met._scores(rows[:4], rows[4:], splits)
        self.assertEqual(observed, direct(rows[:4], rows[4:]) * met.UNIT)
        pool = sorted(rows)
        for side, result in zip(splits, simulated, strict=True):
            x = [row for i, row in enumerate(pool) if i in side]
            y = [row for i, row in enumerate(pool) if i not in side]
            self.assertEqual(result, direct(x, y) * met.UNIT)

    def test_symmetry_and_mixed_sizes(self):
        small = fixed(4, [1, 2, 3, 4])
        large = {a: [word((j + i) % 3 + 1) for j in range(10)]
                 for i, a in enumerate(met.ARMS)}
        original = met.analyze({"a": small, "b": large})
        swapped = {q: {a: list(reversed(groups[b])) for a, b in
                       zip(met.ARMS, ("O3", "O4", "S4", "S3"))}
                   for q, groups in (("b", large), ("a", small))}
        row = original["comparisons"]["O4-O3"]
        self.assertEqual(row, met.analyze(swapped)["comparisons"]["O4-O3"])
        expected = direct(large["O4"], large["O3"])
        self.assertEqual(row["per_question"], {"a": 2, "b": float(expected)})
        self.assertEqual(row["mmd2"], float((2 + expected) / 2))

    def test_holm_stepdown(self):
        rows = {p: {"p_raw": p} for p in (0.021, 0.2, 0.35, 1, 0.01, 0.02)}
        met._holm(rows)
        for p, expected in zip(sorted(rows), (0.06, 0.1, 0.1, 0.6, 0.7, 1)):
            self.assertAlmostEqual(rows[p]["p_holm"], expected)

    def test_incomplete_strata_excluded(self):
        partial = fixed(4, [1, 1, 2, 2])
        partial["O3"].pop()
        empty = met.analyze({"missing": {}, "partial": partial, "short": fixed(3, [1] * 4)})
        self.assertEqual(empty["excluded"], ["missing", "partial", "short"])
        self.assertEqual(empty["comparisons"], {})
        self.assertEqual(met.analyze({})["n_questions"], 0)
        out = met.analyze({"full": fixed(4, [1] * 4), "partial": partial})
        self.assertEqual(out["n_per_arm"], {"full": 4})

    def test_malformed_words(self):
        for invalid in ([1] * 127, [0, 1] + [0] * 126, [True] * 128):
            group = fixed(4, [1] * 4)
            group["S3"][0] = invalid
            with self.assertRaises(ValueError):
                met.analyze({"bad": group})


if __name__ == "__main__":
    unittest.main()
