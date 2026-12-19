#!/usr/bin/env python3
"""Print K3 minimum detectable effects and single-test-set standard errors in points."""

import argparse
from math import sqrt
from pathlib import Path
from statistics import mean, stdev

import yaml

INPUTS = Path(__file__).resolve().parents[2] / "configs/power_inputs.yaml"


def mde(seed_std: float, seeds_per_arm: int) -> float:
    """Two independent arms with equal variance, 80% power, two-sided alpha 0.05.

    For the two fixed designs, tabulate the noncentrality solving
    P(|T(df, delta)| > t_0.975(df)) = 0.80, df = 2*n - 2.
    Reproduce with scipy.stats.t and nct and scipy.optimize.brentq in each design:
        c = t.ppf(0.975, df)
        delta = brentq(lambda d: nct.sf(c, df, d) + nct.cdf(-c, df, d) - 0.80, 0, 10)
    """
    delta = {3: 3.761059553825, 5: 3.200919648651}[seeds_per_arm]
    return delta * seed_std * sqrt(2 / seeds_per_arm)


def sampling_floor(n_test: int, p: float, metric: str) -> float | None:
    """Approximate one-score SE in fractions, evaluated at the mean score p.

    Accuracy uses a binomial model. For F1, the multinomial delta method on
    2*TP/(2*TP+FP+FN) gives variance p*(1-p)*(2-p)/(2*TP+FP+FN).
    With only F1 available, approximate the denominator (actual plus predicted
    positives) by 2*n_test/11, assuming both follow ReVeal's roughly 1:10
    positive-to-negative ratio (docs/LITERATURE.md). This is a planning estimate.
    """
    if metric == "Acc":
        return sqrt(p * (1 - p) / n_test)
    if metric == "F1":
        return sqrt(p * (1 - p) * (2 - p) / (2 * n_test / 11))
    if metric == "P-C":
        return sqrt(p * (1 - p) / n_test)
    if metric == "MAP@R":
        return None
    raise ValueError(f"Unknown metric {metric}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", nargs="?", type=Path, default=INPUTS)
    args = parser.parse_args()
    print("All effects and errors are in points. MDE assumes 80% power and two-sided α = 0.05.\n")
    print("| Benchmark (model-task) | n_test | Metric | Seed std | MDE (3/arm) | MDE (5/arm) | Sampling floor (SE) |")
    print("|---|---:|---|---:|---:|---:|---:|")
    for row in yaml.safe_load(args.inputs.read_text()):
        scores = row["seeds"].values()
        n, metric = row["n_test"], row["metric"]
        raw_floor = sampling_floor(n, mean(scores) / 100, metric)
        floor = None if raw_floor is None else 100 * raw_floor
        estimates = "1 seed | — | —"
        if len(scores) >= 2:
            sd = stdev(scores)
            estimates = f"{sd:.2f} | {mde(sd, 3):.2f} | {mde(sd, 5):.2f}"
        shown_floor = "no closed-form floor" if floor is None else f"{floor:.2f}"
        print(f"| {row['target']} | {n} | {metric} | {estimates} | {shown_floor} |")
    print("\nThe floor estimates uncertainty on one test set shared by all seeds. F1 assumes ReVeal's 1:10 ratio; MAP@R is skipped because it has no closed-form floor.")


if __name__ == "__main__":
    main()
