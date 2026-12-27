import importlib.util
from pathlib import Path

import pytest

pytest.importorskip("numpy")  # compare.py needs it; not in CI's dev group, as in test_p3_compare

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("decide", ROOT / "scripts/p3/decide.py")
decide = importlib.util.module_from_spec(spec)
spec.loader.exec_module(decide)

TASKS = decide.DECISION_TASKS


def runs(arm, task, seeds=(42, 43, 44)):
    return {"runs": [f"runs/{arm}/{task}/{task}-seed{s}" for s in seeds]}


def results(*pairs):
    """(delta, p) per decision task, in TASKS order, with all three seeds on both arms."""
    return [{"task": t, "delta": d, "p": p, "a": runs("fixpoint", t), "b": runs("other", t)}
            for t, (d, p) in zip(TASKS, pairs)]


WIN, LOSS, TIE = (1.0, 0.001), (-1.0, 0.001), (0.5, 0.5)


def test_outcomes_use_holm_over_the_four_tasks():
    # unadjusted all < 0.05, but Holm: 0.04 * 1 = 0.04 last, 0.03 * 2 = 0.06 -> not rejected
    out = decide.outcomes(results((1.0, 0.001), (1.0, 0.03), (1.0, 0.04), (1.0, 0.002)))
    assert [out["tasks"][t]["outcome"] for t in TASKS] == ["beats", "matches", "matches", "beats"]
    assert (out["beats"], out["matches"], out["loses"]) == (2, 2, 0)


def test_verdicts_follow_the_registered_rule():
    out = decide.decide({"mlm": results(WIN, WIN, WIN, TIE), "unixcoder": results(WIN, WIN, WIN, LOSS),
                         "traced": results(TIE, TIE, LOSS, WIN), "pdbert": None})
    assert out["verdicts"] == {"E2_supported": True, "E2_negative": False, "E3_supported": True,
                               "E3_negative": False, "encoder_success": True, "E4_to_E6_before_LLM": False,
                               "beyond_dependencies": None}
    out = decide.decide({"mlm": results(WIN, WIN, TIE, TIE), "unixcoder": results(WIN, WIN, WIN, WIN),
                         "traced": results(LOSS, LOSS, WIN, WIN), "pdbert": results(WIN, WIN, WIN, TIE)})
    assert out["verdicts"] == {"E2_supported": False, "E2_negative": True, "E3_supported": False,
                               "E3_negative": True, "encoder_success": False, "E4_to_E6_before_LLM": True,
                               "beyond_dependencies": True}


def test_missing_comparisons_decide_nothing_and_incomplete_ones_are_refused():
    out = decide.decide({"mlm": results(WIN, WIN, WIN, WIN), "unixcoder": None, "traced": None, "pdbert": None})
    assert out["verdicts"]["E2_supported"] is None and out["verdicts"]["encoder_success"] is None
    assert out["verdicts"]["E2_negative"] is False and out["verdicts"]["E3_supported"] is None
    with pytest.raises(ValueError, match="need one result for each"):
        decide.outcomes(results(WIN, WIN, WIN))
    with pytest.raises(ValueError, match="need one result for each"):
        decide.outcomes(results(WIN, WIN, WIN) + results(WIN)[:1])


@pytest.mark.parametrize("seeds", [(42, 43), (42, 42, 43), (42, 43, 45), ()])
def test_a_missing_or_repeated_seed_is_refused(seeds):
    partial = results(WIN, WIN, WIN, WIN)
    partial[1]["b"] = runs("pdbert", "devign", seeds)
    with pytest.raises(ValueError, match="decides nothing"):
        decide.outcomes(partial)


def test_a_zero_difference_matches_even_if_rejected():
    out = decide.outcomes(results((0.0, 0.0001), WIN, WIN, WIN))
    assert out["tasks"]["poj104"]["reject"] and out["tasks"]["poj104"]["outcome"] == "matches"
    assert out["tasks"]["devign"]["runs"]["a"][0] == "runs/fixpoint/devign/devign-seed42"
