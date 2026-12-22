"""Phase 2 decontamination (src/fixpoint/decontam.py, scripts/p2/decontaminate.py)."""

import importlib.util
import json
import random
import sys
from pathlib import Path

import pytest

from fixpoint import decontam

ROOT = Path(__file__).resolve().parents[1]

PROGRAM = """
#include <stdio.h>
int count_primes(int limit) {
    int count = 0;
    for (int n = 2; n <= limit; n++) {
        int prime = 1;
        for (int d = 2; d * d <= n; d++) { if (n % d == 0) { prime = 0; break; } }
        if (prime) count++;
    }
    return count;
}
int main(void) { int limit; scanf("%d", &limit); printf("%d\\n", count_primes(limit)); return 0; }
"""
RENAMED = """#include <stdio.h>
/* same program, other names, literals and layout */
int f(int m){int c=0;for(int k=2;k<=m;k++){int p=1;
  for(int q=2;q*q<=k;q++){if(k%q==0){p=0;break;}}   if(p)c++;}return c;}
int main(void){int x;scanf("%ld",&x);printf("%d -\\n",f(x));return 0;}
"""
NEAR = PROGRAM.replace("if (prime) count++;", "if (prime) count++;\n        if (count > limit) break;")
UNRELATED = """
#include <string.h>
struct node { struct node *next; char key[32]; };
static struct node *find(struct node *head, const char *key) {
    while (head && strcmp(head->key, key) != 0) head = head->next;
    return head;
}
void push(struct node **head, struct node *n) { n->next = *head; *head = n; }
"""


def load_script(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts/p2" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def test_normalization_is_invariant_to_names_literals_and_layout():
    assert decontam.normalize_c_tokens(PROGRAM) == decontam.normalize_c_tokens(RENAMED)
    tokens = decontam.normalize_c_tokens('int x = 0x1F; char *s = "a b"; // c\nreturn x;')
    assert tokens == ["int", "ID", "=", "NUM", ";", "char", "*", "ID", "=", "STR", ";", "return", "ID", ";"]


def test_near_duplicate_caught_and_unrelated_kept():
    index = decontam.LSHIndex(decontam.DecontamConfig())
    index.add_code("poj104", "test:1", PROGRAM)
    index.add_code("devign", "test:2", UNRELATED)
    assert decontam.exact_jaccard(decontam.code_shingles(NEAR), decontam.code_shingles(PROGRAM)) >= 0.8
    for code in (RENAMED, NEAR):
        match = index.query_code(code)
        assert match is not None and (match.eval_set, match.item_id) == ("poj104", "test:1")
    other = UNRELATED.replace("strcmp", "strcasecmp").replace("next", "link") + "int g(void){return 1;}\n"
    assert index.query_code(PROGRAM.replace("count_primes", "h")).jaccard == 1.0
    assert index.query_code("int main(void) { double a[4]; return (int)a[0] / 2; }") is None
    assert index.query_code(other) is not None  # renamed identifiers still match their original


def test_lsh_recall_matches_brute_force():
    pytest.importorskip("numpy")
    rng = random.Random(0)
    vocab = ["int", "ID", "=", "NUM", ";", "(", ")", "{", "}", "+", "if", "for", "<", "return", "*", "[", "]"]
    bases = [[rng.choice(vocab) for _ in range(120)] for _ in range(40)]
    config = decontam.DecontamConfig()
    index = decontam.LSHIndex(config)
    eval_shingles = []
    for i, tokens in enumerate(bases):
        sh = decontam.shingle_hashes(tokens)
        eval_shingles.append(sh)
        index.add_prepared("synthetic", str(i), sh, index.hasher.signature(sh))
    index.freeze()
    queries = []
    for tokens in bases:  # light edits: true matches; heavy edits: mostly non-matches
        for edits in (2, 4, 40):
            mutated = list(tokens)
            for _ in range(edits):
                mutated[rng.randrange(len(mutated))] = rng.choice(vocab)
            queries.append(mutated)
    found = missed = 0
    for tokens in queries:
        sh = decontam.shingle_hashes(tokens)
        best = max((decontam.exact_jaccard(sh, e), -i) for i, e in enumerate(eval_shingles))
        match = index.find_best_match(sh, index.hasher.signature(sh))
        if best[0] >= config.jaccard_threshold:
            found += match is not None and match.jaccard == best[0]
            missed += match is None
        else:
            assert match is None  # exact verification: no false positives
    assert found >= 40 and missed == 0


def test_identical_problem_clusters_twins(tmp_path):
    clusters = tmp_path / "identical_problem_clusters"
    clusters.write_text("p00002,p00001\np00003,p00004,p00005,p00006\n")
    groups = decontam.load_identical_problem_clusters(clusters)
    excluded = decontam.expand_excluded_problems({"p00001": ("traced_exec", "eval_problem:p00001")}, groups)
    assert set(excluded) == {"p00001", "p00002"} and excluded["p00002"].twin_of == "p00001"


def test_project_match_uses_top_level_directory_only(tmp_path):
    cfg = tmp_path / "projects.yaml"
    cfg.write_text("projects:\n  - {name: ffmpeg, eval_sets: [devign]}\n")
    excluder = decontam.ProjectExcluder.load(cfg)
    excluder.add_dynamic_projects({"src": {"primevul"}})
    assert excluder.match_item({"path": "ffmpeg-6.1/libavcodec/h264.c"}).name == "ffmpeg"
    assert excluder.match_item({"path": "zlib/src/inflate.c"}) is None
    assert excluder.match_item({"path": "zlib/inflate.c", "project": "FFmpeg"}).name == "ffmpeg"


def test_traced_exec_split_matches_traced_log():
    split = load_script("traced_exec_split")
    lines = [f"p{2 * i:05},p{2 * i + 1:05}\n" for i in range(152)] + ["p00400,p00401,p00402,p00403\n"]
    test, valid, train = split.split("".join(lines))
    assert (len(test), len(valid), len(train)) == split.EXPECTED


def write_eval_sets(root: Path) -> dict[str, Path]:
    traced = root / "traced"
    (traced / "clone").mkdir(parents=True)
    (traced / "clone/test.jsonl").write_text(json.dumps({"index": "7", "code": PROGRAM}) + "\n")
    for sub in ("CodeXGLUE", "ReVEAL", "D2A"):
        (traced / "vul_detect" / sub).mkdir(parents=True)
        (traced / "vul_detect" / sub / "test_func.csv").write_text(
            "idx,func\n" + f'1,"{UNRELATED.replace(chr(34), chr(34) * 2)}"\n')
    exec_dir = root / "traced_exec"
    exec_dir.mkdir()
    (exec_dir / "test_problems.txt").write_text("p00010\n")
    primevul = root / "primevul"
    primevul.mkdir()
    (primevul / "primevul_test.jsonl").write_text(json.dumps({"idx": 1, "project": "openssl", "func": "int a;"}) + "\n")
    eval_jsonl = root / "tasks/eval.jsonl"
    eval_jsonl.parent.mkdir()
    eval_jsonl.write_text("")
    cpp = root / "cpp.json"
    cpp.write_text(json.dumps([{"id": "c0", "code": "#include <vector>\nint f(std::vector<int> v) { return v[0]; }"}]))
    clusters = root / "clusters"
    clusters.write_text("p00010,p00011\n")
    return {"traced": traced, "exec": exec_dir, "primevul": primevul, "eval": eval_jsonl, "cpp": cpp,
            "clusters": clusters}


def test_end_to_end_outputs_and_missing_sets(tmp_path):
    pytest.importorskip("numpy")
    script = load_script("decontaminate")
    paths = write_eval_sets(tmp_path / "eval")
    root = tmp_path / "codenet"
    rows = []
    for pid, sid, code in [("p00001", "s1", RENAMED), ("p00001", "s2", UNRELATED.replace("key", "k") + "int z;"),
                           ("p00002", "s3", "int main(void){double d=1.5;return d>1?0:1;}"),
                           ("p00011", "s4", "int main(void){return 0;}")]:
        path = root / "data" / pid / "C" / f"{sid}.c"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(code)
        rows.append({"submission_id": sid, "problem_id": pid, "path": str(path), "sha256": "x"})
    manifest = tmp_path / "manifest.jsonl"
    manifest.write_text("".join(json.dumps(r) + "\n" for r in rows))
    out = tmp_path / "out"
    argv = ["--manifest", str(manifest), "--out", str(out), "--traced-dir", str(paths["traced"]),
            "--traced-exec", str(paths["exec"]), "--primevul-dir", str(paths["primevul"]),
            "--static-facts-eval", str(paths["eval"]), "--targets-dir", str(tmp_path / "none"),
            "--cruxeval-x", str(paths["cpp"]), "--clusters", str(paths["clusters"]), "--source-root", str(root),
            "--jobs", "2"]
    counts = script.run(script.parse_args(argv))
    assert counts == {"manifest": 4, "kept": 1, "removed": 3, "excluded_problems": 2}
    removed = {r["submission_id"]: r for r in map(json.loads, (out / "removed.jsonl").read_text().splitlines())}
    assert removed["s1"]["reason"] == "near_dup" and removed["s1"]["matched_eval_set"] == "poj104"
    assert removed["s1"]["matched_item_id"] == "test:7" and removed["s1"]["jaccard"] == 1.0
    assert removed["s2"]["reason"] == "near_dup" and removed["s2"]["matched_eval_set"] in ("devign", "d2a", "reveal")
    assert removed["s4"]["reason"] == "problem" and removed["s4"]["matched_item_id"].startswith("twin_of:p00010")
    assert [json.loads(line)["submission_id"] for line in (out / "kept.jsonl").read_text().splitlines()] == ["s3"]
    assert (out / "exclude_problems.txt").read_text() == "p00010\np00011\n"
    log = (out / "decontamination.log").read_text()
    for field in ("jaccard_threshold: 0.8", "  - near_dup: 2", "  - problem: 1", "  - poj104: 1",
                  "## Input SHA-256 Hashes", "allowed_missing_eval_sets: none", "files/s", "Static-facts sources not found"):
        assert field in log

    (paths["cpp"]).unlink()
    with pytest.raises(decontam.MissingEvalSetError):
        script.run(script.parse_args(argv))
    script.run(script.parse_args([*argv, "--allow-missing", "cruxeval_x_cpp"]))
    assert "cruxeval_x_cpp: MISSING (allowed)" in (out / "decontamination.log").read_text()
