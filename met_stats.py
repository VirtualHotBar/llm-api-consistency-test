"""Prompt-stratified character Hamming tests, adapted from ICLR 2025, eqs. 4, 7.

https://proceedings.iclr.cc/paper_files/paper/2025/file/d73234a13815fc1f9779dd17d89be9b4-Paper-Conference.pdf
The null requires exchangeability within each prompt and compared pair.
The test concerns output distributions and does not identify model weights.
"""

from itertools import combinations
import json
from math import lcm
from random import Random
import sys


ARMS = ("O4", "O3", "S4", "S3")
LENGTH = 128
SEED = 20261227
PERMUTATIONS = 9999
COUNTS = (4, 10)
# Common denominator for exact comparisons, including mixed 4/10 designs.
UNIT = lcm(*(n * n * (n - 1) for n in COUNTS))


def _validate(groups):
    if set(groups) != set(ARMS):
        return False
    n = len(groups[ARMS[0]])
    if n not in COUNTS or any(len(samples) != n for samples in groups.values()):
        return False
    for samples in groups.values():
        for sample in samples:
            if len(sample) != LENGTH or any(type(x) is not int for x in sample):
                raise ValueError("expected 128 integer categories")
            if 0 in sample and any(sample[sample.index(0):]):
                raise ValueError("zero is reserved for right padding")
    return True


def _splits(n, rng):
    # Complementary assignments have identical scores. Fix index 0 on
    # one side and sample uniformly with replacement from the other indices.
    pool = range(1, 2 * n)
    if n == 4:
        choices = [(0, *s) for s in combinations(pool, n - 1)]
        return [rng.choice(choices) for _ in range(PERMUTATIONS)]
    return [(0, *rng.sample(pool, n - 1)) for _ in range(PERMUTATIONS)]


def _scores(left, right, splits):
    """Return observed and permuted unbiased estimates in units of 1/UNIT."""
    n = len(left)
    # Ordering the pool by values makes the Monte Carlo draws invariant to
    # swapping arm names and reordering samples. Repetitions keep distinct IDs.
    pool = sorted((tuple(v), arm) for arm, rows in enumerate((left, right)) for v in rows)
    observed = tuple(i for i, (_, arm) in enumerate(pool) if arm == 0)
    gram = [[0] * (2 * n) for _ in pool]
    for i, j in combinations(range(2 * n), 2):
        gram[i][j] = gram[j][i] = sum(a == b for a, b in zip(pool[i][0], pool[j][0]))
    degrees = [sum(row) for row in gram]
    total = sum(degrees) // 2
    scale = 2 * UNIT // (n * n * (n - 1))

    def score(side):
        # T = sum over unordered pairs, C = sum across the split.
        # MMD² = 2(T-C)/(n(n-1)) - 2C/n². Diagonals are always excluded.
        within = sum(gram[i][j] for i, j in combinations(side, 2))
        cross = sum(degrees[i] for i in side) - 2 * within
        return scale * (n * total - (2 * n - 1) * cross)

    # At n=4 there are only 35 distinct unordered splits.
    if n == 4:
        table = {s: score(s) for s in set(splits)}
        return score(observed), map(table.__getitem__, splits)
    return score(observed), map(score, splits)


def _holm(results):
    floor = 0.0
    for rank, result in enumerate(sorted(results.values(), key=lambda r: r["p_raw"])):
        adjusted = (len(results) - rank) * result["p_raw"]
        floor = min(1.0, max(floor, adjusted))
        result["p_holm"] = floor


def analyze(data):
    """Compare four arms using equal prompt weights and six Holm-adjusted tests."""
    counts = {q: len(data[q][ARMS[0]]) for q in sorted(data) if _validate(data[q])}
    results = {}
    report = dict(n_questions=len(counts), n_per_arm=counts,
                  excluded=sorted(set(data) - set(counts)), seed=SEED,
                  permutations=PERMUTATIONS, length=LENGTH, comparisons=results)
    if not counts:
        return report

    pairs = {f"{a}-{b}": (a, b) for a, b in combinations(ARMS, 2)}
    null = {k: [0] * PERMUTATIONS for k in pairs}
    observed = {k: {} for k in pairs}
    rng = Random(SEED)
    for q, n in counts.items():
        # Independent draws across questions. Share the same random splits
        # across the six tests. Holm allows dependence between their p-values.
        splits = _splits(n, rng)
        for key, (a, b) in pairs.items():
            value, draws = _scores(data[q][a], data[q][b], splits)
            observed[key][q] = value
            for i, draw in enumerate(draws):
                null[key][i] += draw

    for key, scores in observed.items():
        total = sum(scores.values())
        hits = sum(x >= total for x in null[key])
        mean = total / (UNIT * len(counts))
        results[key] = dict(mmd2=mean, mmd2_normalized=mean / LENGTH,
                            per_question={q: v / UNIT for q, v in scores.items()},
                            exceedances=hits, p_raw=(hits + 1) / (PERMUTATIONS + 1))
    _holm(results)
    return report


if __name__ == "__main__":
    print(json.dumps(analyze(json.load(sys.stdin)), ensure_ascii=False, indent=2))
