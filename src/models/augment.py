"""Read-simulation augmentation for training sequences (train only)."""

import numpy as np

MAX_TRIM = 8
MAX_SUB_RATE = 0.03  # default upper bound of the per-read substitution rate (was 0.01)
INDEL_PROB = 0.2
MIN_KEEP = 100  # never trim a sequence below this length


def augment(seq: str, rng: np.random.Generator, max_sub_rate: float = MAX_SUB_RATE) -> str:
    """Random end trim (0-8 bp each side), substitutions at rate U(0, max_sub_rate), 20% chance of one 1-2 bp indel."""
    left, right = (int(rng.integers(0, MAX_TRIM + 1)) for _ in range(2))
    if len(seq) - left - right < MIN_KEEP:
        left = right = 0
    s = list(seq[left:len(seq) - right])
    rate = rng.uniform(0, max_sub_rate)
    for i in np.nonzero(rng.random(len(s)) < rate)[0]:
        s[i] = "ACGT"[int(rng.integers(4))]
    if rng.random() < INDEL_PROB:
        n, pos = int(rng.integers(1, 3)), int(rng.integers(0, len(s)))
        if rng.random() < 0.5:
            s[pos:pos] = ["ACGT"[int(b)] for b in rng.integers(0, 4, n)]
        else:
            del s[pos:pos + n]
    return "".join(s)
