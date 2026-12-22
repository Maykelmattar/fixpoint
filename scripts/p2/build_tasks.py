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
- tasks come from `fixpoint.tasks` (the format of tasks/eval.jsonl): up to --max-per-family per program and family,
  certain answers first; yes/no and pair families are then balanced over the whole corpus with `tasks.balance`
  (no answer above --balance), the natural rates kept in balance.json.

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
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from fixpoint import tasks as taskgen  # noqa: E402

CHUNK = 1000
DEFINITE_UB = "Invalid or unreachable"


def program_facts(facts_root: Path, row: dict) -> Path:
    return facts_root / row["problem_id"] / row["submission_id"] / "facts.jsonl"


def quality(facts: list[dict], max_dead_ratio: float) -> tuple[str, dict]:
    """("ok" or the reason to drop the program, measurements)."""
    statements = [f for f in facts if f["kind"] == "statement"]
    dead = sum(not f["reachable"] for f in statements)
    ratio = dead / len(statements) if statements else 0.0
    ub = sorted({f["line"] for f in facts if f["kind"] == "property" and f["status"] == DEFINITE_UB})
    info = {"statements": len(statements), "dead_ratio": round(ratio, 4), "definite_ub_lines": ub}
    if not statements:
        return "no_statements", info
    if ub:
        return "definite_ub", info
    if ratio > max_dead_ratio:
        return "dead_ratio", info
    return "ok", info


def build_chunk(chunk: int, rows: list[dict], facts_root: str, work: str, args: dict) -> tuple[list[dict], list[dict]]:
    """Quality-check and generate the candidate tasks of one chunk of programs.

    Writes the candidates to <work>/candidates-NNNNN.jsonl and returns (program records, light task records)."""
    programs, light = [], []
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
            record.update(status=status, **info)
            if status == "ok":
                generated = taskgen.generate([path], args["max_per_family"], args["max_lines"], args["seed"])
                record["tasks"] = len(generated)
                for item in generated:
                    del item["id"]
                    light.append({"family": item["family"], "format": item["format"], "answer": item["answer"],
                                  "certain": item["certain"], "target": item["target"], "fact": item["fact"],
                                  "ref": (chunk, len(light))})
                    f.write(json.dumps(item) + "\n")
            programs.append(record)
    # Light records index the candidates file by their position in this chunk.
    return programs, light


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
        majority = max(classes.values()) / n if classes and n else None
        nat = natural.get(family, {})
        nat_n = sum(nat.values())
        families[family] = {
            "format": formats[family],
            "tasks": n,
            "certain_share": round(certain[family][True] / n, 4),
            "answers": dict(sorted(classes.items())) if formats[family] in ("yes_no", "pair") else None,
            "majority_baseline": round(majority, 4) if majority is not None and formats[family] in ("yes_no", "pair")
            else None,
            "natural_majority_share": round(max(nat.values()) / nat_n, 4) if nat and formats[family] in ("yes_no", "pair")
            else None,
            "natural_tasks": nat_n,
        }
    card = {"build": build, "programs": dict(statuses), "programs_used": statuses["ok"],
            "problems_used": len({p["problem_id"] for p in programs if p["status"] == "ok"}),
            "tasks": len(kept_light), "families": families, "dropped_families": report.get("dropped", []), **extras}

    md = ["# Phase 2 CodeNet task data card", "",
          f"- programs in the manifest: {len(programs):,}; used: {statuses['ok']:,} over {card['problems_used']:,} problems",
          f"- not used: {', '.join(f'{k} {v:,}' for k, v in sorted(statuses.items()) if k != 'ok') or 'none'}",
          f"- tasks: {len(kept_light):,} (at most {build['max_per_family']} per program and family; yes/no and pair "
          f"families balanced to at most {build['balance']:.0%} per answer)",
          f"- analyzer: {(build.get('extraction') or {}).get('frama_c_version', '?')}, Eva only, "
          f"{' '.join(build.get('eva_args', []))}", ""]
    if build["balance"]:
        md += ["| family | format | tasks | certain | answers (kept) | majority baseline | natural majority |",
               "|---|---|---|---|---|---|---|"]
        for family, row in families.items():
            answers = ", ".join(f"{k} {v:,}" for k, v in row["answers"].items()) if row["answers"] else "-"
            md.append(f"| {family} | {row['format']} | {row['tasks']:,} | {row['certain_share']:.1%} | {answers} | "
                      f"{percent(row['majority_baseline'])} | {percent(row['natural_majority_share'])} |")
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
    parser.add_argument("--jobs", type=int, default=os.cpu_count() or 1)
    args = parser.parse_args()

    rows = [json.loads(line) for line in args.manifest.read_text(encoding="utf-8").splitlines() if line.strip()]
    args.out.mkdir(parents=True, exist_ok=True)
    for stale in args.out.glob("tasks-*.jsonl"):
        stale.unlink()
    work = args.out / ".work"
    work.mkdir(exist_ok=True)
    settings = {"max_per_family": args.max_per_family, "max_lines": args.max_lines,
                "max_dead_ratio": args.max_dead_ratio, "seed": args.seed}

    chunks = [rows[i:i + CHUNK] for i in range(0, len(rows), CHUNK)]
    programs, light = [], []
    with concurrent.futures.ProcessPoolExecutor(max_workers=args.jobs) as pool:
        futures = [pool.submit(build_chunk, c, chunk, str(args.facts_root), str(work), settings)
                   for c, chunk in enumerate(chunks)]
        for c, future in enumerate(futures):  # in chunk order: deterministic
            chunk_programs, chunk_light = future.result()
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
    import yaml
    build = {**settings, "balance": args.balance, "manifest": str(args.manifest),
             "manifest_sha256": file_sha256(args.manifest), "facts_root": str(args.facts_root),
             "extraction": json.loads(extraction.read_text()) if extraction.is_file() else None,
             "eva_args": [str(a) for a in yaml.safe_load(config.read_text())["eva_args"]]}
    extras = {}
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
