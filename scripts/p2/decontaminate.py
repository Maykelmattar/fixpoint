#!/usr/bin/env -S uv run python
"""Decontaminate a training-corpus manifest against every evaluation set (docs/PLAN.md Phase 2).

    scripts/p2/decontaminate.py --manifest data/p2/codenet/manifest.jsonl --out data/p2/decontam \
        --traced-exec data/p2/traced_exec --clusters $CODENET/derived/duplicates/identical_problem_clusters \
        [--allow-missing NAME ...] [--jobs N]

Each manifest row (submission_id, problem_id, path, ...) is checked in this order and removed at the first hit:
  1. project: the row's project/repo/path names an excluded project (configs/p2_excluded_projects.yaml plus every
     PrimeVul project);
  2. problem: its CodeNet problem is held out by an evaluation set (TRACED execution estimation lists its
     test and valid problems) or is an identical_problem_clusters twin of one;
  3. near_dup: its normalized k-shingle set has exact Jaccard >= threshold with some evaluation item
     (MinHash LSH proposes candidates, every candidate is verified exactly).
Near duplicates remove the submission only. POJ-104, Devign, ReVeal, D2A, PrimeVul, the static-facts targets and
CRUXEval-X are not drawn from CodeNet, so a match with one of them is a program-level overlap, not evidence that
the CodeNet problem itself is an evaluation problem; problem-level exclusion comes from eval data that carries
CodeNet problem ids.

Outputs in --out: kept.jsonl (manifest rows kept, same fields), removed.jsonl (row + reason, matched_eval_set,
matched_item_id, jaccard), exclude_problems.txt (for configs/p2_codenet.yaml exclude_problems) and
decontamination.log (docs/cluster.md section 4).
"""

from __future__ import annotations

import argparse
import json
import multiprocessing
import os
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from fixpoint import decontam  # noqa: E402

_INDEX: decontam.LSHIndex | None = None  # set before the pool forks; read-only in workers


_HASHER: decontam.MinHasher | None = None


def _hasher(num_perm: int, seed: int) -> decontam.MinHasher:
    global _HASHER
    if _HASHER is None or _HASHER.num_perm != num_perm or _HASHER.seed != seed:
        _HASHER = decontam.MinHasher(num_perm, seed)
    return _HASHER


def _prepare_eval_cached(args: tuple[str, str, str, int, int, int, int]) -> tuple[str, str, Any, Any]:
    eval_set, item_id, code, k, min_tokens, num_perm, seed = args
    shingles = decontam.code_shingles(code, k=k, min_tokens=min_tokens)
    sig = _hasher(num_perm, seed).signature(shingles) if len(shingles) else None
    return eval_set, item_id, shingles, sig


def _query(path: str) -> tuple[str, str, float] | None:
    index = _INDEX
    assert index is not None
    code = Path(path).read_text(encoding="utf-8", errors="replace")
    shingles = decontam.code_shingles(code, k=index.config.shingle_k, min_tokens=index.config.min_tokens)
    if len(shingles) == 0:
        return None
    match = index.find_best_match(shingles, index.hasher.signature(shingles))
    return None if match is None else (match.eval_set, match.item_id, match.jaccard)


def build_index(config: decontam.DecontamConfig, items: list[tuple[str, str, str]], jobs: int) -> decontam.LSHIndex:
    index = decontam.LSHIndex(config)
    work = [(s, i, c, config.shingle_k, config.min_tokens, config.num_perm, config.seed) for s, i, c in items]
    ctx = multiprocessing.get_context("fork")
    with ctx.Pool(jobs) as pool:
        for eval_set, item_id, shingles, sig in pool.imap(_prepare_eval_cached, work, chunksize=256):
            if sig is None:
                index.total_added += 1
                index.skipped_short += 1
            else:
                index.add_prepared(eval_set, item_id, shingles, sig)
    index.freeze()
    return index


def read_manifest(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")


def run(args: argparse.Namespace) -> dict[str, int]:
    global _INDEX
    start = time.monotonic()
    config = decontam.DecontamConfig.load(args.config)
    paths = decontam.EvalPaths(
        traced_dir=args.traced_dir,
        traced_exec_dir=args.traced_exec,
        primevul_dir=args.primevul_dir,
        static_facts_eval=args.static_facts_eval,
        cruxeval_x_cpp=args.cruxeval_x,
        targets_dir=args.targets_dir,
        repo_root=ROOT,
        oscs_dir=Path(os.environ["OSCS"]) if os.environ.get("OSCS") else None,
    )
    corpus = decontam.load_all_eval_sets(paths, allow_missing=args.allow_missing)
    print(f"eval items: {len(corpus.items)} {corpus.counts}", flush=True)

    excluder = decontam.ProjectExcluder.load(args.excluded_projects)
    excluder.add_dynamic_projects(corpus.dynamic_projects)

    clusters = decontam.load_identical_problem_clusters(args.clusters) if args.clusters else {}
    excluded = decontam.expand_excluded_problems(corpus.direct_problem_ids, clusters)

    _INDEX = build_index(config, corpus.items, args.jobs)
    print(f"index: {len(_INDEX.records)} unique eval shingle sets ({time.monotonic() - start:.0f}s)", flush=True)

    manifest = read_manifest(args.manifest)
    source_root = args.source_root
    selection = args.manifest.parent / "selection.json"
    if source_root is None and selection.is_file():  # CodeNet manifests record their root
        source_root = Path(json.loads(selection.read_text(encoding="utf-8"))["codenet_root"])
    if source_root is None and any(Path(row.get("path", "")).is_absolute() for row in manifest):
        raise SystemExit("manifest has absolute paths: pass --source-root so only paths inside it name projects")
    kept: list[dict[str, Any]] = []
    removed: list[dict[str, Any]] = []
    pending: list[dict[str, Any]] = []
    for row in manifest:
        rule = excluder.match_item(row, source_root=source_root)
        if rule is not None:
            removed.append({**row, "reason": "project", "matched_eval_set": ",".join(rule.eval_sets) or "project",
                            "matched_item_id": rule.name, "jaccard": None})
        elif row.get("problem_id") in excluded:
            hit = excluded[row["problem_id"]]
            removed.append({**row, "reason": "problem", "matched_eval_set": hit.eval_set,
                            "matched_item_id": hit.matched_item_id, "jaccard": None})
        else:
            pending.append(row)

    query_start = time.monotonic()
    ctx = multiprocessing.get_context("fork")
    with ctx.Pool(args.jobs) as pool:
        results = pool.imap(_query, [row["path"] for row in pending], chunksize=64)
        for row, match in zip(pending, results):
            if match is None:
                kept.append(row)
            else:
                eval_set, item_id, jaccard = match
                removed.append({**row, "reason": "near_dup", "matched_eval_set": eval_set,
                                "matched_item_id": item_id, "jaccard": round(jaccard, 4)})
    query_seconds = time.monotonic() - query_start

    args.out.mkdir(parents=True, exist_ok=True)
    order = {id(row): i for i, row in enumerate(manifest)}
    removed.sort(key=lambda r: (r.get("problem_id") or "", r.get("submission_id") or "", r.get("path") or ""))
    write_jsonl(args.out / "kept.jsonl", sorted(kept, key=lambda r: order[id(r)]))
    write_jsonl(args.out / "removed.jsonl", removed)
    (args.out / "exclude_problems.txt").write_text("".join(f"{pid}\n" for pid in sorted(excluded)), encoding="utf-8")

    inputs = [(decontam.sha256_file(args.manifest), f"manifest {args.manifest}"),
              (decontam.sha256_file(args.config), f"config {args.config}"),
              (decontam.sha256_file(args.excluded_projects), f"excluded_projects {args.excluded_projects}")]
    if args.clusters:
        inputs.append((decontam.sha256_file(args.clusters), f"clusters {args.clusters}"))
    for name in decontam.EVAL_SET_NAMES:
        for path in corpus.source_files.get(name, []):
            inputs.append((decontam.sha256_file(path), f"{name} {path}"))
    outputs = [(decontam.sha256_file(args.out / name), name)
               for name in ("kept.jsonl", "removed.jsonl", "exclude_problems.txt")]
    log = decontam.format_decontamination_log(
        manifest_path=args.manifest, out_dir=args.out, config_path=args.config, config=config,
        excluded_projects_path=args.excluded_projects, excluder=excluder, clusters_path=args.clusters,
        cluster_count=len(clusters), eval_corpus=corpus, index_unique_eval=len(_INDEX.records),
        index_skipped_short=_INDEX.skipped_short, total_manifest=len(manifest), kept_count=len(kept),
        removed_records=removed, seed_problem_count=len(corpus.direct_problem_ids),
        total_excluded_problems=len(excluded), workers=args.jobs, elapsed_seconds=time.monotonic() - start,
        input_hashes=inputs, output_hashes=outputs,
    )
    unresolved = sorted({row["file"] for row in read_manifest(args.static_facts_eval)
                         if isinstance(row.get("file"), str) and row["file"]
                         and not (Path(row["file"]) if Path(row["file"]).is_absolute() else ROOT / row["file"]).is_file()}
                        ) if args.static_facts_eval.is_file() else []
    log += "\n## Static-facts sources not found (only their prompt snippets were indexed)\n"
    log += "".join(f"{path}\n" for path in unresolved) or "none\n"
    rate = len(pending) / query_seconds if query_seconds > 0 else 0.0
    log += f"\n## Throughput\nnear_dup_queries: {len(pending)} in {query_seconds:.1f}s ({rate:.1f} files/s)\n"
    (args.out / "decontamination.log").write_text(log, encoding="utf-8")
    counts = {"manifest": len(manifest), "kept": len(kept), "removed": len(removed), "excluded_problems": len(excluded)}
    print(json.dumps(counts), flush=True)
    return counts


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--config", type=Path, default=ROOT / "configs/p2_decontam.yaml")
    parser.add_argument("--excluded-projects", type=Path, default=ROOT / "configs/p2_excluded_projects.yaml")
    parser.add_argument("--traced-dir", type=Path, default=ROOT / "code-bench/data/traced")
    parser.add_argument("--traced-exec", type=Path, default=ROOT / "data/p2/traced_exec",
                        help="dir with TRACED test/valid_problems.txt (scripts/p2/traced_exec_split.py)")
    parser.add_argument("--primevul-dir", type=Path,
                        default=Path(os.environ.get("PRIMEVUL_DIR") or ROOT / "code-bench/data/primevul"))
    parser.add_argument("--static-facts-eval", type=Path, default=ROOT / "tasks/eval.jsonl")
    parser.add_argument("--targets-dir", type=Path, default=ROOT / "targets")
    parser.add_argument("--cruxeval-x", type=Path,
                        default=ROOT / "code-bench/third_party/cruxeval-x/datasets/cruxeval-x/cpp.json")
    parser.add_argument("--clusters", type=Path, help="$CODENET/derived/duplicates/identical_problem_clusters")
    parser.add_argument("--source-root", type=Path,
                        help="root that manifest paths are relative to for project matching (e.g. $CODENET)")
    parser.add_argument("--allow-missing", nargs="*", default=[], choices=decontam.EVAL_SET_NAMES)
    parser.add_argument("--jobs", type=int, default=os.cpu_count() or 1)
    return parser.parse_args(argv)


def main() -> None:
    try:
        run(parse_args())
    except decontam.MissingEvalSetError as error:
        raise SystemExit(f"missing evaluation set: {error.detail}") from None


if __name__ == "__main__":
    main()
