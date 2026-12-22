#!/usr/bin/env -S uv run python
"""Select and prepare the Phase 2 Project CodeNet C corpus for Frama-C extraction.

Reads metadata/*.csv (skipping problem_list.csv), keeps language=C and status=Accepted,
drops excluded/no-solution/unverified problems and missing files, drops submissions that
fail to compile with the K2 tracer's GCC flags (parallel, cached), collapses exact
duplicates after whitespace/comment normalization, and deterministically samples at most
`per_problem_cap` submissions per problem.

Writes to ${P2_OUT:-data/p2/codenet}:
  - manifest.jsonl (submission_id, problem_id, path, sha256, n_lines) in stable order
  - specs/<problem_id>/<submission_id>.yaml in src/fixpoint/spec.py format
  - selection.json with filter counts, config hash, and pool margin check
  - compile_cache.sqlite (reused across runs)
"""

from __future__ import annotations

import argparse
import concurrent.futures
import csv
import hashlib
import json
import os
import queue
import random
import re
import shutil
import signal
import sqlite3
import subprocess
import tempfile
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

DEFAULT_CONFIG = Path("configs/p2_codenet.yaml")
DEFAULT_OUT = Path("data/p2/codenet")
_YAML_DUMPER = getattr(yaml, "CSafeDumper", yaml.SafeDumper)

# Single-pass lexical matcher: preserves string/char literals, collapses comments and whitespace.
_C_NORMALIZE_RE = re.compile(
    r'"(?:\\[\s\S]|[^"\\])*"'
    r"|'(?:\\[\s\S]|[^'\\])*'"
    r"|(?:(?://[^\n]*|/\*[\s\S]*?(?:\*/|$)|[ \t\r\n\f\v])+)"
)


# libc functions that call back into user code: Frama-C specifies them in ACSL only, so Eva never analyses the
# callbacks. A program that uses one gets its analysable model (config `callback_stubs`, frama_c/libc), unless it
# defines a function of that name itself. Using one without <stdlib.h> leaves it implicitly declared `int f()`, which
# conflicts with the model, and without the model its callbacks would be wrongly reported dead: such programs are
# dropped (`dropped_callback_without_prototype`).
_C_STRIP_RE = re.compile(r"//[^\n]*|/\*[\s\S]*?\*/|\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])*'")
_C_COMMENT_RE = re.compile(r"//[^\n]*|/\*[\s\S]*?\*/")
_STDLIB_RE = re.compile(r"^[ \t]*#[ \t]*include[ \t]*(?:<stdlib\.h>|\"stdlib\.h\")", re.MULTILINE)


def strip_c(source: str) -> str:
    """Comments and literals blanked, line splices joined; lines otherwise kept."""

    def _replace(match: re.Match[str]) -> str:
        token = match.group(0)
        return '""' if token[0] in "\"'" else " " + "\n" * token.count("\n")

    return _C_STRIP_RE.sub(_replace, source.replace("\\\n", ""))


def callback_library(source: str, stubs: dict[str, str]) -> list[str] | None:
    """The stub files this program needs, or None if it uses such a function without a prototype (drop it)."""
    stripped = strip_c(source)
    library = []
    for name, stub in stubs.items():
        if not re.search(rf"\b{name}\b", stripped):  # any use: call, function pointer, macro alias
            continue
        definition = rf"^[ \t]*(?:[A-Za-z_]\w*[ \t*]+)+\**[ \t]*{name}[ \t]*\([^;{{}}]*\)\s*\{{"
        if re.search(definition, stripped, re.MULTILINE):  # the program's own function of that name
            continue
        if not _STDLIB_RE.search(_C_COMMENT_RE.sub(" ", source)):
            return None
        library.append(str(stub))
    return library


@dataclass(frozen=True)
class Candidate:
    problem_id: str
    submission_id: str
    path: Path


@dataclass(frozen=True)
class HashedCandidate:
    problem_id: str
    submission_id: str
    path: Path
    sha256: str
    norm_sha256: str
    n_lines: int


def load_config(path: Path) -> tuple[dict[str, Any], str]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"{path}: expected a YAML mapping")
    required = ("seed", "per_problem_cap", "machdep", "eva_args", "timeout", "wp", "compile_flags")
    missing = [key for key in required if key not in raw]
    if missing:
        raise ValueError(f"{path}: missing required key(s): {', '.join(missing)}")
    if "tools" in raw and ("wp" in raw["tools"]) != bool(raw["wp"]):
        raise ValueError(f"{path}: tools={raw['tools']!r} disagrees with wp={raw['wp']!r}")
    canonical = json.dumps(raw, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return raw, hashlib.sha256(canonical).hexdigest()


def normalize_c(source: str) -> str:
    """Strip C comments and collapse whitespace outside string/character literals."""

    def _replace(match: re.Match[str]) -> str:
        token = match.group(0)
        if token[0] in ('"', "'"):
            return token
        return " "

    return _C_NORMALIZE_RE.sub(_replace, source).strip()


def read_problem_list(path: Path) -> set[str]:
    if not path.is_file():
        return set()
    return {line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()}


def scan_metadata(
    codenet: Path,
    exclude_problems: set[str],
    no_solutions: set[str],
    unverified: set[str],
) -> tuple[list[Candidate], dict[str, int]]:
    metadata_dir = codenet / "metadata"
    if not metadata_dir.is_dir():
        raise FileNotFoundError(f"CodeNet metadata directory not found: {metadata_dir}")

    counts: dict[str, int] = {
        "total_metadata_rows": 0,
        "c_rows": 0,
        "c_accepted_rows": 0,
        "dropped_excluded_problem": 0,
        "dropped_no_solutions": 0,
        "dropped_unverified": 0,
        "dropped_missing_file": 0,
    }
    candidates: list[Candidate] = []

    for csv_path in sorted(metadata_dir.glob("*.csv")):
        if csv_path.name == "problem_list.csv":
            continue
        with csv_path.open(newline="", encoding="utf-8", errors="replace") as handle:
            reader = csv.reader(handle)
            header = next(reader, None)
            if not header:
                continue
            idx = {name: i for i, name in enumerate(header)}
            i_sub = idx["submission_id"]
            i_prob = idx.get("problem_id")
            i_lang = idx["language"]
            i_stat = idx["status"]
            i_ext = idx.get("filename_ext")

            for row in reader:
                if not row:
                    continue
                counts["total_metadata_rows"] += 1
                if row[i_lang] != "C":
                    continue
                counts["c_rows"] += 1
                if row[i_stat] != "Accepted":
                    continue
                counts["c_accepted_rows"] += 1

                problem_id = row[i_prob] if i_prob is not None and row[i_prob] else csv_path.stem
                if problem_id in exclude_problems:
                    counts["dropped_excluded_problem"] += 1
                    continue
                if problem_id in no_solutions:
                    counts["dropped_no_solutions"] += 1
                    continue
                if problem_id in unverified:
                    counts["dropped_unverified"] += 1
                    continue

                ext = (row[i_ext] if i_ext is not None else "") or "c"
                src = codenet / "data" / problem_id / "C" / f"{row[i_sub]}.{ext}"
                if not src.is_file():
                    counts["dropped_missing_file"] += 1
                    continue
                candidates.append(Candidate(problem_id=problem_id, submission_id=row[i_sub], path=src.resolve()))

    candidates.sort(key=lambda c: (c.problem_id, c.submission_id))
    return candidates, counts


def _hash_one(cand: Candidate) -> HashedCandidate:
    raw = cand.path.read_bytes()
    text = raw.decode("utf-8", errors="replace")
    return HashedCandidate(
        problem_id=cand.problem_id,
        submission_id=cand.submission_id,
        path=cand.path,
        sha256=hashlib.sha256(raw).hexdigest(),
        norm_sha256=hashlib.sha256(normalize_c(text).encode("utf-8")).hexdigest(),
        n_lines=len(text.splitlines()),
    )


def hash_candidates(candidates: list[Candidate], jobs: int) -> list[HashedCandidate]:
    if jobs <= 1 or len(candidates) < 256:
        return [_hash_one(cand) for cand in candidates]
    with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as pool:
        return list(pool.map(_hash_one, candidates))


def detect_gcc_version() -> str:
    gcc = shutil.which("gcc")
    if gcc is None:
        raise FileNotFoundError("gcc not found on PATH; required to filter non-compiling C submissions")
    result = subprocess.run([gcc, "--version"], capture_output=True, text=True, check=True)
    return result.stdout.splitlines()[0].strip() if result.stdout else "gcc"


def compile_flags_key(flags: list[str], compiler_version: str) -> str:
    payload = json.dumps({"gcc": compiler_version, "flags": flags}, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(payload).hexdigest()


def _split_gcc_flags(flags: list[str]) -> tuple[list[str], list[str]]:
    pre = [flag for flag in flags if not flag.startswith("-l")]
    link = [flag for flag in flags if flag.startswith("-l")]
    return pre, link


def _compile_one(path: Path, pre_flags: list[str], link_flags: list[str], timeout: float, work: Path) -> bool | None:
    out_bin = work / "prog"
    cmd = ["gcc", *pre_flags, str(path), *link_flags, "-o", str(out_bin)]
    try:
        with subprocess.Popen(
            cmd,
            cwd=work,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        ) as proc:
            try:
                proc.communicate(timeout=timeout)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                proc.wait()
                return None  # timed out: not a verdict, so not cached (a busy machine must not drop it for good)
            return proc.returncode == 0
    finally:
        for item in work.iterdir():
            if item.is_file() or item.is_symlink():
                item.unlink(missing_ok=True)


def check_compiles(
    candidates: list[HashedCandidate],
    compile_flags: list[str],
    compile_timeout: float,
    cache_path: Path,
    jobs: int,
) -> tuple[list[HashedCandidate], dict[str, int], str]:
    compiler_version = detect_gcc_version()
    flags_key = compile_flags_key(compile_flags, compiler_version)
    pre_flags, link_flags = _split_gcc_flags(compile_flags)

    cache_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(cache_path)
    try:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS compile_cache ("
            "sha256 TEXT NOT NULL, flags_key TEXT NOT NULL, ok INTEGER NOT NULL, "
            "PRIMARY KEY (sha256, flags_key))"
        )
        conn.commit()
        cached: dict[str, bool] = {
            sha: bool(ok)
            for sha, ok in conn.execute("SELECT sha256, ok FROM compile_cache WHERE flags_key = ?", (flags_key,))
        }

        to_compile: dict[str, Path] = {}
        timeouts = 0
        for cand in candidates:
            if cand.sha256 not in cached and cand.sha256 not in to_compile:
                to_compile[cand.sha256] = cand.path

        if to_compile:
            worker_count = max(1, min(jobs, len(to_compile)))
            temp_dirs = [tempfile.TemporaryDirectory(prefix="codenet-gcc-") for _ in range(worker_count)]
            dir_queue: queue.Queue[Path] = queue.Queue()
            for td in temp_dirs:
                dir_queue.put(Path(td.name))

            def _run(item: tuple[str, Path]) -> tuple[str, bool | None]:
                sha, path = item
                work = dir_queue.get()
                try:
                    ok = _compile_one(path, pre_flags, link_flags, compile_timeout, work)
                finally:
                    dir_queue.put(work)
                return sha, ok

            pending_rows: list[tuple[str, str, int]] = []
            try:
                with concurrent.futures.ThreadPoolExecutor(max_workers=worker_count) as pool:
                    for sha, ok in pool.map(_run, to_compile.items()):
                        cached[sha] = bool(ok)
                        if ok is None:
                            timeouts += 1
                            continue
                        pending_rows.append((sha, flags_key, int(ok)))
                        if len(pending_rows) >= 500:
                            conn.executemany(
                                "INSERT OR REPLACE INTO compile_cache (sha256, flags_key, ok) VALUES (?, ?, ?)",
                                pending_rows,
                            )
                            conn.commit()
                            pending_rows.clear()
                if pending_rows:
                    conn.executemany(
                        "INSERT OR REPLACE INTO compile_cache (sha256, flags_key, ok) VALUES (?, ?, ?)",
                        pending_rows,
                    )
                    conn.commit()
            finally:
                for td in temp_dirs:
                    td.cleanup()
    finally:
        conn.close()

    kept: list[HashedCandidate] = []
    dropped_compile_fail = 0
    for cand in candidates:
        if cached[cand.sha256]:
            kept.append(cand)
        else:
            dropped_compile_fail += 1

    unique_total = len({cand.sha256 for cand in candidates})
    counts = {
        "checked_for_compile": len(candidates),
        "compile_unique_files": unique_total,
        "compile_cache_hits": unique_total - len(to_compile),
        "compile_executed": len(to_compile),
        "dropped_compile_fail": dropped_compile_fail,
        "compile_timeouts_not_cached": timeouts,
        "after_compile": len(kept),
    }
    return kept, counts, compiler_version


def collapse_duplicates(candidates: list[HashedCandidate]) -> tuple[list[HashedCandidate], int]:
    """Keep the first submission in deterministic (problem_id, submission_id) order per normalized hash."""
    seen: set[str] = set()
    kept: list[HashedCandidate] = []
    dropped = 0
    for cand in candidates:
        if cand.norm_sha256 in seen:
            dropped += 1
            continue
        seen.add(cand.norm_sha256)
        kept.append(cand)
    return kept, dropped


def sample_per_problem(candidates: list[HashedCandidate], cap: int, seed: int) -> tuple[list[HashedCandidate], int]:
    """Deterministically sample at most `cap` submissions per problem, independent across problems."""
    by_problem: dict[str, list[HashedCandidate]] = defaultdict(list)
    for cand in candidates:
        by_problem[cand.problem_id].append(cand)

    selected: list[HashedCandidate] = []
    dropped = 0
    for problem_id in sorted(by_problem):
        group = sorted(by_problem[problem_id], key=lambda c: c.submission_id)
        if len(group) > cap:
            rng_seed = int.from_bytes(hashlib.sha256(f"{seed}:{problem_id}".encode("utf-8")).digest(), "big")
            rng = random.Random(rng_seed)
            chosen = sorted(rng.sample(group, cap), key=lambda c: c.submission_id)
            dropped += len(group) - cap
        else:
            chosen = group
        selected.extend(chosen)
    return selected, dropped


def render_spec_yaml(cand: HashedCandidate, config: dict[str, Any]) -> str:
    spec = {
        "name": f"{cand.problem_id}/{cand.submission_id}",
        "sources": [str(cand.path)],
        "machdep": config["machdep"],
        "cpp_args": list(config.get("cpp_args") or []),
        "main": config.get("main", "main"),
        "lib_entry": bool(config.get("lib_entry", False)),
        "eva_args": [str(arg) for arg in config["eva_args"]],
    }
    library = callback_library(cand.path.read_text(encoding="utf-8", errors="replace"), config.get("callback_stubs") or {})
    if library:
        spec["library"] = library
    return yaml.dump(spec, Dumper=_YAML_DUMPER, sort_keys=False)


def write_outputs(
    selected: list[HashedCandidate],
    config: dict[str, Any],
    selection: dict[str, Any],
    out_dir: Path,
) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    specs_root = out_dir / "specs"
    specs_root.mkdir(parents=True, exist_ok=True)

    written_specs: set[Path] = set()
    with_stubs = 0
    manifest_tmp = out_dir / ".manifest.jsonl.tmp"
    with manifest_tmp.open("w", encoding="utf-8") as manifest:
        for cand in selected:
            row = {
                "submission_id": cand.submission_id,
                "problem_id": cand.problem_id,
                "path": str(cand.path),
                "sha256": cand.sha256,
                "n_lines": cand.n_lines,
            }
            manifest.write(json.dumps(row) + "\n")

            spec_path = specs_root / cand.problem_id / f"{cand.submission_id}.yaml"
            written_specs.add(spec_path)
            content = render_spec_yaml(cand, config)
            with_stubs += "\nlibrary:" in "\n" + content
            if not spec_path.is_file() or spec_path.read_text(encoding="utf-8") != content:
                spec_path.parent.mkdir(parents=True, exist_ok=True)
                spec_path.write_text(content, encoding="utf-8")
    manifest_tmp.replace(out_dir / "manifest.jsonl")

    # Remove stale specs from previous runs into the same output directory.
    for existing in list(specs_root.rglob("*.yaml")):
        if existing not in written_specs:
            existing.unlink()
    for subdir in list(specs_root.iterdir()):
        if subdir.is_dir() and not any(subdir.iterdir()):
            subdir.rmdir()

    selection["counts"]["with_callback_stubs"] = with_stubs
    selection_tmp = out_dir / ".selection.json.tmp"
    selection_tmp.write_text(json.dumps(selection, indent=2, sort_keys=False) + "\n", encoding="utf-8")
    selection_tmp.replace(out_dir / "selection.json")


def select_corpus(
    codenet: Path,
    config_path: Path,
    out_dir: Path,
    *,
    jobs: int | None = None,
    cache_path: Path | None = None,
    compile_check: bool = True,
) -> dict[str, Any]:
    worker_jobs = jobs if jobs is not None else (os.cpu_count() or 1)
    config, config_sha256 = load_config(config_path)

    exclude_problems = {str(p).strip() for p in (config.get("exclude_problems") or []) if str(p).strip()}
    io_dir = codenet / "derived" / "input_output"
    no_solutions = read_problem_list(io_dir / "no_solutions.txt")
    unverified = read_problem_list(io_dir / "unverified_accepted_solutions.txt")

    candidates, meta_counts = scan_metadata(codenet, exclude_problems, no_solutions, unverified)
    hashed = hash_candidates(candidates, worker_jobs)

    if compile_check:
        resolved_cache = cache_path if cache_path is not None else (out_dir / "compile_cache.sqlite")
        compiling, compile_counts, compiler_version = check_compiles(
            hashed,
            [str(flag) for flag in config["compile_flags"]],
            float(config.get("compile_timeout", 10)),
            resolved_cache,
            worker_jobs,
        )
    else:
        compiling = hashed
        compiler_version = "skipped"
        compile_counts = {
            "checked_for_compile": 0,
            "compile_unique_files": 0,
            "compile_cache_hits": 0,
            "compile_executed": 0,
            "dropped_compile_fail": 0,
            "after_compile": len(hashed),
        }

    stubs = config.get("callback_stubs") or {}
    modelled = [c for c in compiling if callback_library(c.path.read_text(encoding="utf-8", errors="replace"), stubs) is not None]
    dropped_callback = len(compiling) - len(modelled)
    unique, dropped_duplicate = collapse_duplicates(modelled)
    selected, dropped_problem_cap = sample_per_problem(unique, int(config["per_problem_cap"]), int(config["seed"]))

    selected_problems = len({cand.problem_id for cand in selected})
    target_min = int(config.get("target_pool_size", 121319))
    margin = len(selected) - target_min

    counts = {
        **meta_counts,
        **compile_counts,
        "dropped_callback_without_prototype": dropped_callback,
        "dropped_duplicate": dropped_duplicate,
        "after_dedup": len(unique),
        "dropped_problem_cap": dropped_problem_cap,
        "selected": len(selected),
        "selected_problems": selected_problems,
    }
    selection = {
        "config_path": str(config_path),
        "config_sha256": config_sha256,
        "codenet_root": str(codenet.resolve()),
        "seed": int(config["seed"]),
        "per_problem_cap": int(config["per_problem_cap"]),
        "gcc_version": compiler_version,
        "compile_flags": [str(flag) for flag in config["compile_flags"]],
        "exclude_problems_count": len(exclude_problems),
        "no_solutions_problems_count": len(no_solutions),
        "unverified_problems_count": len(unverified),
        "counts": counts,
        "pool_check": {
            "target_min": target_min,
            "selected": len(selected),
            "margin": margin,
            "exceeds_target": len(selected) > target_min,
        },
    }
    write_outputs(selected, config, selection, out_dir)
    return selection


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--codenet",
        type=Path,
        default=Path(os.environ["CODENET"]) if os.environ.get("CODENET") else None,
        help="Path to extracted Project_CodeNet root (default: $CODENET)",
    )
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG, help="Selection/extraction config YAML")
    parser.add_argument(
        "--out",
        type=Path,
        default=Path(os.environ.get("P2_OUT") or DEFAULT_OUT),
        help="Output directory (default: ${P2_OUT:-data/p2/codenet})",
    )
    parser.add_argument("--jobs", type=int, default=os.cpu_count() or 1, help="Parallel gcc workers")
    parser.add_argument("--cache", type=Path, default=None, help="SQLite compile cache path")
    parser.add_argument(
        "--skip-compile",
        action="store_true",
        help="Skip gcc compilation check (diagnostics/testing only; not for corpus builds)",
    )
    args = parser.parse_args()
    if args.codenet is None:
        parser.error("provide --codenet or set CODENET")

    selection = select_corpus(
        args.codenet,
        args.config,
        args.out,
        jobs=args.jobs,
        cache_path=args.cache,
        compile_check=not args.skip_compile,
    )
    counts = selection["counts"]
    pool = selection["pool_check"]
    status = (
        f"PASS (+{pool['margin']:,} above {pool['target_min']:,})"
        if pool["exceeds_target"]
        else f"SHORT ({pool['margin']:,} vs {pool['target_min']:,}; pool does NOT exceed target)"
    )
    print(
        f"Selected {counts['selected']:,} C submissions across {counts['selected_problems']:,} problems "
        f"-> {args.out} [{status}]"
    )
    print(json.dumps(selection, indent=2))


if __name__ == "__main__":
    main()
