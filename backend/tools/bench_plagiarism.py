"""Times the every-project-against-every-project fingerprint comparison on made-up data.

    python tools/bench_plagiarism.py 1250 6000

1,250 projects of 6,000 fingerprints each (about 3,000 lines of code per project), where every
project shares starter code with all the others and 20 pairs are near copies.
"""
import random
import sys
import time

import numpy as np

sys.path.insert(0, ".")
from app.pipeline.plagiarism import pair_counts  # noqa: E402


def main(projects: int, size: int) -> None:
    rng = np.random.default_rng(1)
    starter = rng.integers(1, 2**32 - 1, size=size // 10, dtype=np.uint32)        # in every project
    sets = []
    for _ in range(projects):
        own = rng.integers(1, 2**32 - 1, size=size, dtype=np.uint32)
        sets.append(np.unique(np.concatenate([own, starter])))
    pairs = random.Random(2).sample(range(projects), 40)
    for a, b in zip(pairs[::2], pairs[1::2], strict=True):                          # 20 copied pairs
        keep = rng.random(len(sets[a])) < 0.8
        sets[b] = np.unique(np.concatenate([sets[a][keep], sets[b][: size // 5]]))
    started = time.perf_counter()
    base, first, second, shared = pair_counts(sets)
    took = time.perf_counter() - started
    share = shared / np.maximum(np.minimum(base[first], base[second]), 1)
    found = {(int(a), int(b)) for a, b, s in zip(first, second, share, strict=True) if s >= 0.5}
    wanted = {(min(a, b), max(a, b)) for a, b in zip(pairs[::2], pairs[1::2], strict=True)}
    print(f"{projects} projects, {sum(len(s) for s in sets):,} fingerprints: {took:.1f} s")
    print(f"copied pairs found: {len(found & wanted)} of {len(wanted)}; false alarms at 50%+: {len(found - wanted)}")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 1250, int(sys.argv[2]) if len(sys.argv) > 2 else 6000)
