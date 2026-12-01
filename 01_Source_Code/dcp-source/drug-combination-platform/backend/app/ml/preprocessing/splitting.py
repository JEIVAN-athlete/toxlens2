"""Leakage-aware dataset splitting.

The legacy pipeline used ``train_test_split(..., random_state=42)`` on
chemically similar molecules. Analogue series then straddle the split and the
reported test metric measures memorisation of a scaffold rather than
generalisation to new chemistry.

Two strategies are provided:

``scaffold_split``
    Bemis-Murcko scaffold grouping. Whole scaffold groups go to one split, so
    no scaffold appears in more than one of train/validation/test. Groups are
    assigned largest-first, which keeps the common scaffolds in training and
    pushes rare chemistry into the held-out sets — the deliberately harder and
    more honest setting for prospective use.

``random_split``
    Provided only as a clearly-labelled optimistic reference point, so the
    scaffold-vs-random gap can be *reported* rather than hidden.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Sequence

import numpy as np


@dataclass(frozen=True)
class Split:
    """Index arrays for one train/validation/test partition."""

    train: np.ndarray
    validation: np.ndarray
    test: np.ndarray
    strategy: str
    meta: dict = field(default_factory=dict)

    def sizes(self) -> dict[str, int]:
        return {
            "train": int(self.train.size),
            "validation": int(self.validation.size),
            "test": int(self.test.size),
        }

    def assert_disjoint(self) -> None:
        a, b, c = set(self.train.tolist()), set(self.validation.tolist()), set(self.test.tolist())
        if a & b or a & c or b & c:
            raise AssertionError("Split partitions overlap.")


def scaffold_split(
    scaffolds: Sequence[str],
    *,
    train_frac: float = 0.7,
    validation_frac: float = 0.15,
    seed: int = 42,
) -> Split:
    """Group molecules by scaffold, then fill train, test and validation.

    Assignment is deterministic given ``seed``: groups are ordered by
    descending size with the scaffold string as a tie-break, so the result does
    not depend on input row order.
    """
    if not 0 < train_frac < 1 or not 0 <= validation_frac < 1:
        raise ValueError("Fractions must lie in (0, 1).")
    if train_frac + validation_frac >= 1:
        raise ValueError("train_frac + validation_frac must leave room for a test set.")

    groups: dict[str, list[int]] = defaultdict(list)
    for idx, scaffold in enumerate(scaffolds):
        groups[scaffold].append(idx)

    ordered = sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0]))

    n_total = len(scaffolds)
    n_train_target = int(round(train_frac * n_total))
    n_valid_target = int(round(validation_frac * n_total))

    train: list[int] = []
    validation: list[int] = []
    test: list[int] = []

    # Largest groups seed the training set; remaining groups alternate between
    # test and validation until each reaches its target, so both held-out sets
    # receive distinct rare scaffolds.
    for _, members in ordered:
        if len(train) < n_train_target:
            train.extend(members)
        elif len(test) <= len(validation) and len(test) < (n_total - n_train_target - n_valid_target):
            test.extend(members)
        elif len(validation) < n_valid_target:
            validation.extend(members)
        else:
            test.extend(members)

    rng = np.random.default_rng(seed)
    out = Split(
        train=rng.permutation(np.array(sorted(train), dtype=np.int64)),
        validation=rng.permutation(np.array(sorted(validation), dtype=np.int64)),
        test=rng.permutation(np.array(sorted(test), dtype=np.int64)),
        strategy="bemis_murcko_scaffold",
        meta={
            "n_scaffold_groups": len(groups),
            "largest_group_size": len(ordered[0][1]) if ordered else 0,
            "n_singleton_scaffolds": sum(1 for _, m in ordered if len(m) == 1),
            "seed": seed,
        },
    )
    out.assert_disjoint()
    return out


def random_split(
    n: int,
    *,
    train_frac: float = 0.7,
    validation_frac: float = 0.15,
    seed: int = 42,
) -> Split:
    """Optimistic reference split. Reported alongside scaffold results, never instead."""
    rng = np.random.default_rng(seed)
    perm = rng.permutation(n)
    n_train = int(round(train_frac * n))
    n_valid = int(round(validation_frac * n))
    out = Split(
        train=perm[:n_train],
        validation=perm[n_train : n_train + n_valid],
        test=perm[n_train + n_valid :],
        strategy="random",
        meta={"seed": seed},
    )
    out.assert_disjoint()
    return out


def scaffold_overlap(scaffolds: Sequence[str], split: Split) -> dict[str, int]:
    """Diagnostic: how many scaffolds are shared between partitions.

    For a correct scaffold split every value is 0. The test suite asserts this.
    """
    s = np.asarray(scaffolds, dtype=object)
    train_s = set(s[split.train].tolist())
    valid_s = set(s[split.validation].tolist())
    test_s = set(s[split.test].tolist())
    return {
        "train_validation": len(train_s & valid_s),
        "train_test": len(train_s & test_s),
        "validation_test": len(valid_s & test_s),
    }


__all__ = ["Split", "random_split", "scaffold_overlap", "scaffold_split"]
