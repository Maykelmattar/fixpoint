#!/usr/bin/env python3
"""Measure pointer-target labels from Phase 2's Eva `address` facts on a sample of the corpus: coverage and kinds.

    scripts/p3/pointer_targets_probe.py --corpus data/p2/codenet --n 5000 --out <summary.json>

An `address` fact gives an lvalue Eva evaluated at a line and the memory bases it may designate. A pointer-target label
links an occurrence of a pointer variable to the variables it may point to, so only lvalues read through a pointer
count: CIL prints `p[i]` for a pointer `p` as `*(p + i)`, and keeps `a[i]` for an array `a`, so the lvalue starts with
`*` or contains `->`. The pointer is the lvalue's first identifier, and it must be a source identifier (CIL's
temporaries are skipped). Its targets are classified:
- `variable`: a variable of the program, named in the source (CIL's renaming suffix `_N` removed if needed);
- `same_name`: a variable with the pointer's own name (an array parameter `int n[]` given the caller's `n`), which
  a name match would guess;
- `heap`: a `malloc`-family block, named by its call's line (`__malloc_main_l14`);
- `other`: string literals, libc variables and anything else.
A fact is informative when it has a `variable` or `heap` target, and non-trivial when a name match in the source
cannot give it: a `variable` target the source does not assign to the pointer (`p = buf`), or a `heap` block whose
allocation line does not name it (`p = malloc(...)`; a variable-length array is lowered to an allocation too).
It is `via_parameter` when the pointer is a parameter
of the function the access is in, so its targets come from the callers: a name match in the function cannot find
them. Facts are counted once per (line, pointer, target set).
"""

import argparse
import collections
import json
import random
import re
from pathlib import Path

IDENT = re.compile(r"[A-Za-z_]\w*")
CAST = re.compile(r"\(\s*(?:const\s+|unsigned\s+|signed\s+|struct\s+|union\s+|enum\s+)*[A-Za-z_]\w*(?:\s+\w+)*\s*\*+\s*\)")
TARGETS = re.compile(r"\{\{(.*)\}\}", re.S)
HEAP = re.compile(r"^__(?:malloc|calloc|realloc|alloc)\w*_l(\d+)(?:_\d+)?$")
SUFFIX = re.compile(r"^(.*)_\d+$")


def pointer(lval: str) -> str | None:
    """The pointer an lvalue is read through, or None for a direct variable or array access."""
    if not (lval.lstrip("(").startswith("*") or "->" in lval):
        return None
    match = IDENT.search(CAST.sub("", lval))
    return match.group(0) if match else None


def bases(targets: str) -> list[str]:
    match = TARGETS.search(targets)
    if not match:
        return []
    return [part.split("->")[0].strip() for part in match.group(1).split(";") if "->" in part]


def source_name(name: str, idents: set[str], functions: set[str] = frozenset()) -> str | None:
    """The source identifier behind a CIL or Eva name: CIL renames shadowed locals `x_0` and static locals
    `<function>_x`."""
    if name in idents:
        return name
    match = SUFFIX.match(name)
    if match and match.group(1) in idents:
        return match.group(1)
    for function in functions:
        if name.startswith(function + "_") and (rest := name[len(function) + 1:]) in idents:
            return rest
    return None


def classify(base: str, ptr: str, idents: set[str], functions: set[str] = frozenset()) -> str:
    if HEAP.match(base):
        return "heap"
    name = source_name(base, idents, functions)
    if name is None or base.startswith("__fc_"):
        return "other"
    return "same_name" if name == source_name(ptr, idents) else "variable"


def program(facts: Path) -> dict:
    rows = [json.loads(line) for line in facts.read_text().splitlines()]
    address = [r for r in rows if r.get("kind") == "address"]
    if not address:
        return {"address": 0, "through_pointer": 0, "facts": [], "lines": 0}
    source = Path(address[0]["path"]).read_text(errors="replace")
    idents = set(IDENT.findall(source))
    functions = {r["function"] for r in rows if r.get("function")}
    lines = source.split("\n")
    # Each function's parameters: the identifiers of its header, from its definition line to the body's `{`.
    params = {}
    for r in rows:
        if r.get("kind") == "function" and Path(r["file"]).name == Path(r["path"]).name:
            header = "\n".join(lines[r["line"] - 1:r["line"] + 4]).split("{")[0]
            params[r["function"]] = set(IDENT.findall(header.split("(", 1)[1])) if "(" in header else set()
    seen = set()
    for r in address:
        ptr = pointer(r["lval"])
        # A pointer that is not a source identifier is a CIL temporary (`*p++` reads through `tmp`).
        if ptr is None or source_name(ptr, idents) is None or Path(r["file"]).name != Path(r["path"]).name:
            continue
        kinds = tuple(sorted(classify(b, ptr, idents, functions) for b in bases(r["targets"])))
        via_parameter = source_name(ptr, idents) in params.get(r["function"], set())
        # A heap target whose allocation line names the pointer (`p = malloc(...)`) can be read off the source.
        name = re.compile(rf"\b{re.escape(source_name(ptr, idents))}\b")
        heap_lines = [int(m.group(1)) for b in bases(r["targets"]) if (m := HEAP.match(b))]
        heap_named = bool(heap_lines) and all(line <= len(lines) and name.search(lines[line - 1]) for line in heap_lines)
        # CIL lowers a variable-length array `int a[n]` to an allocation too: its line has no allocation call.
        vla = bool(heap_lines) and all(line <= len(lines) and "alloc" not in lines[line - 1] for line in heap_lines)
        # Likewise a variable target the source assigns to the pointer (`p = buf`, `pt = &start`, `int *p = &x`).
        targets_named = {source_name(b, idents, functions) for b in bases(r["targets"])
                         if classify(b, ptr, idents, functions) == "variable"}
        assigned = bool(targets_named) and all(
            re.search(rf"\b{re.escape(source_name(ptr, idents))}\s*=(?!=)[^;]*\b{re.escape(t)}\b", source)
            for t in targets_named)
        non_trivial = ("variable" in kinds and not assigned) or ("heap" in kinds and not heap_named)
        seen.add((r["line"], ptr, tuple(sorted(bases(r["targets"]))), kinds, via_parameter, heap_named, vla,
                  assigned, non_trivial))
    return {"address": len(address), "through_pointer": len(seen),
            "facts": [{"line": line, "kinds": list(kinds), "n_targets": len(targets), "via_parameter": via,
                       "heap_named": named, "vla": vla, "variable_assigned": assigned, "non_trivial": nt}
                      for line, _, targets, kinds, via, named, vla, assigned, nt in seen],
            "lines": len({r["line"] for r in address})}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--corpus", type=Path, required=True, help="the Phase 2 corpus (facts/)")
    parser.add_argument("--n", type=int, default=5000)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    done = sorted(args.corpus.glob("facts/*/*/facts.jsonl"))
    sample = random.Random(args.seed).sample(done, args.n)
    results = [program(f) for f in sample]
    facts = [f for r in results for f in r["facts"]]
    kinds = collections.Counter(k for f in facts for k in set(f["kinds"]))
    informative = [f for f in facts if {"variable", "heap"} & set(f["kinds"])]
    summary = {
        "programs": len(results),
        "programs_with_address_facts": sum(r["address"] > 0 for r in results),
        "address_facts": sum(r["address"] for r in results),
        "through_pointer_facts": len(facts),
        "facts_with_target_kind": dict(kinds),
        "informative_facts": len(informative),
        "informative_with_variable": sum("variable" in f["kinds"] for f in informative),
        "informative_with_heap_only": sum(set(f["kinds"]) <= {"heap", "other", "same_name"} and "heap" in f["kinds"]
                                          for f in informative),
        "heap_named_on_allocation_line": sum(f["heap_named"] for f in facts if "heap" in f["kinds"]),
        "heap_vla": sum(f["vla"] for f in facts if "heap" in f["kinds"]),
        "variable_assigned_in_source": sum(f["variable_assigned"] for f in facts),
        # Not readable off the source: a variable target the source does not assign to the pointer, or a heap block
        # whose allocation line does not name it.
        "non_trivial": sum(f["non_trivial"] for f in facts),
        "programs_with_non_trivial": sum(any(f["non_trivial"] for f in r["facts"]) for r in results),
        "non_trivial_via_parameter": sum(f["non_trivial"] and f["via_parameter"] for f in facts),
        "programs_with_non_trivial_via_parameter": sum(any(f["non_trivial"] and f["via_parameter"] for f in r["facts"])
                                                       for r in results),
        "programs_with_via_parameter": sum(any(f["via_parameter"] for f in r["facts"]) for r in results),
        "informative_via_parameter": sum(f["via_parameter"] for f in informative),
        "variable_via_parameter": sum(f["via_parameter"] and "variable" in f["kinds"] for f in informative),
        "informative_with_several_targets": sum(f["n_targets"] > 1 for f in informative),
        "programs_with_informative": sum(any({"variable", "heap"} & set(f["kinds"]) for f in r["facts"])
                                         for r in results),
        "no_targets": sum(not f["kinds"] for f in facts),
    }
    args.out.write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
