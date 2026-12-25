#!/usr/bin/env python3
"""Measure MOPSA's relational invariants at loop heads on a sample of the Phase 2 programs: how many loops get a
relation between variables that their intervals do not already give, and at what cost.

    scripts/p3/mopsa_relational_probe.py --corpus data/p2/codenet --n 200 --jobs 3 --out <dir>

Programs are sampled from those with Phase 2 facts and a sound Phase 2 MOPSA run. Each loop whose body is a block gets
`{ void _mopsa_print(void); _mopsa_print(); }` right after its `{`, on the same line, so line numbers stay put (clang's
AST finds the blocks). MOPSA runs with its packed relational configuration (c/cell-pack-rel-itv.json: linear
relations within each function's variables, plus intervals) and prints its state at each of those points, once per
abstract iteration and calling context.

A relation counts only when every non-bottom state printed at that loop implies it (z3, over the reals). Together the
prints cover every iteration and context: MOPSA prints the unrolled first iteration apart from its stable invariant,
and each calling context apart. So a kept relation holds at every visit, and prints of intermediate iterations can
only drop relations, never add one. A relation is "new" when the intervals of the last printed state do not imply it.
Only relations between two or more program variables count (not MOPSA's auxiliary cells such as offset(p)). A run
with any MOPSA assumption counts as unsound and gives no relations. Writes <out>/results.jsonl and prints a summary.
"""

import argparse
import concurrent.futures
import json
import os
import random
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from fixpoint import mopsa  # noqa: E402
from fixpoint.spec import Target  # noqa: E402

CONFIG = "c/cell-pack-rel-itv.json"
PRINT = b"{ void _mopsa_print(void); _mopsa_print(); }"
CLANG = os.environ.get("CLANG", str(Path.home() / ".local/share/fixpoint-tools/env/bin/clang"))
Z3 = os.environ.get("Z3", str(Path.home() / ".local/share/fixpoint-tools/z3/z3-4.13.4-x64-glibc-2.35/bin/z3"))
VAR = r"[A-Za-z_@][^\s:,{}]*:[^\s:,{}]+:\d+\.\d+-(?:\d+\.)?\d+"
TERM = re.compile(rf"\s*([+-])?\s*(\d+(?:\.\d+)?(?:/\d+)?)?\s*({VAR})?\s*")
OPS = ("≤", "≥", "=", "<", ">")


def names(node) -> set[str]:
    """The variables an expression reads (clang DeclRefExpr names)."""
    out, stack = set(), [node]
    while stack:
        n = stack.pop()
        if isinstance(n, dict):
            if n.get("kind") == "DeclRefExpr" and (decl := n.get("referencedDecl", {})).get("kind") in (
                    "VarDecl", "ParmVarDecl"):
                out.add(decl.get("name"))
            stack.extend(n.get("inner") or [])
    return out


def loop_blocks(ast: dict, source: str) -> dict[int, set[str]]:
    """{byte offset of the `{`: variables of the loop's header and of every enclosing loop's header} for every for,
    while and do body that is a block in `source` itself (not a header or a macro). A header is a for's init,
    condition and increment, or a while's or do's condition. Clang's JSON prints a location's file only when it changes, so the walk keeps the current file."""
    state = {"file": None}
    bodies, found = {}, {}

    def loc(d):
        if not isinstance(d, dict):
            return None
        if "spellingLoc" in d:  # from a macro: never instrumented
            loc(d["spellingLoc"])
            loc(d.get("expansionLoc"))
            return None
        if "offset" in d:
            state["file"] = d.get("file", state["file"])
            return state["file"], d["offset"]
        return None

    def walk(node, enclosing=frozenset()):
        kind, inner = node.get("kind"), node.get("inner") or []
        if kind in ("ForStmt", "WhileStmt") and inner:
            enclosing = enclosing | set().union(*map(names, inner[:-1]))
            bodies[inner[-1].get("id")] = enclosing
        elif kind == "DoStmt" and inner:
            enclosing = enclosing | set().union(*map(names, inner[1:]))
            bodies[inner[0].get("id")] = enclosing
        loc(node.get("loc"))
        rng = node.get("range") or {}
        begin = loc(rng.get("begin"))
        loc(rng.get("end"))
        if kind == "CompoundStmt" and node.get("id") in bodies and begin and begin[0] == source:
            found[begin[1]] = bodies[node["id"]]
        for child in inner:
            walk(child, enclosing)

    walk(ast)
    return found


def linear(side: str) -> dict | None:
    """'2x:f.c:1.2-3 + y:f.c:4.5-6 - 3' -> {var: coeff, '': const}; None when the text is not a linear sum."""
    out, pos, side = {}, 0, side.strip()
    while pos < len(side):
        m = TERM.match(side, pos)
        if not m or m.end() == pos or not (m.group(2) or m.group(3)):
            return None
        coeff = Fraction(m.group(2)) if m.group(2) else Fraction(1)
        coeff = -coeff if m.group(1) == "-" else coeff
        out[m.group(3) or ""] = out.get(m.group(3) or "", 0) + coeff
        pos = m.end()
    return out


def constraint(text: str):
    """'s = 2i + 2' -> (lhs - rhs as {var: coeff}, op), or None."""
    for op in OPS:
        if op in text:
            left, _, right = text.partition(op)
            a, b = linear(left), linear(right)
            if a is None or b is None:
                return None
            for var, c in b.items():
                a[var] = a.get(var, 0) - c
            return {v: c for v, c in a.items() if c != 0}, op
    return None


def states(log: str, file: str) -> dict[tuple[int, int], list[dict]]:
    """Every state printed at each (line, column, 0-based as MOPSA prints it) of the file named `file`: {"bottom", "relations": [text], "intervals": {var: (lo,
    hi)}}. The packed configuration prints one numeric-relations block per pack."""
    out, cur, section, wrapped = {}, None, None, None
    header = re.compile(rf"^(?:\S*/)?{re.escape(file)}:(\d+)\.(\d+)-")
    for line in log.splitlines():
        if m := header.match(line):
            cur = {"bottom": False, "relations": [], "intervals": {}}
            out.setdefault((int(m.group(1)), int(m.group(2))), []).append(cur)
            section = None
            continue
        if cur is None:
            continue
        text = line.strip()
        if text == "⊥" and not cur["relations"] and not cur["intervals"]:
            cur["bottom"] = True
        if line.startswith("      ") and not line.startswith("       "):  # a top-level component of the state
            section = "rel" if text.startswith("numeric-relations") else "itv" if text.startswith("float-itv") else None
            text = text.partition(":")[2] if section else ""
        if section == "rel":
            for part in text.strip(" {},").split(","):
                if part.strip() and part.strip() not in ("⊤", "⊥"):
                    cur["relations"].append(part.strip(" {}"))
        elif section == "itv" and ("⇀" in text or (wrapped and text.startswith("["))):
            # MOPSA wraps a long `var ⇀` and puts its `[lo,hi]` on the next line.
            var, _, bounds = text.partition("⇀") if "⇀" in text else (wrapped, "", text)
            wrapped = var if not bounds.strip(" ,") else None
            if wrapped is None:
                lo, _, hi = bounds.strip(" ,[]").partition(",")
                cur["intervals"][var.strip()] = (lo.strip(), hi.strip())
    return out


def literal(c: Fraction) -> str:
    """SMT-LIB has no negative literals: -3/2 is (- (/ 3 2))."""
    a = abs(c)
    text = str(a.numerator) if a.denominator == 1 else f"(/ {a.numerator} {a.denominator})"
    return f"(- {text})" if c < 0 else text


def smt_terms(expr: dict, names: dict) -> str:
    parts = []
    for var, c in expr.items():
        num = literal(Fraction(c))
        parts.append(num if var == "" else f"(* {num} {names.setdefault(var, f'v{len(names)}')})")
    return f"(+ 0 {' '.join(parts)})"


def smt(con, names: dict) -> str:
    expr, op = con
    rel = {"≤": "<=", "≥": ">=", "=": "=", "<": "<", ">": ">"}[op]
    return f"({rel} {smt_terms(expr, names)} 0)"


def bound(text: str):
    try:
        return Fraction(text)
    except ValueError:
        return None  # -oo, +oo, inf...


def facts(state: dict, names: dict, relations: bool = True) -> list[str]:
    out = []
    if relations:
        for text in state["relations"]:
            if (con := constraint(text)) is not None:
                out.append(smt(con, names))
    for var, (lo, hi) in state["intervals"].items():
        if not re.fullmatch(VAR, var):
            continue
        for b, op in ((bound(lo), "≥"), (bound(hi), "≤")):
            if b is not None:
                out.append(smt(({var: Fraction(1), "": -b}, op), names))
    return out


def implied(queries: list[tuple[list[str], str]], names: dict) -> list[bool]:
    """For each (facts, goal): do the facts imply the goal over the reals? One z3 process for all of them."""
    if not queries:
        return []
    lines = [f"(declare-const {n} Real)" for n in names.values()]
    for hyp, goal in queries:
        lines += ["(push)", *[f"(assert {h})" for h in hyp], f"(assert (not {goal}))", "(check-sat)", "(pop)"]
    result = subprocess.run([Z3, "-in", "-smt2"], input="\n".join(lines), capture_output=True, text=True,
                            timeout=600)
    answers = result.stdout.split()
    if len(answers) != len(queries) or set(answers) - {"sat", "unsat", "unknown"}:
        raise RuntimeError(f"z3: {result.stdout[:200]} {result.stderr[:200]}")
    return [a == "unsat" for a in answers]


def program_var(var: str) -> bool:
    name = var.split(":")[0]
    return "(" not in name and not name.startswith("@")


def run(spec: str, timeout: float) -> dict:
    target = Target.load(Path(spec))
    sources = [s for s in target.sources if ".frama-c" not in s.parts]
    if len(sources) != 1:
        return {"spec": spec, "error": f"{len(sources)} sources"}
    src = sources[0]
    flags = [f for f in target.cpp_args if f.startswith(("-I", "-D", "-U", "-include", "-std"))]
    triple = mopsa.TRIPLES.get(target.machdep)
    # MOPSA's front-end accepts C89 implicit declarations (as Phase 2 did); clang 18 rejects them by default.
    clang = [CLANG, "-fsyntax-only", "-Wno-error=implicit-function-declaration", "-Wno-error=implicit-int",
             "-Wno-error=int-conversion", "-Xclang", "-ast-dump=json", *flags, *([f"--target={triple}"] if triple else []),
             str(src)]
    dumped = subprocess.run(clang, capture_output=True, text=True, timeout=120)
    if dumped.returncode != 0:
        return {"spec": spec, "error": "clang: " + dumped.stderr.strip()[-300:]}
    code = src.read_bytes()
    headers = {o: h for o, h in loop_blocks(json.loads(dumped.stdout), str(src)).items() if code[o:o + 1] == b"{"}
    blocks = sorted(headers)
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / src.name
        out = code
        for offset in sorted(blocks, reverse=True):
            out = out[:offset + 1] + PRINT + out[offset + 1:]
        copy.write_bytes(out)
        prints = {}  # (line, column) of each inserted call -> the loop's line
        shift = 0
        for offset in blocks:
            before = out[:offset + 1 + shift]
            line = before.count(b"\n") + 1
            column = len(before) - (before.rfind(b"\n") + 1) + PRINT.index(b"_mopsa_print();")  # 0-based
            prints[(line, column)] = headers[offset]
            shift += len(PRINT)
        args = [mopsa.mopsa(), f"-config={CONFIG}", f"-c-entry={target.main}", "-I", str(src.parent)]
        if triple:
            args.append(f"-target-triple={triple}")
        for flag in target.cpp_args:
            if flag.startswith("-I"):
                args += ["-I", flag[2:]]
            elif flag.startswith(("-D", "-U", "-include", "-std")):
                args.append(f"-ccopt={flag}")
        log = Path(tmp) / "log.txt"
        start = time.monotonic()
        try:
            with log.open("w") as f:
                mopsa.run_group([*args, str(copy)], f, timeout)
        except subprocess.TimeoutExpired:
            return {"spec": spec, "error": "timeout", "seconds": timeout, "loops": len(blocks)}
        seconds = time.monotonic() - start
        text = log.read_text(errors="replace")
    if "Analysis terminated successfully" not in text:
        return {"spec": spec, "error": "mopsa: " + text.strip()[-300:], "seconds": seconds, "loops": len(blocks)}
    if re.search(r"^\d+ assumptions?:", text, re.M):
        return {"spec": spec, "error": "unsound", "seconds": seconds, "loops": len(blocks)}
    found = states(text, src.name)
    names, queries, owners = {}, [], []
    for at in prints:
        printed = [s for s in found.get(at, []) if not s["bottom"]]
        if not printed:
            continue
        last = printed[-1]
        for rel in last["relations"]:
            con = constraint(rel)
            vars_ = [v for v in con[0] if v] if con else []
            if con is None or sum(map(program_var, vars_)) < 2:
                continue
            goal = smt(con, names)
            for s in printed:
                queries.append((facts(s, names), goal))
                owners.append((at, rel, "holds"))
            queries.append((facts(last, names, relations=False), goal))
            owners.append((at, rel, "by_intervals"))
    answers = implied(queries, names)
    verdict = {}
    for (at, rel, kind), ok in zip(owners, answers):
        entry = verdict.setdefault((at, rel), {"holds": True, "by_intervals": False})
        if kind == "holds":
            entry["holds"] &= ok
        else:
            entry["by_intervals"] = ok
    kept = {k: v for k, v in verdict.items() if v["holds"]}
    new = [k for k, v in kept.items() if not v["by_intervals"]]
    # A relation among only the variables of this loop's or an enclosing loop's header mostly restates a guard
    # (i < n): the source shows it.
    beyond = [(at, rel) for at, rel in new if not {v.split(":")[0] for v in constraint(rel)[0] if v} <= prints[at]]
    reached = sum(any(not s["bottom"] for s in found.get(at, [])) for at in prints)
    strip = re.compile(r":[^\s:,{}]+:\d+\.\d+-(?:\d+\.)?\d+")
    return {"spec": spec, "error": None, "seconds": seconds, "loops": len(blocks), "reached": reached,
            "relations": len(kept), "new": len(new),
            "loops_with_new": len({at for at, _ in new}),
            "equalities": sum("=" in rel and "≤" not in rel and "≥" not in rel for _, rel in new),
            "beyond_guard": len(beyond), "loops_with_beyond_guard": len({at for at, _ in beyond}),
            "examples": sorted({strip.sub("", rel) for _, rel in new})[:8],
            "beyond_examples": sorted({strip.sub("", rel) for _, rel in beyond})[:8]}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--corpus", type=Path, required=True, help="the Phase 2 corpus (specs/, facts/, mopsa/)")
    parser.add_argument("--n", type=int, default=200)
    parser.add_argument("--jobs", type=int, default=3)
    parser.add_argument("--timeout", type=float, default=120)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    for tool in (CLANG, Z3):
        if not shutil.which(tool):
            raise SystemExit(f"not found: {tool} (set CLANG or Z3)")
    done = sorted(p.parent for p in (args.corpus / "facts").glob("*/*/facts.jsonl")
                  if (args.corpus / "mopsa" / p.parent.parent.name / p.parent.name / "checks.json").is_file())
    sample = random.Random(args.seed).sample(done, args.n)
    with concurrent.futures.ProcessPoolExecutor(args.jobs) as pool:
        futures = [pool.submit(run, str(args.corpus / "specs" / d.parent.name / f"{d.name}.yaml"), args.timeout)
                   for d in sample]
        results = []
        for f in futures:
            try:
                results.append(f.result())
            except Exception as e:  # noqa: BLE001 - one program's failure is a result, not a crash
                results.append({"spec": None, "error": f"crash: {e!r}"[:300]})
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "results.jsonl").write_text("".join(json.dumps(r) + "\n" for r in results))
    ok = [r for r in results if r["error"] is None]
    loops = sum(r["reached"] for r in ok)
    errors = {}
    for r in results:
        if r["error"]:
            key = r["error"].split(":")[0]
            errors[key] = errors.get(key, 0) + 1
    summary = {
        "programs": len(results), "sound_runs": len(ok), "not_used": errors,
        "seconds_median": statistics.median(r["seconds"] for r in ok) if ok else None,
        "seconds_max": max((r["seconds"] for r in ok), default=None),
        "loops_instrumented": sum(r["loops"] for r in ok), "loops_reached": loops,
        "loops_with_new_relation": sum(r["loops_with_new"] for r in ok),
        "share_of_reached_loops_with_new_relation": round(sum(r["loops_with_new"] for r in ok) / max(loops, 1), 3),
        "programs_with_new_relation": sum(r["new"] > 0 for r in ok),
        "relations_kept": sum(r["relations"] for r in ok), "new_relations": sum(r["new"] for r in ok),
        "new_equalities": sum(r["equalities"] for r in ok),
        "beyond_guard_relations": sum(r["beyond_guard"] for r in ok),
        "loops_with_beyond_guard_relation": sum(r["loops_with_beyond_guard"] for r in ok),
        "share_of_reached_loops_with_beyond_guard": round(
            sum(r["loops_with_beyond_guard"] for r in ok) / max(loops, 1), 3),
    }
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
