from fixpoint.scoring import final_answer, score


def test_answer_tags_win_over_boxed():
    assert final_answer(r"\boxed{no} ... <answer>yes</answer>") == "yes"


def test_boxed_fallback_unwraps_latex_text():
    assert final_answer(r"so $$\boxed{\text{yes}}$$") == "yes"
    assert final_answer(r"\boxed{[0, 1]}") == "[0, 1]"
    assert final_answer(r"\boxed{\texttt{my\_var}, b}") == "my_var, b"


def test_scores_each_format():
    assert score({"format": "range", "answer": [0, 9]}, "<answer>[0, 9]</answer>") == 1.0
    assert score({"format": "range", "answer": [0, 9]}, "<answer>[0, 4]</answer>") == 0.5
    assert score({"format": "pair", "answer": [True, False]}, r"\boxed{true, true}") == 0.5
    assert score({"format": "yes_no", "answer": False}, "<answer>No.</answer>") == 1.0
    assert score({"format": "names", "answer": ["a", "b"]}, "<answer>a</answer>") == 2 / 3
    assert score({"format": "yes_no", "answer": True}, "no final answer") == 0.0


def test_count_gives_partial_credit():
    assert score({"format": "count", "answer": 5}, "<answer>5</answer>") == 1.0
    assert score({"format": "count", "answer": 4}, "<answer>8</answer>") == 0.5
    assert score({"format": "count", "answer": 4}, "<answer>between 3 and 4</answer>") == 0.0
