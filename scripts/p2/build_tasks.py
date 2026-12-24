#!/usr/bin/env python3
"""Phase 2: turn the CodeNet Eva facts into balanced training tasks, with the plan's quality controls and a data card.

    uv run python scripts/p2/build_tasks.py --manifest data/p2/decontam/kept.jsonl \
        --facts-root data/p2/codenet/facts --out data/p2/tasks --jobs 12

Quality controls (docs/PLAN.md, Phase 2):
- programs whose extraction failed or left no facts are skipped;
- programs where Eva proved undefined behaviour on some reached statement (a property with status "Invalid or
  unreachable") are dropped: Eva cuts every path through it, so its "never executes" answers contradict real runs;
- programs whose share of dead statements exceeds --max-dead-ratio are dropped (Eva stopped early: the mini-gmp
  pattern);
- programs reading input with `%[...]` or `%Nc` (N > 1) in a scanf format are dropped: Frama-C's scanf model writes
  only the first character, so Eva's facts about the rest of the buffer are wrong (E1: every violation without an Eva
  alarm came from such a program);
- tasks come from `fixpoint.tasks` (the format of tasks/eval.jsonl); `fixpoint.meaning` keeps only the questions with
  a reason to be asked (each gets a `reason` field), then up to --max-per-family per program and family, certain
  answers first; yes/no and pair families are then balanced over the whole corpus with `tasks.balance` (no answer
  above --balance), the natural rates kept in balance.json.

Outputs in --out: tasks-NNNNN.jsonl (shuffled within each shard; loaders shuffle across shards), programs.jsonl
(per-program quality-control record), balance.json, build.json (settings and inputs) and data_card.{md,json}.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import os
import random
import re
import shutil
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

import yaml  # noqa: E402

from fixpoint import meaning  # noqa: E402
from fixpoint import tasks as taskgen  # noqa: E402

CHUNK = 1000
SCANF_CALL = re.compile(r"\b[fs]?scanf\s*\(([^;]*)")
UNMODELLED = re.compile(r"%(?:\d*\[|0*[2-9]\d*c|0*1\d+c)")  # conversions Frama-C's scanf model gets wrong


def unmodelled_scanf(source: str) -> bool:
    """A scanf-family call whose format has `%[...]` or `%Nc` (N > 1): Frama-C's model writes only one character."""
    return any(UNMODELLED.search(call.group(1)) for call in SCANF_CALL.finditer(source))


def invalid(status: str) -> bool:
    """Frama-C statuses where a property fails on every execution that reaches it (Eva then cuts those paths)."""
    return status.lower().startswith("invalid") or status == "Inconsistent"


def program_facts(facts_root: Path, row: dict) -> Path:
    return facts_root / row["problem_id"] / row["submission_id"] / "facts.jsonl"


def quality(facts: list[dict], max_dead_ratio: float) -> tuple[str, dict]:
    """("ok" or the reason to drop the program, measurements).

    Eva cuts every path on which a property fails. Its "never executes" answers then contradict real runs whenever the
    failure is benign in practice (an uninitialized read, a one-past-the-end access on the last iteration, a function
    falling off its end): such programs are dropped. A property that fails on every such path is "invalid"; one that
    fails only on some (the last loop iteration) stays "unknown", but if no execution gets past it the Nonterm plugin
    reports the statement, and accepted CodeNet programs terminate."""
    statements = [f for f in facts if f["kind"] == "statement"]
    dead = sum(not f["reachable"] for f in statements)
    ratio = dead / len(statements) if statements else 0.0
    bad = sorted({f["line"] for f in facts if f["kind"] == "property" and invalid(f["status"])})
    nonterm = sorted({f["line"] for f in facts if f["kind"] == "nonterm"})
    info = {"statements": len(statements), "dead_ratio": round(ratio, 4), "invalid_lines": bad, "nonterm_lines": nonterm}
    if not statements:
        return "no_statements", info
    if bad:
        return "invalid_property", info
    if nonterm:
        return "nonterm", info
    if ratio > max_dead_ratio:
        return "dead_ratio", info
    return "ok", info


def clean(generated: list[dict], facts: list[dict]) -> list[dict]:
    """Fix two quirks of `fixpoint.tasks` (left unchanged there: it also generated the frozen tasks/eval.jsonl).

    - reachability answers come from the first statement on the line: answer "yes" if any statement on it is reachable;
    - the same question can come from several facts (one check text for two arrays) with different answers: drop
      such questions, keep one copy of the others."""
    reachable = {}
    for f in facts:
        if f["kind"] == "statement":
            key = (f["function"], f["line"])
            reachable[key] = reachable.get(key, False) or f["reachable"]
    answers: dict[tuple, set[str]] = {}
    for item in generated:
        if item["family"] == "reachability":
            item["answer"] = reachable[(item["function"], item["line"])]
            item["certain"] = not item["answer"]
        answers.setdefault((item["family"], item["prompt"]), set()).add(json.dumps(item["answer"]))
    kept, seen = [], set()
    for item in generated:
        key = (item["family"], item["prompt"])
        if len(answers[key]) == 1 and key not in seen:
            seen.add(key)
            kept.append(item)
    return kept


def program_tasks(path: Path, facts: list[dict], args: dict) -> tuple[list[dict], dict]:
    """The questions of one program worth asking, at most --max-per-family per family, and the drops by rule.

    As `fixpoint.tasks.generate` for one target (same order: shuffled, certain answers first), but `clean` and
    `meaning.select` run before the per-family cap, so a program keeps up to the cap of questions with a reason."""
    entry = json.loads((path.parent / "summary.json").read_text()).get("main", "main")
    by_family: dict[str, list[dict]] = defaultdict(list)
    for item in taskgen.candidates(facts, taskgen.Context(facts, args["max_lines"]), entry):
        by_family[item["family"]].append(item)
    rng = random.Random(f"{args['seed']}:{facts[0]['target']}")
    ordered = []
    for items in by_family.values():
        rng.shuffle(items)
        items.sort(key=lambda item: not item["certain"])
        ordered.extend(items)
    kept, dropped = meaning.select(clean(ordered, facts))
    counts: Counter[str] = Counter()
    capped = []
    for item in kept:
        if counts[item["family"]] < args["max_per_family"]:
            counts[item["family"]] += 1
            capped.append(item)
    return capped, dropped


def portable(path: str) -> str:
    """Source path relative to the CodeNet root, so the tasks carry no machine-specific paths."""
    marker = "/Project_CodeNet/"
    return path.split(marker, 1)[1] if marker in path else path


def mopsa_checks(mopsa_root: str | None, row: dict) -> tuple[str, list[dict]]:
    """MOPSA's checks for one program from scripts/p2/mopsa_corpus.py: (ran | unsound | failed | missing | off,
    checks). An unsound run (MOPSA's assumptions) gives no checks."""
    if not mopsa_root:
        return "off", []
    folder = Path(mopsa_root) / row["problem_id"] / row["submission_id"]
    if (folder / "unsound.json").is_file():
        return "unsound", []
    if (folder / "checks.json").is_file():
        return "ran", json.loads((folder / "checks.json").read_text())
    return ("failed" if (folder / "error.txt").is_file() else "missing"), []


def build_chunk(chunk: int, rows: list[dict], facts_root: str, work: str, args: dict,
                flagged: frozenset = frozenset(), mopsa_root: str | None = None) -> tuple[list[dict], list[dict], dict]:
    """Quality-check and generate the candidate tasks of one chunk of programs.

    Writes the candidates to <work>/candidates-NNNNN.jsonl and returns (program records, light task records, questions
    dropped by `meaning`, per family and rule)."""
    programs, light = [], []
    dropped: dict[str, Counter] = defaultdict(Counter)
    out = Path(work) / f"candidates-{chunk:05d}.jsonl"
    with out.open("w", encoding="utf-8") as f:
        for row in rows:
            record = {"problem_id": row["problem_id"], "submission_id": row["submission_id"]}
            path = program_facts(Path(facts_root), row)
            if not (path.is_file() and (path.parent / "summary.json").is_file()):
                programs.append({**record, "status": "no_facts"})
                continue
            facts = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
            status, info = quality(facts, args["max_dead_ratio"]) if facts else ("no_facts", {})
            if status == "ok" and f"{row['problem_id']}/{row['submission_id']}" in flagged:
                status = "e1_flagged"  # a run on the sample input contradicted Eva (E1 violation or possible UB)
            sources = {f["path"] for f in facts if f.get("path")}
            if status == "ok" and any(unmodelled_scanf(Path(s).read_text(errors="replace")) for s in sources):
                status = "unmodelled_scanf"
            record.update(status=status, **info)
            if status == "ok":
                # MOPSA is sound too: a check it proves safe cannot fail (tasks.candidates reads the "check" facts).
                record["mopsa"], checks = mopsa_checks(mopsa_root, row)
                facts = facts + checks
                generated, why = program_tasks(path, facts, args)
                for family, rules in why.items():
                    dropped[family].update(rules)
                record["tasks"] = len(generated)
                for item in generated:
                    item.pop("id", None)
                    item["file"] = portable(item["file"])
                    light.append({"family": item["family"], "format": item["format"], "answer": item["answer"],
                                  "certain": item["certain"], "target": item["target"], "fact": item["fact"],
                                  "proved_by": item.get("proved_by"), "ref": (chunk, len(light))})
                    f.write(json.dumps(item) + "\n")
            programs.append(record)
    # Light records index the candidates file by their position in this chunk.
    return programs, light, {family: dict(rules) for family, rules in dropped.items()}


def write_chunk(chunk: int, work: Path, out: Path, kept: set[int], seed: int) -> int:
    lines = (work / f"candidates-{chunk:05d}.jsonl").read_text(encoding="utf-8").splitlines()
    chosen = [json.loads(line) for i, line in enumerate(lines) if i in kept]
    random.Random(f"{seed}:shard:{chunk}").shuffle(chosen)
    counters: Counter[tuple[str, str]] = Counter()
    with (out / f"tasks-{chunk:05d}.jsonl").open("w", encoding="utf-8") as f:
        for item in chosen:
            key = (item["target"], item["family"])
            item["id"] = f"{item['target']}:{item['family']}:{counters[key]}"
            counters[key] += 1
            f.write(json.dumps(item) + "\n")
    (work / f"candidates-{chunk:05d}.jsonl").unlink()
    return len(chosen)


def file_sha256(path: Path) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def percent(x: float | None) -> str:
    return f"{x:.1%}" if x is not None else "-"


def mopsa_run(mopsa_root: Path | None) -> dict | None:
    if not mopsa_root:
        return None
    run = mopsa_root / "run.json"
    return {"root": str(mopsa_root), **(json.loads(run.read_text()) if run.is_file() else {})}


def data_card(build: dict, programs: list[dict], report: dict, kept_light: list[dict], extras: dict) -> tuple[dict, str]:
    statuses = Counter(p["status"] for p in programs)
    natural = report.get("natural", {})
    kept = report.get("kept", {})
    certain = defaultdict(Counter)
    formats = {}
    for item in kept_light:
        certain[item["family"]][item["certain"]] += 1
        formats[item["family"]] = item["format"]
    families = {}
    for family in sorted(certain):
        n = sum(certain[family].values())
        classes = kept.get(family, {})
        majority = max(classes.values()) / n if classes and n else None  # always-majority baseline
        nat = natural.get(family, {})
        nat_n = sum(nat.values())
        families[family] = {
            "format": formats[family],
            "tasks": n,
            "certain_share": round(certain[family][True] / n, 4),
            "answers": dict(sorted(classes.items())) if formats[family] in ("yes_no", "pair") else None,
            "majority_baseline": round(majority, 4) if majority is not None else None,
            "majority_answer": max(classes, key=classes.get) if classes else None,
            "natural_majority_share": round(max(nat.values()) / nat_n, 4) if nat else None,
            "natural_tasks": nat_n,
        }
    runtime = [item for item in kept_light if item["family"] == "runtime_error"]
    proofs = Counter("+".join(item.get("proved_by") or []) or "none" for item in runtime)
    mopsa_programs = Counter(p.get("mopsa", "off") for p in programs if p["status"] == "ok")
    card = {"build": build, "programs": dict(statuses), "programs_used": statuses["ok"],
            "mopsa_programs": dict(mopsa_programs), "runtime_error_proved_by": dict(sorted(proofs.items())),
            "problems_used": len({p["problem_id"] for p in programs if p["status"] == "ok"}),
            "tasks": len(kept_light), "families": families, "dropped_families": report.get("dropped", []), **extras}

    md = ["# Phase 2 CodeNet task data card", "",
          f"- programs in the manifest: {len(programs):,}; used: {statuses['ok']:,} over {card['problems_used']:,} problems",
          f"- not used: {', '.join(f'{k} {v:,}' for k, v in sorted(statuses.items()) if k != 'ok') or 'none'}",
          f"- tasks: {len(kept_light):,} (at most {build['max_per_family']} per program and family; yes/no and pair "
          f"families balanced to at most {build['balance']:.0%} per answer)",
          f"- analyzer: {(build.get('extraction') or {}).get('frama_c_version', '?')}, Eva "
          f"{' '.join(build.get('eva_args') or ['(unknown: config changed since extraction)'])}"
          + (f"; MOPSA {build['mopsa'].get('version', '?')} proofs from {mopsa_programs['ran']:,} of the programs used "
             f"(unsound run {mopsa_programs['unsound']:,}, failed {mopsa_programs['failed']:,}, "
             f"missing {mopsa_programs['missing']:,})" if build.get("mopsa") else ""),
          "- runtime_error proofs ('cannot fail', certain): "
          + ", ".join(f"{k} {v:,}" for k, v in sorted(proofs.items())), ""]
    if build["balance"]:
        md += ["| family | format | tasks | certain | answers (kept) | majority baseline | natural majority |",
               "|---|---|---|---|---|---|---|"]
        for family, row in families.items():
            answers = ", ".join(f"{k} {v:,}" for k, v in row["answers"].items()) if row["answers"] else "-"
            md.append(f"| {family} | {row['format']} | {row['tasks']:,} | {row['certain_share']:.1%} | {answers} | "
                      f"{percent(row['majority_baseline'])} | {percent(row['natural_majority_share'])} |")
    if extras.get("questions_dropped"):
        md += ["", "## Questions without a reason to be asked (dropped before the per-family cap)", "",
               "Rules in `src/fixpoint/meaning.py`; counts over the candidate questions of the programs used.", "",
               "| family | rule | questions |", "|---|---|---|"]
        for family, rules in extras["questions_dropped"].items():
            md += [f"| {family} | {rule} | {n:,} |" for rule, n in rules.items()]
    if card["dropped_families"]:
        md += ["", f"Dropped by balancing (one answer class only): {', '.join(card['dropped_families'])}"]
    for title, key in (("Decontamination", "decontamination"), ("Soundness spot check (E1)", "soundness")):
        if extras.get(key):
            md += ["", f"## {title}", "", "```json", json.dumps(extras[key], indent=2), "```"]
    return card, "\n".join(md) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--manifest", type=Path, required=True, help="decontaminated manifest (kept.jsonl)")
    parser.add_argument("--facts-root", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--max-per-family", type=int, default=50, help="per program")
    parser.add_argument("--max-lines", type=int, default=500)
    parser.add_argument("--balance", type=float, default=0.6, help="max share of one answer in yes/no, pair families")
    parser.add_argument("--max-dead-ratio", type=float, default=0.5)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--decontam", type=Path, help="decontamination dir, summarized in the data card")
    parser.add_argument("--soundness", type=Path, help="soundness.json from scripts/p2/soundness.py")
    parser.add_argument("--mopsa-root", type=Path, help="MOPSA checks from scripts/p2/mopsa_corpus.py")
    parser.add_argument("--jobs", type=int, default=os.cpu_count() or 1)
    args = parser.parse_args()

    rows = [json.loads(line) for line in args.manifest.read_text(encoding="utf-8").splitlines() if line.strip()]
    args.out.mkdir(parents=True, exist_ok=True)
    for stale in args.out.glob("tasks-*.jsonl"):
        stale.unlink()
    work = args.out / ".work"
    shutil.rmtree(work, ignore_errors=True)  # leftovers of a crashed run
    work.mkdir()
    flagged = frozenset()
    if args.soundness:
        summary = json.loads(args.soundness.read_text())
        flagged = frozenset(v["program"] for v in summary.get("violations", []) + summary.get("possible_ub", []))
    settings = {"max_per_family": args.max_per_family, "max_lines": args.max_lines,
                "max_dead_ratio": args.max_dead_ratio, "seed": args.seed}

    chunks = [rows[i:i + CHUNK] for i in range(0, len(rows), CHUNK)]
    programs, light = [], []
    dropped: dict[str, Counter] = defaultdict(Counter)
    with concurrent.futures.ProcessPoolExecutor(max_workers=args.jobs) as pool:
        mopsa_root = str(args.mopsa_root) if args.mopsa_root else None
        futures = [pool.submit(build_chunk, c, chunk, str(args.facts_root), str(work), settings, flagged, mopsa_root)
                   for c, chunk in enumerate(chunks)]
        for c, future in enumerate(futures):  # in chunk order: deterministic
            chunk_programs, chunk_light, chunk_dropped = future.result()
            for family, rules in chunk_dropped.items():
                dropped[family].update(rules)
            programs.extend(chunk_programs)
            light.extend(chunk_light)
            if (c + 1) % 20 == 0:
                print(f"{c + 1}/{len(chunks)} chunks, {len(light):,} candidate tasks", flush=True)

    report = {}
    kept_light, report = taskgen.balance(light, args.balance, args.seed) if args.balance else (light, {})
    del light
    by_chunk: dict[int, set[int]] = defaultdict(set)
    for item in kept_light:
        by_chunk[item["ref"][0]].add(item["ref"][1])
    written = sum(write_chunk(c, work, args.out, by_chunk.get(c, set()), args.seed) for c in range(len(chunks)))
    work.rmdir()

    with (args.out / "programs.jsonl").open("w", encoding="utf-8") as f:
        for record in programs:
            f.write(json.dumps(record) + "\n")
    (args.out / "balance.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")

    extraction = args.facts_root / "extraction.json"
    config = ROOT / "configs/p2_codenet.yaml"
    raw = yaml.safe_load(config.read_text())
    config_sha = hashlib.sha256(json.dumps(raw, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
    made_with = (json.loads(extraction.read_text()) if extraction.is_file() else {}).get("config_sha256")
    if made_with != config_sha:
        print(f"warning: facts were extracted with config {made_with}, not {config}; eva_args not recorded",
              file=sys.stderr)
    build = {**settings, "balance": args.balance, "manifest": str(args.manifest),
             "manifest_sha256": file_sha256(args.manifest), "facts_root": str(args.facts_root),
             "extraction": json.loads(extraction.read_text()) if extraction.is_file() else None,
             "mopsa": mopsa_run(args.mopsa_root),
             "eva_args": [str(a) for a in raw["eva_args"]] if made_with == config_sha else None}
    extras = {"questions_dropped": {family: dict(sorted(rules.items())) for family, rules in sorted(dropped.items())}}
    if args.decontam and (args.decontam / "removed.jsonl").is_file():
        removed = [json.loads(line) for line in (args.decontam / "removed.jsonl").read_text().splitlines()]
        extras["decontamination"] = {
            "log": str(args.decontam / "decontamination.log"),
            "removed": dict(Counter(r["reason"] for r in removed)),
            "near_dup_by_eval_set": dict(Counter(r["matched_eval_set"] for r in removed if r["reason"] == "near_dup")),
        }
    if args.soundness and args.soundness.is_file():
        summary = json.loads(args.soundness.read_text())
        extras["soundness"] = {k: summary[k] for k in summary if k not in ("violations", "possible_ub", "programs_detail")
                               and not isinstance(summary[k], list)}
        extras["soundness"]["violations"] = len(summary.get("violations", []))
        extras["soundness"]["possible_ub"] = len(summary.get("possible_ub", []))
    (args.out / "build.json").write_text(json.dumps(build, indent=2) + "\n")
    card, md = data_card(build, programs, report, kept_light, extras)
    (args.out / "data_card.json").write_text(json.dumps(card, indent=2) + "\n")
    (args.out / "data_card.md").write_text(md)
    assert written == len(kept_light)
    print(md)


if __name__ == "__main__":
    main()
