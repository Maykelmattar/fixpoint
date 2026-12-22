"""Phase 2 CodeNet corpus selection (scripts/p2/codenet_corpus.py) and extraction runner."""

import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
GOOD = "#include <stdio.h>\nint main(void) {{ int x; scanf(\"%d\", &x); printf(\"%d\\n\", x + {k}); return 0; }}\n"
BROKEN = "int main(void) { return undeclared_symbol; }\n"


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


corpus = load("codenet_corpus", ROOT / "scripts/p2/codenet_corpus.py")
runner = load("extract_codenet", ROOT / "scripts/p2/extract_codenet.py")


def make_codenet(root: Path, problems: dict[str, list[tuple[str, str, str, str]]]) -> Path:
    """problems: id -> [(submission, language, status, source)]."""
    (root / "metadata").mkdir(parents=True)
    (root / "derived/input_output").mkdir(parents=True)
    (root / "metadata/problem_list.csv").write_text("id,name\n")
    for problem, rows in problems.items():
        lines = ["submission_id,problem_id,user_id,date,language,original_language,filename_ext,status,"
                 "cpu_time,memory,code_size,accuracy"]
        for submission, language, status, source in rows:
            ext = "c" if language == "C" else "py"
            lines.append(f"{submission},{problem},u1,0,{language},{language},{ext},{status},0,0,0,1/1")
            folder = root / "data" / problem / language
            folder.mkdir(parents=True, exist_ok=True)
            (folder / f"{submission}.{ext}").write_text(source)
        (root / "metadata" / f"{problem}.csv").write_text("\n".join(lines) + "\n")
    return root


def config(tmp: Path, **overrides) -> Path:
    raw = yaml.safe_load((ROOT / "configs/p2_codenet.yaml").read_text())
    raw.update(overrides)
    path = tmp / "config.yaml"
    path.write_text(yaml.safe_dump(raw))
    return path


def manifest(out: Path) -> list[dict]:
    return [json.loads(line) for line in (out / "manifest.jsonl").read_text().splitlines()]


def test_normalize_keeps_literals_and_drops_comments():
    a = 'int main(){ /* c */ printf("a  b // not a comment"); // tail\n return 0; }'
    b = 'int main(){\n\n printf("a  b // not a comment");\n\treturn 0;}'
    assert corpus.normalize_c(a).replace(" ", "") == corpus.normalize_c(b).replace(" ", "")
    assert '"a  b // not a comment"' in corpus.normalize_c(a)


@pytest.mark.skipif(shutil.which("gcc") is None, reason="gcc not installed")
def test_selection_filters_counts_and_determinism(tmp_path):
    codenet = make_codenet(tmp_path / "codenet", {
        "p00001": [
            ("s001", "C", "Accepted", GOOD.format(k=1)),
            ("s002", "C", "Accepted", GOOD.format(k=1).replace("int x;", "int x; /* same code */")),  # dup
            ("s003", "C", "Wrong Answer", GOOD.format(k=3)),
            ("s004", "Python", "Accepted", "print(1)\n"),
            ("s005", "C", "Accepted", BROKEN),
            *[(f"s1{i:02d}", "C", "Accepted", GOOD.format(k=100 + i)) for i in range(6)],
        ],
        "p00002": [("s201", "C", "Accepted", GOOD.format(k=201))],
        "p00003": [("s301", "C", "Accepted", GOOD.format(k=301))],
        "p00004": [("s401", "C", "Accepted", GOOD.format(k=401))],
    })
    (codenet / "derived/input_output/no_solutions.txt").write_text("p00003\n")
    (codenet / "derived/input_output/unverified_accepted_solutions.txt").write_text("p00004\n")
    cfg = config(tmp_path, per_problem_cap=4, exclude_problems=["p00002"], target_pool_size=3)

    out = tmp_path / "out"
    selection = corpus.select_corpus(codenet, cfg, out, jobs=2)
    counts = selection["counts"]
    assert counts["c_accepted_rows"] == 12
    assert counts["dropped_excluded_problem"] == 1
    assert counts["dropped_no_solutions"] == 1
    assert counts["dropped_unverified"] == 1
    assert counts["dropped_compile_fail"] == 1
    assert counts["dropped_duplicate"] == 1
    assert counts["after_dedup"] == 7 and counts["dropped_problem_cap"] == 3
    rows = manifest(out)
    assert len(rows) == 4 and {r["problem_id"] for r in rows} == {"p00001"}
    assert "s005" not in {r["submission_id"] for r in rows}
    assert selection["pool_check"] == {"target_min": 3, "selected": 4, "margin": 1, "exceeds_target": True}

    # Same seed: identical manifest (also when the compile cache is reused); another seed: another sample.
    again = tmp_path / "again"
    corpus.select_corpus(codenet, cfg, again, jobs=1, cache_path=out / "compile_cache.sqlite")
    assert manifest(again) == rows
    other = tmp_path / "other"
    corpus.select_corpus(codenet, config(tmp_path, per_problem_cap=4, seed=7, exclude_problems=["p00002"]),
                         other, jobs=1, cache_path=out / "compile_cache.sqlite")
    assert {r["submission_id"] for r in manifest(other)} != {r["submission_id"] for r in rows}

    # Each spec loads as a Target pointing at the original source.
    sys.path.insert(0, str(ROOT / "src"))
    from fixpoint.spec import Target

    for row in rows:
        target = Target.load(out / "specs" / row["problem_id"] / f"{row['submission_id']}.yaml")
        assert target.sources == [Path(row["path"])]
        assert target.name == f"{row['problem_id']}/{row['submission_id']}" and not target.lib_entry


def test_shard_and_done(tmp_path):
    assert runner.parse_shard("2/3") == (2, 3)
    for bad in ("3/3", "-1/2", "0/0"):
        with pytest.raises(Exception):
            runner.parse_shard(bad)
    row = {"problem_id": "p1", "submission_id": "s1"}
    target = tmp_path / "p1/s1"
    target.mkdir(parents=True)
    (target / "facts.jsonl").write_text("")
    assert not runner.done(tmp_path, row)  # summary.json missing: a crashed run is redone
    (target / "summary.json").write_text("{}")
    assert runner.done(tmp_path, row)


def test_settings_mismatch_stops(tmp_path):
    current = {"frama_c_version": "32.1", "tools": ["eva"], "timeout": 120.0, "config_sha256": "a"}
    runner.record_settings(tmp_path, current)
    runner.record_settings(tmp_path, current)
    with pytest.raises(SystemExit):
        runner.record_settings(tmp_path, {**current, "frama_c_version": "31.0"})


def run_extract(tmp_path: Path, corpus_dir: Path, *extra: str, framac: str,
                plugin: str | None = None) -> subprocess.CompletedProcess:
    env = {**os.environ, "FRAMAC": framac}
    if plugin is not None:
        env["FIXPOINT_PLUGIN"] = plugin
    return subprocess.run(
        [sys.executable, str(ROOT / "scripts/p2/extract_codenet.py"), "--corpus", str(corpus_dir),
         "--out", str(tmp_path / "facts"), "--jobs", "2", *extra],
        capture_output=True, text=True, env=env,
    )


def fake_corpus(tmp_path: Path, n: int) -> Path:
    corpus_dir = tmp_path / "corpus"
    rows = []
    for i in range(n):
        source = tmp_path / f"s{i}.c"
        source.write_text(GOOD.format(k=i))
        spec = corpus_dir / "specs" / "p1" / f"s{i}.yaml"
        spec.parent.mkdir(parents=True, exist_ok=True)
        spec.write_text(yaml.safe_dump({"name": f"p1/s{i}", "sources": [str(source)], "machdep": "x86_64"}))
        rows.append({"problem_id": "p1", "submission_id": f"s{i}", "path": str(source)})
    (corpus_dir / "manifest.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    return corpus_dir


def test_failures_are_logged_and_shards_split(tmp_path):
    fake = tmp_path / "frama-c"
    fake.write_text('#!/usr/bin/env bash\nif [[ $1 == -version ]]; then echo 32.1; exit 0; fi\nexit 3\n')
    fake.chmod(0o755)
    corpus_dir = fake_corpus(tmp_path, 5)
    (tmp_path / "x.cmxs").write_bytes(b"stub plugin")
    res = run_extract(tmp_path, corpus_dir, "--shard", "1/2", framac=str(fake), plugin=str(tmp_path / "x.cmxs"))
    assert res.returncode != 0
    failed = [json.loads(line) for line in (tmp_path / "facts/failed.jsonl").read_text().splitlines()]
    assert sorted(f["submission_id"] for f in failed) == ["s1", "s3"]
    assert all("frama-c failed" in f["error"] for f in failed)
    assert json.loads((tmp_path / "facts/extraction.json").read_text())["frama_c_version"] == "32.1"


FRAMAC = os.environ.get("FRAMAC") or shutil.which("frama-c")


@pytest.mark.skipif(FRAMAC is None, reason="Frama-C not installed")
def test_real_extraction_resumes(tmp_path):
    corpus_dir = fake_corpus(tmp_path, 2)
    res = run_extract(tmp_path, corpus_dir, framac=FRAMAC)
    assert res.returncode == 0, res.stdout + res.stderr
    facts = [json.loads(line) for line in (tmp_path / "facts/p1/s0/facts.jsonl").read_text().splitlines()]
    assert any(f["kind"] == "value" and f["function"] == "main" for f in facts)
    again = run_extract(tmp_path, corpus_dir, framac=FRAMAC)
    assert "2 done, 0 to run" in again.stdout
