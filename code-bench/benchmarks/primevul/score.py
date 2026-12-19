"""Score PrimeVul test predictions using the authors' metrics."""
from __future__ import annotations

import argparse
import json
from pathlib import Path


def pairwise_metrics(rows: list[dict]) -> dict[str, float]:
    """Return paired outcomes for consecutive, validated vulnerable/patched rows."""
    counts = {key: 0 for key in ("P-C", "P-V", "P-B", "P-R")}
    for pair_index in range(len(rows) // 2):
        first, second = rows[2 * pair_index:2 * pair_index + 2]
        vulnerable, patched = (int(first["pred"]), int(second["pred"])) if int(first["target"]) == 1 else (
            int(second["pred"]), int(first["pred"]))
        if (vulnerable, patched) == (1, 0):
            key = "P-C"
        elif vulnerable == patched == 1:
            key = "P-V"
        elif vulnerable == patched == 0:
            key = "P-B"
        else:
            key = "P-R"
        counts[key] += 1
    denom = len(rows) // 2 or 1
    return {key: counts[key] / denom for key in counts}


def select_pairs(rows: list[dict], count: int | None) -> tuple[list[dict], list[dict]]:
    """Validate file-order pairs and return their rows and source indices/IDs."""
    if len(rows) % 2:
        raise ValueError(f"Invalid pair at row index {len(rows) - 1}: no following row")
    pair_count = len(rows) // 2
    for index in range(pair_count):
        first, second = rows[2 * index:2 * index + 2]
        labels = {int(first["target"]), int(second["target"])}
        if labels != {0, 1}:
            raise ValueError(f"Invalid pair at row index {2 * index}: labels must be {{1, 0}}")
        if not first.get("commit_id") or first.get("commit_id") != second.get("commit_id"):
            raise ValueError(f"Invalid pair at row index {2 * index}: commit_id missing or different")
    if count is not None and count > pair_count:
        raise ValueError(f"Requested {count} pairs, but only {pair_count} exist")
    selected_count = pair_count if count is None else count
    selected = rows[:2 * selected_count]
    indices = []
    for index in range(selected_count):
        first = rows[2 * index]
        indices.append([first.get("idx", 2 * index), rows[2 * index + 1].get("idx", 2 * index + 1)])
    return selected, indices


def score_rows(rows: list[dict]) -> dict:
    y = [int(r["target"]) for r in rows]
    pred = [int(r["pred"]) for r in rows]
    tp = sum(a == b == 1 for a, b in zip(y, pred))
    tn = sum(a == b == 0 for a, b in zip(y, pred))
    fp = sum(a == 0 and b == 1 for a, b in zip(y, pred))
    fn = sum(a == 1 and b == 0 for a, b in zip(y, pred))
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    # VD-S is the minimum FNR at an operating point whose FPR is at most 0.5%.
    ranked = sorted(((float(r["score"]), int(r["target"])) for r in rows), reverse=True)
    vds = 1.0
    tps = fps = 0
    i = 0
    while i < len(ranked):
        threshold = ranked[i][0]
        while i < len(ranked) and ranked[i][0] == threshold:
            if ranked[i][1] == 1:
                tps += 1
            else:
                fps += 1
            i += 1
        fpr = fps / (tn + fp) if tn + fp else 0.0
        if fpr <= 0.005:
            vds = min(vds, 1 - tps / (tp + fn) if tp + fn else 0.0)
    return {"Acc": (tp + tn) / len(rows) if rows else 0.0, "Precision": precision,
            "Recall": recall, "F1": f1, "VD-S": vds}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--predictions-test", type=Path, required=True)
    parser.add_argument("--predictions-paired", type=Path, required=True)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--pairs", type=int)
    args = parser.parse_args()
    rows = [json.loads(line) for line in args.predictions_test.read_text().splitlines()]
    paired_rows = [json.loads(line) for line in args.predictions_paired.read_text().splitlines()]
    pair_rows, indices = select_pairs(paired_rows, args.pairs)
    (args.run / "selected_pairs.json").write_text(json.dumps(indices, indent=2) + "\n")
    score = {"task": "primevul", "run": str(args.run), "n_test": len(rows), **score_rows(rows),
             "n_paired": len(pair_rows) // 2,
             "paired": pairwise_metrics(pair_rows)}
    print(json.dumps(score, indent=2))


if __name__ == "__main__":
    main()
