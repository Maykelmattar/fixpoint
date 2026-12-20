"""Toolchain checker and pass@1 scorer for CRUXEval-X outputs.

Reads the authors' `<lang>_input.json` and `<lang>_output.json` outputs (either already
executed by `inference/infer_vllm.py` with boolean `res`, or unevaluated `--codabench`
records containing `code` and `answer`) and computes pass@1 per language and task using
the authors' MultiPL-E evaluator (`third_party/cruxeval-x/MutiPL-E/evaluation/src`).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import sys

# Exact 19-language list and order from third_party/cruxeval-x/script/infer_vllm.bash.
ALL_LANGS: tuple[str, ...] = (
    "java",
    "cpp",
    "cs",
    "d",
    "go",
    "jl",
    "js",
    "lua",
    "php",
    "pl",
    "py",
    "r",
    "rb",
    "rkt",
    "rs",
    "scala",
    "sh",
    "swift",
    "ts",
)

TASKS: tuple[str, ...] = ("input", "output")

DEFAULT_CRUXEVAL_X_DIR = Path(__file__).resolve().parents[2] / "third_party/cruxeval-x"


def aligned_ids(cruxeval_x_dir: Path) -> set[int]:
    """Problem ids present in all 19 languages of datasets/cruxeval_preprocessed (501 at 5c005eb7).

    The paper's benchmark is the problems aligned across languages (Section 2.3.3, "500 entries"), and its
    published numbers use this set: the authors' released phi-1 Java outputs give exactly the leaderboard's
    2.8 (input) and 4.6 (output) on it, against 2.9 and 3.6 over all 698 Java problems.
    """
    per_lang = []
    for lang in ALL_LANGS:
        path = cruxeval_x_dir / "datasets/cruxeval_preprocessed" / f"{lang}.jsonl"
        per_lang.append({json.loads(line)["id"] for line in path.read_text(encoding="utf-8").splitlines() if line.strip()})
    return set.intersection(*per_lang)

# Mirrors third_party/cruxeval-x/inference/untils.py (with `py` added by cruxeval-x.patch).
INPUT_MAP: dict[str, str] = {
    "cpp": "candidate(????)",
    "cs": "F(????)",
    "d": "candidate(????)",
    "go": "candidate(????)",
    "java": "f(????)",
    "jl": "candidate(????)",
    "js": "candidate(????)",
    "lua": "candidate(????)",
    "php": "candidate(????)",
    "pl": "$candidate->(????)",
    "py": "candidate(????)",
    "r": "candidate(????)",
    "rb": "candidate.call(????)",
    "rkt": "(candidate ????)",
    "rs": "candidate(????)",
    "scala": "f(????)",
    "sh": "$(candidate ????)",
    "swift": "f(????)",
    "ts": "candidate(????)",
}

LANG_MAP: dict[str, str] = {
    "java": "java",
    "cpp": "cpp",
    "go": "go_test.go",
    "cs": "cs",
    "d": "humaneval_to_dlang.py",
    "jl": "julia",
    "js": "javascript",
    "php": "php",
    "pl": "pl",
    "py": "py",
    "r": "humaneval_to_r.py",
    "lua": "lua",
    "rb": "ruby",
    "rkt": "racket",
    "rs": "rust",
    "scala": "scala",
    "sh": "sh",
    "swift": "swift",
    "ts": "ts",
}

# Toolchains invoked by third_party/cruxeval-x/MutiPL-E/evaluation/src/eval_*.py and
# installed by third_party/cruxeval-x/docker/Dockerfile.
# Format: lang -> (required binaries on PATH, required extra files, human note).
TOOLCHAINS: dict[str, tuple[tuple[str, ...], tuple[str, ...], str]] = {
    "java": (("javac", "java"), ("/usr/multiple/javatuples-1.2.jar",), "JDK + javatuples-1.2.jar"),
    "cpp": (("g++",), (), "g++ with -std=c++17 (build-essential)"),
    "cs": (("csc", "mono"), (), "mono-devel"),
    "d": (("rdmd",), (), "dmd-compiler"),
    "go": (("go",), (), "golang-go"),
    "jl": (("julia",), (), "julia"),
    "js": (("node",), (), "nodejs"),
    "lua": (("lua",), (), "lua5.3 + lua-unit"),
    "php": (("php",), (), "php-cli"),
    "pl": (("perl",), (), "perl + libtest-deep-perl"),
    "py": (("python3",), (), "python3"),
    "r": (("Rscript",), (), "r-base"),
    "rb": (("ruby",), (), "ruby"),
    "rkt": (("racket",), (), "racket"),
    "rs": (("rustc",), (), "rustc"),
    "scala": (("scalac", "scala"), (), "scala"),
    "sh": (("bash",), (), "bash"),
    "swift": (("swiftc",), (), "swift"),
    "ts": (("tsc", "node"), (), "typescript + nodejs"),
}

# Authors' inference settings from third_party/cruxeval-x/inference/infer_vllm.py,
# script/infer_vllm.bash, and datasets/examples/.
UPSTREAM_SETTINGS: dict[str, object] = {
    "few_shot": 3,
    "temperature": 0,
    "n_samples": 1,
    "max_tokens": 512,
    "stop": ["[/ANSWER]"],
    "max_model_len": 2048,
    "max_num_batched_tokens": 2048,
    "max_num_seqs": 10,
    "gpu_memory_utilization": 0.85,
    "tot_data_num": 800,
    "chat_template": False,
}


def parse_langs(spec: str) -> list[str]:
    """Parse LANGS (`cpp`, `all`, or space/comma-separated language codes)."""
    raw = spec.strip()
    if not raw:
        raise ValueError("LANGS must not be empty")
    if raw.lower() == "all":
        return list(ALL_LANGS)
    tokens = [tok for part in raw.replace(",", " ").split() if (tok := part.strip())]
    if not tokens:
        raise ValueError("LANGS must not be empty")
    seen: set[str] = set()
    langs: list[str] = []
    for tok in tokens:
        if tok == "all":
            for lang in ALL_LANGS:
                if lang not in seen:
                    seen.add(lang)
                    langs.append(lang)
            continue
        if tok not in TOOLCHAINS:
            valid = ", ".join(ALL_LANGS)
            raise ValueError(f"Unknown CRUXEval-X language {tok!r}; expected 'all' or one of: {valid}")
        if tok not in seen:
            seen.add(tok)
            langs.append(tok)
    return langs


def check_toolchains(langs: list[str]) -> list[str]:
    """Return human-readable errors for any missing toolchain required by `langs`."""
    missing: list[str] = []
    for lang in langs:
        if lang not in TOOLCHAINS:
            missing.append(f"{lang}: unknown language")
            continue
        binaries, extra_paths, note = TOOLCHAINS[lang]
        absent_bins = [b for b in binaries if shutil.which(b) is None]
        absent_files = [p for p in extra_paths if not Path(p).exists()]
        if absent_bins or absent_files:
            parts: list[str] = []
            if absent_bins:
                parts.append("missing executable(s): " + ", ".join(absent_bins))
            if absent_files:
                parts.append("missing file(s): " + ", ".join(absent_files))
            missing.append(
                f"{lang} ({note}): {'; '.join(parts)} "
                "(see code-bench/third_party/cruxeval-x/docker/Dockerfile)"
            )
    return missing


def eval_with_upstream(cruxeval_x_dir: Path, lang: str, code: str) -> dict:
    """Execute `code` with the authors' MultiPL-E evaluator (`containerized_eval.py`)."""
    eval_src = (cruxeval_x_dir / "MutiPL-E" / "evaluation" / "src").resolve()
    if not (eval_src / "containerized_eval.py").is_file():
        raise FileNotFoundError(f"CRUXEval-X MultiPL-E evaluator not found at {eval_src}")
    eval_src_str = str(eval_src)
    if eval_src_str not in sys.path:
        sys.path.insert(0, eval_src_str)
    import containerized_eval  # type: ignore[import-not-found]

    return containerized_eval.eval_string_script(LANG_MAP[lang], code)


def _substitute_answer(code: str, answer: str, lang: str, task: str) -> str:
    """Apply the exact substitution from third_party/cruxeval-x/inference/infer_vllm.py."""
    clean = answer.strip()
    if task == "output":
        return code.replace("????", clean)
    return code.replace(INPUT_MAP[lang], clean)


def score_task_records(
    records: list[dict],
    lang: str,
    task: str,
    cruxeval_x_dir: Path | None = None,
    *,
    re_eval: bool = False,
) -> dict[str, float | int]:
    """Compute pass@1 for one `<lang>_<task>.json` list in the authors' format.

    Records with boolean `res` (written by `infer_vllm.py`) are counted directly unless
    `re_eval=True`. Records with `code` and `answer` but no boolean `res` (the authors'
    `--codabench` format) are executed via MultiPL-E. Records with `res == 0` and no
    `code` represent problems absent from this language split and are excluded from the
    denominator.
    """
    passed = 0
    total = 0
    skipped = 0
    checked_toolchain = False

    for item in records:
        res = item.get("res")
        if isinstance(res, bool) and not re_eval:
            total += 1
            if res:
                passed += 1
            continue
        if "code" in item and "answer" in item:
            if not checked_toolchain:
                errors = check_toolchains([lang])
                if errors:
                    raise RuntimeError("Missing toolchain for CRUXEval-X scoring:\n  " + "\n  ".join(errors))
                if cruxeval_x_dir is None:
                    raise ValueError("--cruxeval-x-dir is required to execute unevaluated CRUXEval-X outputs")
                checked_toolchain = True
            code = item["code"]
            if not isinstance(res, bool):
                code = _substitute_answer(code, str(item["answer"]), lang, task)
            exec_output = eval_with_upstream(cruxeval_x_dir, lang, code)
            total += 1
            if exec_output["status"] == "OK":
                passed += 1
            continue
        skipped += 1

    pass_at_1 = passed / total if total else 0.0
    return {
        "pass@1": pass_at_1,
        "pass@1_pct": round(100.0 * pass_at_1, 2),
        "passed": passed,
        "total": total,
        "skipped": skipped,
    }


def score_run(
    run_dir: Path,
    langs: list[str],
    cruxeval_x_dir: Path | None = None,
    *,
    model: str | None = None,
    re_eval: bool = False,
) -> dict:
    """Score all `<lang>_{input,output}.json` files under `run_dir`."""
    aligned = aligned_ids(cruxeval_x_dir or DEFAULT_CRUXEVAL_X_DIR)
    scores: dict[str, dict[str, dict[str, float | int]]] = {}
    aligned_scores: dict[str, dict[str, dict[str, float | int]]] = {}
    for lang in langs:
        scores[lang] = {}
        aligned_scores[lang] = {}
        for task in TASKS:
            path = run_dir / f"{lang}_{task}.json"
            if not path.is_file():
                raise FileNotFoundError(f"Expected CRUXEval-X output file not found: {path}")
            records = json.loads(path.read_text(encoding="utf-8"))
            scores[lang][task] = score_task_records(
                records,
                lang,
                task,
                cruxeval_x_dir=cruxeval_x_dir,
                re_eval=re_eval,
            )
            aligned_scores[lang][task] = score_task_records(
                [r for r in records if r.get("id") in aligned],
                lang,
                task,
                cruxeval_x_dir=cruxeval_x_dir,
                re_eval=re_eval,
            )

    def mean_over_langs(table: dict) -> dict[str, dict[str, float | int]]:
        out = {}
        for task in TASKS:
            vals = [float(table[lang][task]["pass@1"]) for lang in langs]
            avg = sum(vals) / len(vals) if vals else 0.0
            out[task] = {"pass@1": avg, "pass@1_pct": round(100.0 * avg, 2), "n_langs": len(vals)}
        return out

    average: dict[str, dict[str, float | int]] = {}
    for task in TASKS:
        vals = [float(scores[lang][task]["pass@1"]) for lang in langs]
        avg = sum(vals) / len(vals) if vals else 0.0
        average[task] = {
            "pass@1": avg,
            "pass@1_pct": round(100.0 * avg, 2),
            "n_langs": len(vals),
        }

    result: dict[str, object] = {
        "benchmark": "cruxeval-x",
        "run": str(run_dir),
        "langs": langs,
        "settings": dict(UPSTREAM_SETTINGS),
        # Primary, comparable with the paper and leaderboard: the problems present in all 19 languages.
        "aligned_scores": aligned_scores,
        "aligned_average": mean_over_langs(aligned_scores),
        "n_aligned": len(aligned),
        # Diagnostic: every problem available in each language, as infer_vllm.py evaluates them.
        "scores": scores,
        "average": average,
    }
    if model is not None:
        result["model"] = model
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--langs", default="cpp", help="Language spec: 'cpp', 'all', or comma/space-separated list")
    parser.add_argument("--format-langs", action="store_true", help="Print Python list literal for infer_vllm.py")
    parser.add_argument("--check-toolchains", action="store_true", help="Verify toolchains for --langs and exit")
    parser.add_argument("--run", type=Path, help="Run directory containing <lang>_{input,output}.json")
    parser.add_argument("--cruxeval-x-dir", type=Path, help="Path to third_party/cruxeval-x checkout")
    parser.add_argument("--model", help="Model identifier or checkpoint path to record in score.json")
    parser.add_argument("--output", type=Path, help="Where to write score.json (default: <run>/score.json)")
    parser.add_argument("--re-eval", action="store_true", help="Re-execute records even if boolean `res` is present")
    args = parser.parse_args(argv)

    try:
        langs = parse_langs(args.langs)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.format_langs:
        print(repr(langs))
        return 0

    if args.check_toolchains:
        errors = check_toolchains(langs)
        if errors:
            print(
                "Missing required toolchain(s) for CRUXEval-X execution scoring:\n  " + "\n  ".join(errors),
                file=sys.stderr,
            )
            return 1
        return 0

    if args.run is None:
        parser.error("--run is required unless --format-langs or --check-toolchains is set")

    try:
        summary = score_run(
            args.run,
            langs,
            cruxeval_x_dir=args.cruxeval_x_dir,
            model=args.model,
            re_eval=args.re_eval,
        )
    except (FileNotFoundError, RuntimeError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    output_path = args.output or (args.run / "score.json")
    payload = json.dumps(summary, indent=2) + "\n"
    output_path.write_text(payload, encoding="utf-8")
    print(payload, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
