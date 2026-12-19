"""CLI tests using synthetic analyzer records only."""

import json
import sys
from collections import Counter, defaultdict
from collections.abc import Callable
from pathlib import Path

import pytest

from fixpoint import cli, tasks

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests/fixtures/balance"
INPUTS = [str(FIXTURE / target / "facts.jsonl") for target in ("alpha", "beta")]
BALANCED = {"yes_no", "pair"}
Run = Callable[..., Path]


@pytest.fixture
def run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Run:
    monkeypatch.chdir(ROOT)  # Source paths in the synthetic records are repository-relative.

    def invoke(name: str, *options: str, reverse: bool = False) -> Path:
        out = tmp_path / f"{name}.jsonl"
        inputs = INPUTS[::-1] if reverse else INPUTS
        monkeypatch.setattr(sys, "argv", ["fixpoint", "tasks", *inputs, "--out", str(out), *options])
        cli.main()
        return out

    return invoke


def read(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines()]


def counts(items: list[dict]) -> dict:
    by_family = defaultdict(Counter)
    for item in items:
        by_family[item["family"]][json.dumps(item["answer"])] += 1
    return dict(by_family)


def test_unbalanced_golden_and_skew(run: Run) -> None:
    out = run("natural")
    assert out.read_bytes() == (FIXTURE / "expected_unbalanced.jsonl").read_bytes()
    assert not out.with_suffix(".balance.json").exists()
    assert counts(read(out)) == {
        "runtime_error": {"false": 18, "true": 2},
        "reachability": {"true": 18, "false": 2},
        "branch": {"[true, true]": 8, "[true, false]": 1, "[false, true]": 1},
        "local_safety": {"true": 2},
        "value_range": {"[0, 9]": 2},
    }


def test_balanced_shares_and_maximum_sizes(run: Run) -> None:
    items = read(run("train", "--balance", "0.6"))
    families = counts([item for item in items if item["format"] in BALANCED])
    assert families.keys() == {"runtime_error", "reachability", "branch"}
    assert families["runtime_error"]["true"] == families["reachability"]["false"] == 2
    assert families["branch"]["[true, false]"] == families["branch"]["[false, true]"] == 1
    for classes in families.values():
        assert max(classes.values()) / classes.total() <= 0.6
        # Pooling the two targets leaves two minority examples, allowing three majority examples.
        assert classes.total() == 5


def test_reproducibility_and_seed(run: Run) -> None:
    first = run("first", "--balance", "0.6", "--seed", "0")
    repeat = run("repeat", "--balance", "0.6", "--seed", "0")
    reversed_order = run("reverse", "--balance", "0.6", "--seed", "0", reverse=True)
    for path in (repeat, reversed_order):
        assert path.read_bytes() == first.read_bytes()
        assert path.with_suffix(".balance.json").read_bytes() == first.with_suffix(".balance.json").read_bytes()

    def prompts(path: Path) -> dict:
        result = defaultdict(set)
        for item in read(path):
            result[item["family"]].add(item["prompt"])
        return result

    assert prompts(first) != prompts(run("other", "--balance", "0.6", "--seed", "1"))


def test_preserves_tasks_and_other_families(run: Run) -> None:
    natural = read(run("natural"))
    kept = read(run("train", "--balance", "0.6"))
    originals = {(item["target"], item["prompt"]): item for item in natural}
    assert len(originals) == len(natural)
    for i, item in enumerate(kept):
        original = originals[item["target"], item["prompt"]]
        assert item["id"] == f"{item['target']}:{item['family']}:{i}"
        assert item == {**original, "id": item["id"]}

    def other(items: list[dict]) -> Counter:
        return Counter((item["target"], item["prompt"]) for item in items if item["format"] not in BALANCED)

    assert other(kept) == other(natural)


@pytest.mark.parametrize("limit", ["50", "6"])
def test_sidecar_after_per_target_selection(run: Run, capsys: pytest.CaptureFixture[str], limit: str) -> None:
    options = ["--seed", "7", "--max-per-family", limit]
    natural = read(run("natural", *options))
    out = run("train", *options, "--balance", "0.6")
    assert json.loads((out.parent / "train.balance.json").read_text()) == {
        "max_share": 0.6,
        "seed": 7,
        "natural": counts(natural),
        "kept": counts(read(out)),
        "dropped": ["local_safety", "runtime_error"] if limit == "6" else ["local_safety"],
    }
    warning = capsys.readouterr().err
    assert "warning" in warning.lower() and "local_safety" in warning


@pytest.mark.parametrize("share", ["0", "1", "1.5", "nan"])
def test_invalid_share(run: Run, capsys: pytest.CaptureFixture[str], share: str) -> None:
    with pytest.raises(SystemExit) as exc:
        run("invalid", "--balance", share)
    assert exc.value.code == 2
    assert "argument --balance" in capsys.readouterr().err


def test_multiple_large_classes_and_impossible_cap() -> None:
    items = [
        {"family": "branch", "format": "pair", "answer": answer, "target": "t", "fact": f"{size}:{i}"}
        for answer, size in [([True, True], 11), ([True, False], 8), ([False, True], 2)]
        for i in range(size)
    ]
    kept, _ = tasks.balance(items, 0.4, 0)
    assert counts(kept)["branch"] == {"[true, true]": 4, "[true, false]": 4, "[false, true]": 2}
    kept, report = tasks.balance(items, 0.3, 0)
    assert kept == []
    assert report["dropped"] == ["branch"]
