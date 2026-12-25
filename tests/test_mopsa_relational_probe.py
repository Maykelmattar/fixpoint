import importlib.util
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).parents[1]
SPEC = importlib.util.spec_from_file_location("mrel", ROOT / "scripts/p3/mopsa_relational_probe.py")
mrel = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mrel)

IV, S, N = "i:b.c:3.7-16", "s:b.c:2.2-19", "n:b.c:2.2-12"


def test_constraint_reads_coefficients_glued_to_names_and_constants():
    assert mrel.constraint(f"{S} = 2{IV} + 2") == ({S: 1, IV: -2, "": -2}, "=")
    assert mrel.constraint(f"{N} ≥ {IV} + 1") == ({N: 1, IV: -1, "": -1}, "≥")
    assert mrel.constraint(f"{IV} ≤ 9") == ({IV: 1, "": -9}, "≤")
    assert mrel.constraint(f"{IV} ≤ 1/2{N} - 3") == ({IV: 1, N: Fraction(-1, 2), "": 3}, "≤")
    assert mrel.constraint("offset(p:b.c:1.1-2) ≤ 4") is None  # an auxiliary cell, not a linear sum of variables


def test_smt_literals_are_never_negative_numerals():
    assert mrel.literal(Fraction(-3)) == "(- 3)"
    assert mrel.literal(Fraction(-3, 2)) == "(- (/ 3 2))"
    assert mrel.smt(({IV: 1, "": -9}, "≤"), {}) == "(<= (+ 0 (* 1 v0) (- 9)) 0)"


LOG = f"""b.c:3.58-72
   cur :
      cells :
         i:b.c:3.7-16 :
            0 : {{  i:b.c:3.7-16  }} ,
      float-itv ∪ int-itv :
         {N} ⇀ [10,10],
         {IV} ⇀ [1,9] ,
      heap : ∅,
      numeric-relations(main) :
        {{  {IV} ≤ 9,
           {S} = 2{IV}  }},
      pointers : ∅
b.c:5.46-60
  ⊥
"""


def test_states_reads_relations_intervals_and_bottom():
    found = mrel.states(LOG, "b.c")
    assert found[(3, 58)] == [{"bottom": False, "relations": [f"{IV} ≤ 9", f"{S} = 2{IV}"],
                               "intervals": {N: ("10", "10"), IV: ("1", "9")}}]
    assert found[(5, 46)][0]["bottom"]


def test_states_joins_an_interval_wrapped_onto_the_next_line():
    log = f"""b.c:3.58-72
   cur : 
      float-itv ∪ int-itv : 
         {IV} ⇀ 
           [1,3],
         {N} ⇀ [10,10] ,
      heap : ∅,
"""
    assert mrel.states(log, "b.c")[(3, 58)][0]["intervals"] == {IV: ("1", "3"), N: ("10", "10")}


def test_header_variables_include_parameters():
    ref = {"kind": "DeclRefExpr", "referencedDecl": {"kind": "ParmVarDecl", "name": "n"}}
    assert mrel.names({"kind": "BinaryOperator", "inner": [ref]}) == {"n"}


def test_loop_blocks_follow_the_current_file_and_collect_enclosing_headers():
    ref = {"kind": "DeclRefExpr", "referencedDecl": {"kind": "VarDecl", "name": "n"}}
    body_inner = {"id": "b2", "kind": "CompoundStmt", "range": {"begin": {"offset": 40}, "end": {"offset": 50}}}
    inner_loop = {"kind": "WhileStmt", "loc": {"offset": 30},
                  "inner": [{"kind": "BinaryOperator", "inner": [ref]}, body_inner]}
    body = {"id": "b1", "kind": "CompoundStmt", "range": {"begin": {"offset": 20}, "end": {"offset": 60}},
            "inner": [inner_loop]}
    header = {"kind": "DeclRefExpr", "referencedDecl": {"kind": "VarDecl", "name": "i"}}
    outer = {"kind": "ForStmt", "loc": {"offset": 10, "file": "a.c"}, "inner": [{}, {}, header, {}, body]}
    in_header = {"kind": "ForStmt", "loc": {"offset": 5, "file": "stdio.h"},
                 "inner": [{}, {"id": "h", "kind": "CompoundStmt", "range": {"begin": {"offset": 7}}}]}
    ast = {"kind": "TranslationUnitDecl", "inner": [in_header, outer]}
    assert mrel.loop_blocks(ast, "a.c") == {20: {"i"}, 40: {"i", "n"}}
