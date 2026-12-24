import importlib.util
import json
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")  # not in CI's dev group, as in test_decontam

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("compare", ROOT / "scripts/p3/compare.py")
compare = importlib.util.module_from_spec(spec)
spec.loader.exec_module(compare)


def vul_run(path: Path, preds: list[int], labels: list[int]) -> Path:
    path.mkdir(parents=True)
    (path / "pred_detail.jsonl").write_text(
        "".join(json.dumps({"prob": [0.5, 0.5], "pred": p, "label": y}) + "\n" for p, y in zip(preds, labels)))
    return path


def exec_run(path: Path, rows: list[tuple[str, list[int], list[int]]]) -> Path:
    path.mkdir(parents=True)
    (path / "test_predictions.jsonl").write_text(
        "".join(json.dumps({"id": [p, f"s{i}", ""], "gold": g, "pred": q}) + "\n" for i, (p, g, q) in enumerate(rows)))
    return path


def test_accuracy_and_f1_point_estimates(tmp_path) -> None:
    labels = [1, 0, 1, 1, 0, 0, 1, 0]
    a = vul_run(tmp_path / "a-seed42", [1, 0, 1, 0, 0, 1, 1, 0], labels)
    b = vul_run(tmp_path / "b-seed42", [0, 0, 0, 0, 0, 0, 1, 0], labels)
    acc = compare.compare("devign", [a], [b], resamples=200)
    assert acc["a"]["scores"] == [75.0] and acc["b"]["scores"] == [62.5] and acc["delta"] == 12.5
    f1 = compare.compare("reveal", [a], [b], resamples=200)
    # a: tp 3, fp 1, fn 1 -> F1 = 6/8; b: tp 1, fp 0, fn 3 -> F1 = 2/5
    assert f1["a"]["scores"] == [75.0] and f1["b"]["scores"] == [40.0]
    # a right and b wrong on items 0 and 2; b right and a wrong on item 5
    assert f1["mcnemar"] == {"42": {"a_only": 2, "b_only": 1, "p": 1.0}}


def test_identical_arms_give_no_difference(tmp_path) -> None:
    labels = [1, 0, 1, 0, 1, 0]
    a = vul_run(tmp_path / "a-seed42", [1, 1, 0, 0, 1, 0], labels)
    b = vul_run(tmp_path / "b-seed42", [1, 1, 0, 0, 1, 0], labels)
    out = compare.compare("d2a", [a], [b], resamples=300, margin=1.0)
    assert out["delta"] == 0 and out["p"] == 1.0 and out["ci95"] == [0.0, 0.0]
    assert out["non_inferiority"] == {"margin": 1.0, "non_inferior": True}


def test_bootstrap_is_seeded_and_shifts_with_a_clear_gain(tmp_path) -> None:
    rng = np.random.default_rng(0)
    labels = rng.integers(0, 2, 400).tolist()
    good = [y if rng.random() < 0.9 else 1 - y for y in labels]
    bad = [y if rng.random() < 0.6 else 1 - y for y in labels]
    a = [vul_run(tmp_path / f"a-seed{s}", good, labels) for s in (42, 43)]
    b = [vul_run(tmp_path / f"b-seed{s}", bad, labels) for s in (42, 43)]
    first = compare.compare("devign", a, b, resamples=500)
    again = compare.compare("devign", a, b, resamples=500)
    assert first == again
    assert first["p"] == 0.0 and first["ci95"][0] > 20 and first["lower_2_5"] == first["ci95"][0]
    assert first["ci_bonferroni"]["interval"][0] < first["ci95"][0]


def test_unpaired_labels_are_refused(tmp_path) -> None:
    a = vul_run(tmp_path / "a", [1, 0], [1, 0])
    b = vul_run(tmp_path / "b", [1, 0], [0, 0])
    with pytest.raises(ValueError, match="not paired"):
        compare.compare("devign", [a], [b], resamples=10)


def test_poj104_matches_codexglue_average_precision(tmp_path) -> None:
    answers = tmp_path / "test_answers.jsonl"
    answers.write_text(json.dumps({"index": "q1", "answers": ["x", "y"]}) + "\n"
                       + json.dumps({"index": "q2", "answers": ["z", "w"]}) + "\n")
    a = tmp_path / "a"
    a.mkdir()
    # q1: hits at ranks 1 and 2 -> AP 1; q2: hit at rank 2 only -> AP (1/2)/2 = 0.25
    (a / "predictions.jsonl").write_text(json.dumps({"index": "q1", "answers": ["x", "y"]}) + "\n"
                                         + json.dumps({"index": "q2", "answers": ["v", "z"]}) + "\n")
    out = compare.compare("poj104", [a], [a], answers=answers, resamples=50)
    assert out["items"] == {"unit": "query", "n": 2} and out["a"]["scores"] == [62.5]


def test_execution_estimation_resamples_problems(tmp_path) -> None:
    a = exec_run(tmp_path / "a", [("p1", [1, 0], [1, 0]), ("p1", [1], [0]), ("p2", [0, 1], [0, 1])])
    # b has no example left for p2 (its window drops it), so p2 counts nothing for b
    b = exec_run(tmp_path / "b", [("p1", [1, 0], [1, 1]), ("p1", [1], [1]), ("p3", [1], [1])])
    out = compare.compare("full_path", [a], [b], resamples=100)
    assert out["items"] == {"unit": "problem", "n": 3, "examples": [[3], [3]]}
    assert out["a"]["scores"] == [pytest.approx(200 / 3)] and out["b"]["scores"] == [pytest.approx(200 / 3)]
    f1 = compare.compare("branch_f1", [a], [b], resamples=100)
    # a: tp 2, fp 0, fn 1 -> 80; b: tp 3, fp 1, fn 0 -> 6/7
    assert f1["a"]["scores"] == [pytest.approx(80.0)] and f1["b"]["scores"] == [pytest.approx(600 / 7)]
    assert "mcnemar" not in out
    other = exec_run(tmp_path / "c", [("p1", [0, 0], [1, 0])])  # same id as a's first example, other gold
    with pytest.raises(ValueError, match="not paired"):
        compare.compare("full_path", [a], [other], resamples=10)
    (b / "result.json").write_text(json.dumps({"task": "value"}))
    with pytest.raises(ValueError, match="not a coverage run"):
        compare.compare("full_path", [a], [b], resamples=10)


def test_holm_step_down() -> None:
    rows = compare.holm([0.01, 0.04, 0.03, 0.2])
    assert [r["p_holm"] for r in rows] == pytest.approx([0.04, 0.09, 0.09, 0.2])
    assert [r["reject"] for r in rows] == [True, False, False, False]
    # An adjusted p of exactly 0.05 is not a rejection (E2: p < 0.05).
    assert compare.holm([0.025, 0.001, 0.001, 0.5])[0] == {"p": 0.025, "p_holm": 0.05, "reject": False}


def test_mcnemar_exact() -> None:
    a = np.array([True] * 5 + [False] * 3)
    b = np.array([False] * 5 + [False] * 3)
    assert compare.mcnemar(a, b) == {"a_only": 5, "b_only": 0, "p": 2 / 32}
