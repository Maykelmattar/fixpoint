import importlib.util
from pathlib import Path

import pytest

pytest.importorskip("numpy")  # compare.py needs it; not in CI's dev group, as in test_p3_compare

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("decide", ROOT / "scripts/p3/decide.py")
decide = importlib.util.module_from_spec(spec)
spec.loader.exec_module(decide)

TASKS = decide.DECISION_TASKS


def results(*pairs):
    """(delta, p) per decision task, in TASKS order."""
    return [{"task": t, "delta": d, "p": p} for t, (d, p) in zip(TASKS, pairs)]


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
        decide.outcomes(results(WIN, WIN, WIN) + [{"task": "devign", "delta": 1.0, "p": 0.001}])
