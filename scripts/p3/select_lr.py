#!/usr/bin/env python3
"""E2's learning-rate selection rule (docs/preregistration/E2.md, "Selection rule").

    scripts/p3/select_lr.py <arm> <run folder at 2e-5> <run folder at 5e-5>

A run folder is a pretraining output (`p3/<arm>-lr<rate>` of scripts/kaggle/pretrain_job.sh), with train.log and
pytorch_model.bin. For each arm separately, the rule picks the rate with the lower final validation loss of the
arm's own training objective: the total loss for `fixpoint` and `pdbert`, the MLM loss for `mlm`. Ties go to 2e-5. The
checkpoint is the final one, after step 1,190. A run that did not reach step 1,190 or did not save its model is
refused.
"""

import argparse
import hashlib
import json
import re
from pathlib import Path

STEPS = 1190
RATES = ("2e-5", "5e-5")
TOTAL_LOSS = ("fixpoint", "pdbert")  # arms selected on their total loss; mlm on its MLM loss
EVAL = re.compile(r"epoch (\d+) --- eval_loss: ([0-9.eE+-]+|nan|inf), .*?eval_mlm_loss: ([0-9.eE+-]+|nan|inf)")
TOTAL = re.compile(r"Total optimization steps = (\d+)")
DONE = re.compile(rf"\b{STEPS}/{STEPS} \[")  # tqdm's bar at the last optimizer step


def final_loss(run: Path, arm: str) -> float:
    """The arm's validation loss at the last evaluation of a finished run."""
    log = (run / "train.log").read_text(errors="replace").replace("\r", "\n")
    total = TOTAL.findall(log)
    if total != [str(STEPS)]:
        raise SystemExit(f"{run}: expected one 'Total optimization steps = {STEPS}', found {total}")
    if not DONE.search(log):
        raise SystemExit(f"{run}: the progress bar never reached {STEPS}/{STEPS}")
    if re.search(rf"\b{STEPS + 1}/{STEPS} \[", log):  # an extra epoch's step past the budget
        raise SystemExit(f"{run}: the loop stepped past {STEPS}")
    if not (run / "pytorch_model.bin").is_file():
        raise SystemExit(f"{run}: no pytorch_model.bin (the run did not save its final model)")
    evals = EVAL.findall(log)
    if not evals:
        raise SystemExit(f"{run}: no evaluation in train.log")
    _, total_loss, mlm_loss = evals[-1]
    loss = float(total_loss if arm in TOTAL_LOSS else mlm_loss)
    if loss != loss or loss == float("inf"):
        raise SystemExit(f"{run}: final validation loss is {loss}")
    return loss


def select(arm: str, runs: dict[str, Path]) -> dict:
    losses = {rate: final_loss(runs[rate], arm) for rate in RATES}
    chosen = "5e-5" if losses["5e-5"] < losses["2e-5"] else "2e-5"  # ties go to 2e-5
    digest = hashlib.sha256()
    with (runs[chosen] / "pytorch_model.bin").open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    # Fine-tuning records the same digest in each run's model_path.txt, so a re-run pretraining kernel shows up.
    return {"arm": arm, "objective": "total" if arm in TOTAL_LOSS else "mlm", "losses": losses, "lr": chosen,
            "checkpoint": str(runs[chosen]), "sha256": digest.hexdigest()}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("arm", choices=("fixpoint", "mlm", "pdbert"))
    parser.add_argument("run_2e5", type=Path)
    parser.add_argument("run_5e5", type=Path)
    args = parser.parse_args()
    print(json.dumps(select(args.arm, {"2e-5": args.run_2e5, "5e-5": args.run_5e5}), indent=2))


if __name__ == "__main__":
    main()
