"""Score a finished TRACED fine-tuning run with CodeXGLUE's official evaluators.

POJ-104: TRACED's test() writes predictions.jsonl (499 nearest programs per test
program); CodeXGLUE's evaluator turns it into MAP@R.

Vulnerability detection: TRACED's compute_metrics writes pred_detail.jsonl on each
evaluation, so after --do_predict it holds the test predictions in file order. They
are converted to CodeXGLUE's "idx label" format for its evaluator (accuracy), and
precision/recall/F1 come from TRACED's own predict metrics (TRACED_Acc must equal Acc).
"""

import argparse
import importlib.util
import json
from pathlib import Path

CODEXGLUE = Path(__file__).parent / "codexglue"
VUL_DIRS = {"devign": "CodeXGLUE", "reveal": "ReVEAL", "d2a": "D2A"}


def load_evaluator(name: str):
    spec = importlib.util.spec_from_file_location(name, CODEXGLUE / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def score_clone(data: Path, run: Path) -> dict:
    evaluator = load_evaluator("poj104_evaluator")
    answers = evaluator.read_answers(str(data / "clone" / "test_answers.jsonl"))
    predictions = evaluator.read_predictions(str(run / "predictions.jsonl"))
    return {"MAP@R": float(evaluator.calculate_scores(answers, predictions)["MAP@R"]), "n_test": len(answers)}


def score_vul(task: str, data: Path, run: Path) -> dict:
    evaluator = load_evaluator("devign_evaluator")
    details = [json.loads(line) for line in (run / "pred_detail.jsonl").read_text().splitlines()]
    answers_path = data / "vul_detect" / VUL_DIRS[task] / "test_answers.jsonl"
    answers = evaluator.read_answers(str(answers_path))
    if len(details) != len(answers) or any(d["label"] != answers[i] for i, d in enumerate(details)):
        raise ValueError("pred_detail.jsonl does not line up with the test split")
    predictions_path = run / "test_predictions.txt"
    predictions_path.write_text("".join(f"{i}\t{d['pred']}\n" for i, d in enumerate(details)))
    acc = evaluator.calculate_scores(answers, evaluator.read_predictions(str(predictions_path)))["Acc"]
    # TRACED's --do_predict calls trainer.evaluate on the test set, so its keys keep the eval_ prefix.
    traced = json.loads((run / "predict_results.json").read_text())
    return {
        "Acc": float(acc),
        "Precision": traced["eval_prec"],
        "Recall": traced["eval_recall"],
        "F1": traced["eval_f1"],
        "TRACED_Acc": traced["eval_acc"],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--task", choices=["poj104", *VUL_DIRS], required=True)
    parser.add_argument("--name", help="Task name to record in score.json (defaults to --task)")
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--run", type=Path, required=True)
    args = parser.parse_args()
    if args.task == "poj104":
        scores = score_clone(args.data, args.run)
    else:
        scores = score_vul(args.task, args.data, args.run)
    print(json.dumps({"task": args.name or args.task, "run": str(args.run), **scores}, indent=2))


if __name__ == "__main__":
    main()
