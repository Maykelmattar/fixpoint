#!/usr/bin/env -S uv run python
"""Run `fixpoint extract` over the Phase 2 CodeNet manifest, in parallel and resumably.

    scripts/p2/extract_codenet.py [--corpus data/p2/codenet] [--manifest kept.jsonl] [--out data/p2/codenet/facts]
                                    [--jobs N] [--shard i/N] [--limit K]

For each manifest row (in order) the target spec is <corpus>/specs/<problem>/<submission>.yaml and the
output is <out>/<problem>/<submission>/{facts.jsonl,summary.json,...}. A row whose facts.jsonl and
summary.json both exist is skipped, so the command can be rerun after a crash. `--shard i/N` keeps the rows
whose index is i modulo N, so a Slurm array or several machines can split the work. Failures (Frama-C
errors, timeouts) are appended to <out>/failed.jsonl with the reason and are retried on the next run.
<out>/extraction.json records the Frama-C version, the tools, the timeout and the config hash once per root;
a later run with different settings into the same root stops instead of mixing results.

Frama-C comes from $FRAMAC (or `frama-c` on PATH) and the plugin from $FIXPOINT_PLUGIN, so the same command
works with a local opam install (source ~/.config/fixpoint/framac.env) or inside the analyzer image.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from fixpoint import cli, frama_c  # noqa: E402
from fixpoint.spec import FIXPOINT_LIBC  # noqa: E402


def load_manifest(path: Path) -> list[dict]:
    rows = []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                rows.append(json.loads(line))
    return rows


def parse_shard(text: str) -> tuple[int, int]:
    index, _, count = text.partition("/")
    i, n = int(index), int(count)
    if n < 1 or not 0 <= i < n:
        raise argparse.ArgumentTypeError(f"--shard must be i/N with 0 <= i < N, got {text!r}")
    return i, n


def done(out: Path, row: dict) -> bool:
    target = out / row["problem_id"] / row["submission_id"]
    return (target / "facts.jsonl").is_file() and (target / "summary.json").is_file()


def framac_version() -> str:
    result = subprocess.run([frama_c.frama_c(), "-version"], capture_output=True, text=True, check=True)
    return result.stdout.strip()


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def settings(config_path: Path, version: str) -> dict:
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    tools = list(config.get("tools") or (["eva", "wp"] if config.get("wp") else ["eva"]))
    canonical = json.dumps(config, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return {
        "frama_c_version": version,
        "tools": tools,
        "timeout": float(config["timeout"]),
        "config_sha256": hashlib.sha256(canonical).hexdigest(),
        "plugin_sha256": file_sha256(frama_c.plugin()),
        "libc_models_sha256": {path.name: file_sha256(path) for path in sorted(FIXPOINT_LIBC.glob("*.c"))},
    }


def record_settings(out: Path, current: dict) -> None:
    path = out / "extraction.json"
    if path.is_file():
        previous = json.loads(path.read_text(encoding="utf-8"))
        if previous != current:
            raise SystemExit(
                f"{path} was written with other settings:\n  {previous}\nnow:\n  {current}\n"
                "Use a fresh --out for different settings."
            )
        return
    out.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(current, indent=2) + "\n", encoding="utf-8")


def extract_row(spec: str, out: str, tools: list[str], timeout: float) -> tuple[str, str | None, float]:
    """Worker: returns (spec, error or None, seconds). One CPU per program (WP provers get jobs=1)."""
    start = time.monotonic()
    try:
        cli.extract_one(Path(spec), Path(out), tools, 1, timeout)
        return spec, None, time.monotonic() - start
    except subprocess.TimeoutExpired:
        return spec, f"timeout after {timeout:g}s", time.monotonic() - start
    except Exception as error:  # one broken program must not stop the batch
        message = str(error).strip().splitlines()
        return spec, (message[-1] if message else type(error).__name__)[:500], time.monotonic() - start


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--corpus", type=Path, default=Path(os.environ.get("P2_OUT") or "data/p2/codenet"))
    parser.add_argument("--manifest", type=Path,
                        help="rows to extract (default: <corpus>/manifest.jsonl; use the decontaminated kept.jsonl)")
    parser.add_argument("--out", type=Path, help="facts root (default: <corpus>/facts)")
    parser.add_argument("--config", type=Path, default=ROOT / "configs/p2_codenet.yaml")
    parser.add_argument("--jobs", type=int, default=os.cpu_count() or 1)
    parser.add_argument("--shard", type=parse_shard, default=(0, 1))
    parser.add_argument("--limit", type=int, help="process at most this many pending rows (pilot runs)")
    args = parser.parse_args()
    out = args.out or args.corpus / "facts"

    current = settings(args.config, framac_version())
    selection = args.corpus / "selection.json"
    if selection.is_file():  # the specs carry eva_args etc.: they must come from this config
        made_with = json.loads(selection.read_text(encoding="utf-8"))["config_sha256"]
        if made_with != current["config_sha256"]:
            raise SystemExit(f"{selection} was made with another config ({made_with[:12]}); rerun codenet_corpus.py")
    record_settings(out, current)

    shard_index, shard_count = args.shard
    rows = [row for i, row in enumerate(load_manifest(args.manifest or args.corpus / "manifest.jsonl")) if i % shard_count == shard_index]
    pending = [row for row in rows if not done(out, row)]
    if args.limit is not None:
        pending = pending[: args.limit]
    print(f"shard {shard_index}/{shard_count}: {len(rows)} rows, {len(rows) - len(pending)} done, "
          f"{len(pending)} to run with {args.jobs} jobs", flush=True)

    failed_log = out / "failed.jsonl"
    n_ok = n_failed = 0
    seconds = 0.0
    with concurrent.futures.ProcessPoolExecutor(max_workers=args.jobs) as pool, \
            failed_log.open("a", encoding="utf-8") as failures:
        futures = {
            pool.submit(
                extract_row,
                str(args.corpus / "specs" / row["problem_id"] / f"{row['submission_id']}.yaml"),
                str(out),
                current["tools"],
                current["timeout"],
            ): row
            for row in pending
        }
        for k, future in enumerate(concurrent.futures.as_completed(futures), 1):
            row = futures[future]
            try:
                _, error, elapsed = future.result()
            except concurrent.futures.process.BrokenProcessPool:
                # A worker died (e.g. out of memory): the pool is unusable and the rows still pending are not failures.
                pool.shutdown(wait=False, cancel_futures=True)
                raise SystemExit(f"a worker process died after {k - 1} rows ({n_failed} failed); rerun to resume")
            seconds += elapsed
            if error is None:
                n_ok += 1
            else:
                n_failed += 1
                failures.write(json.dumps({"problem_id": row["problem_id"], "submission_id": row["submission_id"],
                                           "error": error, "seconds": round(elapsed, 1)}) + "\n")
                failures.flush()
            if k % 500 == 0 or k == len(futures):
                print(f"{k}/{len(futures)} ok={n_ok} failed={n_failed} "
                      f"mean={seconds / k:.1f}s/program", flush=True)
    if n_failed:
        raise SystemExit(f"{n_failed} program(s) failed; see {failed_log} (rerun retries them)")


if __name__ == "__main__":
    main()
