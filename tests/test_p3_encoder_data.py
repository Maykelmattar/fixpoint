"""scripts/p3/encoder_data.py: TRACED-format words and labels from facts, only where a question has a reason."""

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("encoder_data", ROOT / "scripts/p3/encoder_data.py")
encoder_data = importlib.util.module_from_spec(spec)
spec.loader.exec_module(encoder_data)


def test_tokens_drop_comments_and_keep_lines():
    toks = encoder_data.tokens('int x; // c\n/* a\nb */ s = "a b";\nx->f++;')
    assert toks == [("int", 1), ("x", 1), (";", 1), ("s", 3), ("=", 3), ('"a_b"', 3), (";", 3),
                    ("x", 4), ("->", 4), ("f", 4), ("++", 4), (";", 4)]


def test_quantize():
    q = encoder_data.quantize
    def r(lo, hi, shape="int_interval"):
        return {"shape": shape, "min": lo, "max": hi}
    assert q(r(0, 0), "int") == "ZERO" and q(r(5, 5), "int") == "CONSTANT"
    assert q(r(1, 9), "int") == "POSITIVE" and q(r(-9, -1), "int") == "NEGATIVE"
    assert q(r(0, 9), "int") == "NON_NEGATIVE" and q(r(-9, 0), "int") == "NON_POSITIVE"
    assert q(r(-1, 1), "int") == "BOTH_SIGNS" and q(r(-2**31, 2**31 - 1), "int") == "UNBOUNDED"
    assert q(r(0, 255), "char") == "UNBOUNDED" and q(r(97, 122), "char") == "ALPHA" and q(r(48, 57), "char") == "NOT_ALPHA"
    assert q(r(1, 1), "bool") == "TRUE" and q(r(-3.4e38, 3.4e38, "float"), "float") == "UNBOUNDED"
    assert q({"shape": "pointer", "targets": ["&x"], "may_be_null": False}, None) == "NOT_NULL"
    assert q({"shape": "uninitialized"}, "int") is None


def test_labels_align_and_follow_the_questions_with_a_reason():
    facts = [json.loads(line) for line in (ROOT / "tests/fixtures/balance/alpha/facts.jsonl").read_text().splitlines()]
    item = encoder_data.example(facts)
    words = item["src_seq"].split(" ")
    seqs = {k: v.split(" ") for k, v in item.items() if k.endswith("_seq")}
    assert all(len(v) == len(words) for v in seqs.values()) and item["entry_variables"] == ""
    kept = encoder_data.reasoned(facts, "main", 500)
    by_id = {f["id"]: f for f in facts}
    asked = {(i["line"], by_id[i["fact"]]["lval"]) for i in kept if i["family"] == "value_range"}
    toks = encoder_data.tokens(Path(facts[0]["path"]).read_text())
    for (text, line), label in zip(toks, seqs["abstract_value_seq"]):
        if label not in ("##", "NOT_REACHED"):
            assert (line, text) in asked
    reach_lines = {i["line"] for i in kept if i["family"] == "reachability"}
    labelled = {line for (_, line), label in zip(toks, seqs["reach_seq"]) if label != "##"}
    assert labelled == reach_lines & {line for _, line in toks}
    assert any(label != "##" for label in seqs["rte_seq"])
