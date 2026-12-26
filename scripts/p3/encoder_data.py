#!/usr/bin/env python3
"""Fixpoint-UniXcoder pretraining data, in the format of TRACED's run_pretrain_traced.py, from Phase 2 facts.

    scripts/p3/encoder_data.py --programs data/p2/tasks/programs.jsonl --facts-root data/p2/codenet/facts \\
        [--mopsa-root data/p2/codenet/mopsa] [--pdg-root data/p3/pdg] --out data/p3/encoder --jobs 12

Writes train.json and valid.json, one JSON object per line: TRACED's script needs the .json extension.

TRACED labels each word of `src_seq` (the code, one space between C tokens) with three parallel sequences, `##` for
no label: the variable kind, the value type and a quantized value observed in one execution. The same three come
here from Eva instead of a trace. The value type and variable kind are the C type of the lval. The quantized value
covers Eva's set of values on every execution, so it uses TRACED's categories where a set fits them and adds
categories for sets that span several.

Three more sequences hold facts no single execution gives:
- reach_seq: whether a statement line can ever run;
- branch_seq: the feasible outcomes of a condition;
- rte_seq: whether a runtime check is proved (Eva valid, or MOPSA safe for every check of its kind on the line, for the
  kinds of tasks.MOPSA_PROVES) or may fail.

They label the first token of the line, skipping a leading `}`. `entry_variables` is empty: static facts hold for
every input. Programs are split by problem, with 95 held out as in TRACED.

With --pdg-root (the dependence plugin's output, frama_c/pdg, one <problem>/<submission>.jsonl per program), four
more fields hold statement-level dependencies for the pairwise objectives (scripts/p3/pretrain.py):
- line_seq: the source line of each word;
- dep_lines: the statement lines, the lines of the program's own file with a statement in Frama-C's PDG;
- ctrl_pairs and data_pairs: `line:depends_on` pairs between distinct statement lines, from the plugin's `ctrl` and
  `prog_data` (data dependence through the program's own memory, not through libc's state).
A program without a dependence file gets empty dep_lines and pairs. card.json counts lines and pairs before the
truncation at pretraining's --max_seq_length, so they overstate what is trained on long programs.

Only facts with a reason to be asked get a label, under the rules of `fixpoint.meaning` that select the Phase 2
questions (value ranges, reachability, branches, runtime errors). The others get `##`: for example the counter of a
`for` at its own header, a named constant, or a line that runs whenever the line before it does. The variable kind
and the value type label every occurrence with a value fact, as in TRACED.
"""

import argparse
import bisect
import importlib.util
import concurrent.futures
import json
import random
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from fixpoint import meaning  # noqa: E402
from fixpoint import tasks as taskgen  # noqa: E402

_spec = importlib.util.spec_from_file_location("build_tasks", ROOT / "scripts/p2/build_tasks.py")
build_tasks = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(build_tasks)

TOKEN = re.compile(r"""//[^\n]*|/\*.*?\*/|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|[A-Za-z_]\w*|\.?\d(?:[\w.]|[eEpP][+-])*"""
                   r"""|\.\.\.|->|\+\+|--|<<=?|>>=?|[<>!=]=|&&|\|\||[-+*/%&|^]=|##|\S""", re.S)
INT_RANGES = {(lo, hi) for bits in (8, 16, 32, 64) for lo, hi in ((-(2 ** (bits - 1)), 2 ** (bits - 1) - 1),
                                                                  (0, 2 ** bits - 1))}
FLOAT_MAX = 3.0e38  # a bound at or past FLT_MAX: Eva knows nothing about the float
LETTERS = [(65, 90), (97, 122)]
INT_TYPES = {"int", "long", "short", "unsigned", "signed", "size_t", "ssize_t", "ptrdiff_t", "intptr_t", "uintptr_t"}


def tokens(source: str) -> list[tuple[str, int]]:
    """C tokens with their line (comments dropped); whitespace inside literals is deleted, as in TRACED's fine-tuning data."""
    newlines = [i for i, c in enumerate(source) if c == "\n"]
    out = []
    for m in TOKEN.finditer(source):
        text = m.group()
        if text.startswith(("//", "/*")):
            continue
        out.append((re.sub(r"\s", "", text), bisect.bisect_right(newlines, m.start()) + 1))
    return out


def var_kind(ctype: str) -> str | None:
    if "[" in ctype or "(*)" in ctype:
        return "array"
    if "*" in ctype:
        return "pointer"
    return "basic_type" if value_type(ctype) else None


def value_type(ctype: str) -> str | None:
    words = set(re.sub(r"[*\[\]()0-9]", " ", ctype).split()) - {"const", "volatile", "struct", "restrict"}
    if "char" in words:
        return "char"
    if "double" in words:
        return "double"
    if "float" in words:
        return "float"
    if "_Bool" in words or "bool" in words:
        return "bool"
    if "void" in words and "*" in ctype:
        return "void"
    if words and (words <= INT_TYPES | {"long"} or any(w.endswith("_t") for w in words) and len(words) == 1):
        return "int"
    return None


def quantize(parsed: dict, vtype: str | None) -> str | None:
    """A category for Eva's set of values, or None when Eva gives no usable set."""
    shape = parsed.get("shape")
    if shape == "pointer":
        if parsed.get("targets") == ["NULL"]:
            return "NULL"
        return "UNKNOWN" if parsed.get("may_be_null") else "NOT_NULL"
    if shape == "other":
        return "UNBOUNDED"
    if shape not in ("int_set", "int_interval", "float"):
        return None
    lo, hi = parsed.get("min"), parsed.get("max")
    if lo is None or hi is None or (lo, hi) in INT_RANGES or (shape == "float" and max(-lo, hi) >= FLOAT_MAX):
        return "UNBOUNDED"
    if vtype == "char":
        if all(any(a <= v <= b for a, b in LETTERS) for v in (lo, hi)) and (hi <= 90 or lo >= 97):
            return "ALPHA"
        if not any(lo <= b and a <= hi for a, b in LETTERS):
            return "NOT_ALPHA"
    if vtype == "bool" and lo == hi:
        return "TRUE" if lo else "FALSE"
    if lo == hi:
        return "ZERO" if lo == 0 else "CONSTANT"
    if lo > 0:
        return "POSITIVE"
    if hi < 0:
        return "NEGATIVE"
    if lo == 0:
        return "NON_NEGATIVE"
    if hi == 0:
        return "NON_POSITIVE"
    return "BOTH_SIGNS"


def branch(conditions: list[dict]) -> str | None:
    kinds = {("BOTH" if c["can_be_true"] and c["can_be_false"] else "ONLY_TRUE" if c["can_be_true"] else
              "ONLY_FALSE" if c["can_be_false"] else "NEITHER") for c in conditions}
    return kinds.pop() if len(kinds) == 1 else None  # a line whose conditions disagree gets no label


def reasoned(facts: list[dict], entry: str, max_lines: int) -> list[dict]:
    """The Phase 2 questions of the program that have a reason to be asked (build_tasks without the cap)."""
    context = taskgen.Context(facts, max_lines)
    candidates = list(taskgen.candidates(facts, context, entry))
    # tasks.candidates asks value questions about integers only; float and pointer values go through the same rules.
    seen = set()
    for f in facts:
        parsed = f.get("parsed")
        if f["kind"] != "value" or f.get("when") != "before" or not isinstance(parsed, dict) \
                or parsed.get("shape") not in ("float", "pointer", "other") or not context.visible(f, f["lval"]):
            continue
        key = (f["function"], f["line"], f["lval"])
        if key in seen:
            continue
        seen.add(key)
        question = (f"Consider every possible execution of the program. Just before line {f['line']} executes, "
                    f"which values can `{f['lval']}` hold?")
        candidates.append(taskgen.task(f, "value_range", taskgen.prompt(context, f, entry, question, "range"),
                                       "range", f["value"], certain=False))
    kept, _ = meaning.select(build_tasks.clean(candidates, facts))
    return kept


def dependence_fields(rows: list[dict], source_name: str) -> dict:
    """The statement lines and their ctrl and data (`prog_data`) pairs, from the dependence plugin's rows."""
    own = [r for r in rows if r.get("fact") == "dependence" and Path(r["file"]).name == source_name]
    lines = {r["line"] for r in own}
    pairs = {kind: sorted({(r["line"], dep) for r in own for _, dep in r[field] if dep != r["line"] and dep in lines})
             for kind, field in (("ctrl", "ctrl"), ("data", "prog_data"))}
    return {"dep_lines": " ".join(map(str, sorted(lines))),
            **{f"{kind}_pairs": " ".join(f"{a}:{b}" for a, b in p) for kind, p in pairs.items()}}


def example(facts: list[dict], entry: str = "main", max_lines: int = 500, deps: list[dict] | None = None) -> dict | None:
    """One program's words and labels; `facts` include MOPSA's checks, which tasks.candidates reads. With `deps`,
    the dependence plugin's rows, also the dependence fields."""
    source_path = next((f["path"] for f in facts if f.get("path")), None)
    if source_path is None:
        return None
    toks = tokens(Path(source_path).read_text(errors="replace"))
    by_id = {f["id"]: f for f in facts if "id" in f}
    asked: dict[str, set] = defaultdict(set)
    reach, conds, rte_line = {}, defaultdict(list), defaultdict(list)
    for item in reasoned(facts, entry, max_lines):
        fact, line = by_id.get(item["fact"]), item["line"]
        if item["family"] == "value_range" and fact:
            asked["value"].add((line, fact["lval"]))
        elif item["family"] == "reachability":
            reach[line] = item["answer"]
        elif item["family"] == "branch" and fact:
            conds[line].append(fact)
        elif item["family"] == "runtime_error":
            rte_line[line].append(item["answer"] is False)  # the answer to "can it fail?"
    values: dict[tuple[int, str], set] = defaultdict(set)
    known: set[str] = set()
    for f in facts:
        if f["kind"] == "value" and f.get("when") == "before" and isinstance(f.get("parsed"), dict):
            ctype = f.get("type") or ""
            known.add(f["lval"])
            value = quantize(f["parsed"], value_type(ctype)) if (f["line"], f["lval"]) in asked["value"] else None
            values[(f["line"], f["lval"])].add((var_kind(ctype), value_type(ctype), value))

    seqs = {k: [] for k in ("src_seq", "var_type_seq", "value_type_seq", "abstract_value_seq",
                            "reach_seq", "branch_seq", "rte_seq")}
    first_seen: set[int] = set()
    for text, line in toks:
        labels = values.get((line, text))
        kind = vtype = value = None
        if labels and len(labels) == 1:  # one lval per line and name; several facts that disagree give no label
            kind, vtype, value = next(iter(labels))
        elif not labels and text in known and reach.get(line) is False:
            value = "NOT_REACHED"
        head = line not in first_seen and text != "}"
        if head:
            first_seen.add(line)
        r = ("REACHABLE" if reach[line] else "UNREACHABLE") if head and line in reach else None
        b = branch(conds[line]) if head and line in conds else None
        e = ("PROVED" if all(rte_line[line]) else "MAY_FAIL") if head and line in rte_line else None
        for key, label in (("src_seq", text), ("var_type_seq", kind), ("value_type_seq", vtype),
                           ("abstract_value_seq", value), ("reach_seq", r), ("branch_seq", b), ("rte_seq", e)):
            seqs[key].append(label or "##")
    item = {"entry_variables": "", **{k: " ".join(v) for k, v in seqs.items()}}
    if deps is not None:
        item["line_seq"] = " ".join(str(line) for _, line in toks)
        item.update(dependence_fields(deps, Path(source_path).name))
    return item


def build(row: dict, facts_root: str, mopsa_root: str | None, pdg_root: str | None = None) -> dict | None:
    folder = Path(facts_root) / row["problem_id"] / row["submission_id"]
    facts = [json.loads(x) for x in (folder / "facts.jsonl").read_text().splitlines()]
    entry = json.loads((folder / "summary.json").read_text()).get("main", "main")
    checks_file = Path(mopsa_root) / row["problem_id"] / row["submission_id"] / "checks.json" if mopsa_root else None
    checks = json.loads(checks_file.read_text()) if checks_file and checks_file.is_file() else []
    deps = None
    if pdg_root:
        deps_file = Path(pdg_root) / row["problem_id"] / f"{row['submission_id']}.jsonl"
        deps = [json.loads(x) for x in deps_file.read_text().splitlines()] if deps_file.is_file() else []
    item = example(facts + checks, entry, deps=deps)
    return {"problem_id": row["problem_id"], "submission_id": row["submission_id"], **item} if item else None


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--programs", type=Path, required=True, help="programs.jsonl of build_tasks.py")
    parser.add_argument("--facts-root", type=Path, required=True)
    parser.add_argument("--mopsa-root", type=Path)
    parser.add_argument("--pdg-root", type=Path, help="the dependence plugin's output, for the pairwise fields")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--held-out", type=int, default=95, help="validation problems (TRACED: 95)")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--jobs", type=int, default=8)
    args = parser.parse_args()
    rows = [json.loads(x) for x in args.programs.read_text().splitlines() if x.strip()]
    rows = [r for r in rows if r["status"] == "ok"]
    problems = sorted({r["problem_id"] for r in rows})
    held = set(random.Random(args.seed).sample(problems, args.held_out))
    args.out.mkdir(parents=True, exist_ok=True)
    counts: dict[str, Counter] = defaultdict(Counter)
    written = Counter()
    with concurrent.futures.ProcessPoolExecutor(args.jobs) as pool, \
            (args.out / "train.json").open("w") as train, (args.out / "valid.json").open("w") as valid:
        mopsa_root = str(args.mopsa_root) if args.mopsa_root else None
        pdg_root = str(args.pdg_root) if args.pdg_root else None
        for item in pool.map(build, rows, [str(args.facts_root)] * len(rows), [mopsa_root] * len(rows),
                             [pdg_root] * len(rows), chunksize=64):
            if item is None:
                written["no_source"] += 1
                continue
            split = "valid" if item["problem_id"] in held else "train"
            (valid if split == "valid" else train).write(json.dumps(item) + "\n")
            written[split] += 1
            for key in ("var_type_seq", "value_type_seq", "abstract_value_seq", "reach_seq", "branch_seq", "rte_seq"):
                counts[key].update(label for label in item[key].split() if label != "##")
            counts["words"]["all"] += item["src_seq"].count(" ") + 1
            if pdg_root:
                counts["dependence"]["programs_without_lines"] += not item["dep_lines"]
                counts["dependence"]["lines"] += len(item["dep_lines"].split())
                for kind in ("ctrl", "data"):
                    counts["dependence"][f"{kind}_pairs"] += len(item[f"{kind}_pairs"].split())
    card = {"programs": dict(written), "held_out_problems": sorted(held), "mopsa_root": mopsa_root, "pdg_root": pdg_root,
            "labels": {k: dict(v.most_common()) for k, v in counts.items()}}
    (args.out / "card.json").write_text(json.dumps(card, indent=2) + "\n")
    print(json.dumps({k: v for k, v in card.items() if k != "held_out_problems"}, indent=2))


if __name__ == "__main__":
    main()
