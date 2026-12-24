import json
import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/dashboard/build.py"
SPEC = "agent-tasks/foo.md"
PR = {"headRefName": "codex/foo", "state": "OPEN", "url": "https://example.org/pr/1"}
TEST_PATH = "code-bench/data/traced/vul_detect/devign/test_func.csv"
TRAIN_PATH = "data/codenet/p00001.c"


def write(repo: Path, path: str, content: str) -> None:
    file = repo / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(content)


def git(repo: Path, *args: str, **env: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, env={**os.environ, **env})


def oid(repo: Path, ref: str = "HEAD") -> str:
    return subprocess.check_output(["git", "rev-parse", ref], cwd=repo, text=True).strip()


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "user.name", "Test")
    git(root, "config", "user.email", "test@example.org")
    for path in ["docs/plan_index.yaml", "configs/protected_data.yaml"]:
        write(root, path, (ROOT / path).read_text())
    write(root, "scripts/fairness/check_group.py", "def check_group(path): return []\n")
    write(root, "docs/preregistration/E2.md", "Plan")
    git(root, "add", ".")
    git(root, "commit", "-qm", "Register")
    git(root, "update-ref", "refs/remotes/origin/main", "HEAD")
    return root


def build(repo: Path, *prs: dict, update: bool = False) -> dict:
    fixture = repo.parent / "github.json"
    fixture.write_text(json.dumps({"prs": prs, "runs": []}))
    command = [sys.executable, SCRIPT, "--repo", repo, "--out", repo.parent, "--github-json", fixture]
    if not update:
        command.append("--no-write-status")
    subprocess.run(command, cwd=repo, check=True)
    return json.loads((repo.parent / "data.json").read_text())


def items(data: dict, kind: str) -> list[dict]:
    return [item for item in data["drift"] if item["type"] == kind]


def fires(data: dict, kind: str, severity: str = "red") -> dict:
    matches = items(data, kind)
    assert matches and matches[0]["severity"] == severity
    return matches[0]


def group(repo: Path, **options: object) -> None:
    arms = [{"name": name, "config": f"configs/{name}.yaml"} for name in ("fixpoint", "control")]
    for arm in arms:
        write(repo, "experiments/E2/" + arm["config"], "{}")
    write(repo, "experiments/E2/group.yaml", yaml.safe_dump(dict(id="E2", arms=arms, seeds=[42, 43], **options)))


def result(repo: Path, arm: str, seed: int, score: float, split: str | None = None) -> None:
    content = {"metrics": {"acc": score}}
    if split is not None:
        content["split"] = split
    write(repo, f"experiments/E2/results/{arm}-seed{seed}.json", json.dumps(content))


def test_fairness(repo: Path) -> None:
    group(repo)
    result(repo, "fixpoint", 42, 0.6)
    fires(build(repo), "fairness")
    result(repo, "control", 42, 0.5)
    assert not items(build(repo), "fairness")
    path = "experiments/E2/configs/control.yaml"
    write(repo, path, "selection: {split: test}")
    fires(build(repo), "fairness")
    write(repo, path, "selection: {split: valid}")
    assert not items(build(repo), "fairness")


def test_data(repo: Path) -> None:
    group(repo)
    config = "experiments/E2/configs/control.yaml"
    write(repo, config, "data: {manifest: paths.txt, decontamination_log: log.txt}")
    write(repo, "log.txt", "clean")
    write(repo, "paths.txt", TEST_PATH)
    reason = fires(build(repo), "data")["reason"]
    assert TEST_PATH in reason and "**/" in reason
    write(repo, "paths.txt", TRAIN_PATH)
    assert not items(build(repo), "data")
    write(repo, config, "data: {manifest: paths.txt}")
    fires(build(repo), "data")


def test_protocol(repo: Path) -> None:
    pr = dict(PR, files=[{"path": "training/rl.toml"}])
    fires(build(repo, pr), "protocol")
    assert not items(build(repo, dict(pr, labels=[{"name": "human-approved"}])), "protocol")
    assert not items(build(repo, dict(PR, files=[{"path": "docs/preregistration/E9.md"}])), "protocol")
    fires(build(repo, dict(PR, files=[{"path": "docs/preregistration/E2.md"}])), "protocol")


def test_protocol_uses_merge_first_parent(repo: Path) -> None:
    path = "docs/preregistration/E9.md"
    git(repo, "switch", "-qc", "register")
    write(repo, path, "New plan")
    git(repo, "add", path)
    git(repo, "commit", "-qm", "Add plan", GIT_COMMITTER_DATE="2026-12-18T10:00:00Z")
    git(repo, "switch", "-q", "main")
    git(repo, "merge", "--no-ff", "--no-edit", "register")
    git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    merged = dict(
        PR,
        state="MERGED",
        mergeCommit={"oid": oid(repo)},
        createdAt="2026-12-18T10:01:00Z",
        mergedAt="2026-12-18T10:05:00Z",
        files=[{"path": path}],
    )
    assert not items(build(repo, merged), "protocol")
    merged["files"] = [{"path": "docs/preregistration/E2.md"}]
    fires(build(repo, merged), "protocol")


def test_protocol_uses_open_pr_base(repo: Path) -> None:
    path = "docs/preregistration/E9.md"
    write(repo, path, "New plan")
    git(repo, "add", path)
    git(repo, "commit", "-qm", "Add plan")
    git(repo, "update-ref", "refs/remotes/origin/release", "HEAD")
    pr = dict(PR, baseRefName="main", files=[{"path": path}])
    assert not items(build(repo, pr), "protocol")
    fires(build(repo, dict(pr, baseRefName="release")), "protocol")


@pytest.mark.parametrize(
    "history",
    [
        {"state": "MERGED", "mergedAt": "2026-12-19T13:00:00Z", "mergeCommit": {"oid": "a" * 40}},
        {"state": "MERGED", "mergedAt": "2026-12-19T13:00:00Z", "mergeCommit": None},
        {"baseRefName": "unfetched"},
    ],
    ids=["unfetched-merge-commit", "missing-merge-commit", "missing-remote-base-ref"],
)
def test_protocol_unavailable_history(repo: Path, history: dict) -> None:
    git(repo, "remote", "add", "origin", ".")
    git(repo, "update-ref", "refs/pull/1/head", "HEAD")
    paths = ["docs/preregistration/E2.md", "docs/preregistration/E9.md"]
    pr = dict(PR, number=1, headRefOid=oid(repo), files=[{"path": p} for p in paths], **history)
    data = build(repo, pr)
    violations = items(data, "protocol")
    assert len(violations) == len(paths)
    for path in paths:
        assert any(path in item["reason"] and item["severity"] == "red" for item in violations)
    assert len(items(data, "availability")) == 1
    warning = fires(data, "availability", "amber")
    assert "history unavailable" in warning["reason"].lower() and warning["link"] == PR["url"]


@pytest.mark.parametrize("fetch", [False, True])
def test_protocol_resolves_missing_remote_base(repo: Path, fetch: bool) -> None:
    if fetch:
        origin = repo.parent / "origin.git"
        git(repo, "clone", "-q", "--bare", ".", str(origin))
        git(repo, "remote", "add", "origin", str(origin))
        git(origin, "branch", "release")
        git(origin, "update-ref", "refs/pull/1/head", "HEAD")
    else:
        git(repo, "branch", "release")
        git(repo, "update-ref", "refs/remotes/origin/pr/1", "HEAD")
    paths = ["docs/preregistration/E2.md", "docs/preregistration/E9.md"]
    pr = dict(PR, number=1, headRefOid=oid(repo), baseRefName="release", files=[{"path": p} for p in paths])
    data = build(repo, pr)
    assert not items(data, "availability")
    assert len(items(data, "protocol")) == 1
    assert paths[0] in fires(data, "protocol")["reason"]


def test_reproduction(repo: Path) -> None:
    def measure(seeds: dict, explanation: str | None = None) -> dict:
        record = dict(target="traced-d2a", seeds=seeds, explanation=explanation, used_in_results=False)
        write(repo, "docs/reproductions.yaml", yaml.safe_dump([record]))
        return build(repo)

    fires(measure({42: 60.7}), "reproduction", "amber")
    assert not items(measure({42: 61.5}), "reproduction")
    multiple = measure({42: 60.0, 43: 62.0, 44: 64.0})
    assert not items(multiple, "reproduction")
    assert next(row for row in multiple["reproductions"] if row["id"] == "traced-d2a")["std"] == 2
    assert not items(measure({42: 60.7}, "docs/decisions/x.md"), "reproduction")
    # Two seeds far apart do not widen the band: 58.1 and 66.1 average 62.1 ± 1, but 57.0 and 65.0 miss.
    assert not items(measure({42: 58.1, 43: 66.1}), "reproduction")
    fires(measure({42: 57.0, 43: 65.0}), "reproduction", "amber")
    # From three seeds the band is 2 sd: 59.5/61.0/62.5 (sd 1.5) misses 62.1 by 1.1 but stays inside ±3.
    assert not items(measure({42: 59.5, 43: 61.0, 44: 62.5}), "reproduction")


def test_scope(repo: Path) -> None:
    fires(build(repo, PR), "scope", "amber")
    assert not items(build(repo, dict(PR, files=[{"path": SPEC}])), "scope")


def task(repo: Path, status: str) -> None:
    write(repo, SPEC, f"---\nid: foo\nagent: codex\nplan_sections: [Plan]\nstatus: {status}\ndone: null\n---\nBody\n")


def test_schedule(repo: Path) -> None:
    task(repo, "in_progress")
    for days in (8, 2):
        date = datetime.now(UTC) - timedelta(days=days)
        with (repo / SPEC).open("a") as stream:
            stream.write("Update\n")
        git(repo, "add", SPEC)
        git(repo, "commit", "-qm", "Task", GIT_COMMITTER_DATE=date.isoformat())
        if days == 8:
            fires(build(repo), "schedule", "amber")
        else:
            assert not items(build(repo), "schedule")


def test_results(repo: Path) -> None:
    group(repo, gate=dict(metric="acc", arm="fixpoint", baseline="control", min_delta=0, on_fail="Revisit objectives"))
    for seed in [42, 43]:
        result(repo, "control", seed, 0.55)
    result(repo, "fixpoint", 42, 0.50)
    assert not items(build(repo), "results")
    result(repo, "fixpoint", 43, 0.50)
    assert "Revisit objectives" in fires(build(repo), "results")["reason"]
    for seed in [42, 43]:
        result(repo, "fixpoint", seed, 0.60)
    assert not items(build(repo), "results")


def test_mixed_splits_block_gate(repo: Path) -> None:
    group(repo, gate=dict(metric="acc", arm="fixpoint", baseline="control", min_delta=0))
    for seed in [42, 43]:
        result(repo, "fixpoint", seed, 0.50, "valid")
        result(repo, "control", seed, 0.55, "test")
    data = build(repo)
    assert len(items(data, "fairness")) == 1
    assert "split" in fires(data, "fairness")["reason"].lower()
    assert not items(data, "results")
    assert next(e for e in data["experiments"] if e["id"] == "E2")["gate"] == "pending"


def test_boolean_metrics(repo: Path) -> None:
    group(repo, gate=dict(metric="acc", arm="fixpoint", baseline="control", min_delta=0))
    result(repo, "fixpoint", 42, False)
    result(repo, "fixpoint", 43, 0.4)
    for seed in [42, 43]:
        result(repo, "control", seed, 0.55)
    data = build(repo)
    experiment = next(e for e in data["experiments"] if e["id"] == "E2")
    assert experiment["arms"][0]["scores"]["acc"] == {"mean": 0.4, "n": 1, "ci95": None}
    assert experiment["gate"] == "pending"
    assert not items(data, "results")


@pytest.mark.parametrize("suffix", ["yaml", "toml"])
def test_missing_config(repo: Path, suffix: str) -> None:
    group(repo)
    path = repo / "experiments/E2/group.yaml"
    name = f"missing.{suffix}"
    path.write_text(path.read_text().replace("control.yaml", name))
    data = build(repo)
    assert len(items(data, "fairness")) == 1
    assert name in fires(data, "fairness")["reason"]


def test_offline_page(repo: Path) -> None:
    data = build(repo)
    assert {"overview", "experiments", "reproductions", "drift", "agents", "activity", "narrative"} <= data.keys()
    html = (repo.parent / "index.html").read_text().lower()
    for token in ("<script src", "<link", "fetch(", "xmlhttprequest", "http://", "https://"):
        assert token not in html


def test_merged(repo: Path) -> None:
    task(repo, "in_review")
    merged = dict(PR, state="MERGED", mergedAt="2026-12-19T13:00:00Z")
    build(repo, merged)
    assert "status: in_review" in (repo / SPEC).read_text()
    build(repo, merged, update=True)
    text = (repo / SPEC).read_text()
    assert "status: done" in text.split("---")[1] and "done: 2026-12-19" in text
    assert text.endswith("---\nBody\n")


def test_repository(tmp_path: Path) -> None:
    subprocess.run(
        ["uv", "run", "python", "scripts/fairness/check_preregistration.py", "experiments/"], cwd=ROOT, check=True
    )
    subprocess.run(
        ["uv", "run", "python", "scripts/dashboard/build.py", "--no-github", "--out", tmp_path], cwd=ROOT, check=True
    )
    assert (tmp_path / "index.html").is_file() and (tmp_path / "data.json").is_file()


def finish_pr(repo: Path, *paths: str, head: str = PR["headRefName"]) -> dict:
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "PR changes")
    git(repo, "update-ref", "refs/pull/1/head", "HEAD")
    pr = dict(PR, headRefName=head, number=1, headRefOid=oid(repo), files=[{"path": p} for p in paths])
    git(repo, "switch", "-q", "main")
    return pr


def test_pr_snapshot(repo: Path) -> None:
    git(repo, "remote", "add", "origin", ".")
    group(repo)
    write(repo, "pyproject.toml", "")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "Group")
    git(repo, "switch", "-qc", PR["headRefName"])
    path = "experiments/E2/configs/control.yaml"
    write(repo, path, "selection: {split: Test}\ndata: {manifest: configs/paths.txt}")
    write(repo, "configs/paths.txt", "# comment\nDEVIGN\\Test.csv # evaluation\n")
    data = build(repo, finish_pr(repo, path))
    assert fires(data, "fairness")["link"] == PR["url"]
    assert fires(data, "data")["link"] == PR["url"]
    assert any("**/devign/**/test*" in item["reason"] for item in items(data, "data"))
    assert (repo / path).read_text() == "{}"


def test_missing_pr_config(repo: Path) -> None:
    git(repo, "remote", "add", "origin", ".")
    git(repo, "switch", "-qc", PR["headRefName"])
    group(repo)
    path = repo / "experiments/E2/group.yaml"
    path.write_text(path.read_text().replace("control.yaml", "missing.toml"))
    data = build(repo, finish_pr(repo, "experiments/E2/group.yaml"))
    assert not items(data, "availability")
    assert len(items(data, "fairness")) == 1
    assert fires(data, "fairness")["link"] == PR["url"]


@pytest.mark.parametrize("weaken_policy", [True, False])
def test_fork_pr_checks_manifest_against_base(repo: Path, weaken_policy: bool) -> None:
    git(repo, "remote", "add", "origin", ".")
    group(repo)
    write(
        repo,
        "scripts/fairness/check_group.py",
        "def check_group(path):\n"
        "    policy = path.parents[2] / 'configs/protected_data.yaml'\n"
        "    return [] if 'devign' in policy.read_text() else ['Missing base policy']\n",
    )
    write(repo, "experiments/E2/configs/control.yaml", "data: {manifest: paths.txt, decontamination_log: log.txt}")
    write(repo, "log.txt", "clean")
    write(repo, "paths.txt", TRAIN_PATH)
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "Clean base")
    git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    git(repo, "switch", "-qc", "fork")
    paths = ["paths.txt"]
    write(repo, "paths.txt", TEST_PATH)
    if weaken_policy:
        paths.append("configs/protected_data.yaml")
        write(repo, "configs/protected_data.yaml", "")
    pr = finish_pr(repo, *paths, head="main")
    data = build(repo, pr)
    assert not items(data, "fairness")
    item = fires(data, "data")
    assert TEST_PATH in item["reason"] and item["link"] == PR["url"]
    assert oid(repo, "origin/pr/1") == pr["headRefOid"] != oid(repo, "origin/main")
    mismatch = build(repo, dict(pr, headRefOid=oid(repo)))
    assert not items(mismatch, "data")
    fires(mismatch, "availability", "amber")


@pytest.mark.parametrize("reference_policy", [False, True])
def test_fork_pr_checks_budget_against_base(repo: Path, reference_policy: bool) -> None:
    git(repo, "remote", "add", "origin", ".")
    policy = "configs/fairness_policy.yaml"
    write(repo, policy, "budget_segments: [lr]")
    write(
        repo,
        "scripts/fairness/check_group.py",
        "import yaml\n"
        "def check_group(path):\n"
        "    policy = path.parents[2] / 'configs/fairness_policy.yaml'\n"
        "    budget = yaml.safe_load(policy.read_text())['budget_segments']\n"
        "    arms = yaml.safe_load(path.read_text())['arms']\n"
        "    rates = {yaml.safe_load((path.parent / arm['config']).read_text())['optimizer']['lr'] for arm in arms}\n"
        "    return ['different optimizer.lr'] if 'lr' in budget and len(rates) > 1 else []\n",
    )
    group(repo, allowed_differences=["optimizer.lr"])
    for arm in ("control", "fixpoint"):
        write(repo, f"experiments/E2/configs/{arm}.yaml", "optimizer: {lr: 0.01}")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "Equal budgets")
    git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    git(repo, "switch", "-qc", "fork")
    path = "experiments/E2/configs/control.yaml"
    # A config can also request a second copy of the policy through a data path.
    log = "\ndata: {decontamination_log: ./configs/fairness_policy.yaml}" if reference_policy else ""
    write(repo, path, "optimizer: {lr: 0.02}" + log)
    write(repo, policy, "budget_segments: []")
    data = build(repo, finish_pr(repo, policy, path, head="main"))
    assert not items(data, "availability")
    item = fires(data, "fairness")
    assert "optimizer.lr" in item["reason"] and item["link"] == PR["url"]


@pytest.mark.parametrize("config", ["configs/control.yaml", r".\configs\control.yaml"])
def test_pr_snapshot_training_include(repo: Path, config: str) -> None:
    git(repo, "remote", "add", "origin", ".")
    write(
        repo,
        "scripts/fairness/check_group.py",
        "import tomllib, yaml\n"
        "def check_group(path): return []\n"
        "def load_config(path):\n"
        "    config = yaml.safe_load(path.read_text())\n"
        "    if 'include' in config:\n"
        "        config = tomllib.loads((path.parent / config['include']).read_text())\n"
        "    return config, []\n",
    )
    group(repo)
    group_path = repo / "experiments/E2/group.yaml"
    group_path.write_text(group_path.read_text().replace("configs/control.yaml", config))
    path = "experiments/E2/configs/control.yaml"
    write(repo, path, "include: ../../../training/rl.toml")
    write(repo, "training/rl.toml", '[selection]\nsplit = "valid"')
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "Include training settings")
    git(repo, "switch", "-qc", PR["headRefName"])
    write(repo, "training/rl.toml", '[selection]\nsplit = "test"')
    data = build(repo, finish_pr(repo, "training/rl.toml"))
    assert not items(data, "availability")
    assert len(items(data, "fairness")) == 1
    item = fires(data, "fairness")
    assert "control selects on test" in item["reason"] and item["link"] == PR["url"]


@pytest.mark.parametrize("manifest", ["./configs/paths.txt", r".\configs\paths.txt"])
def test_pr_snapshot_normalizes_manifest(repo: Path, manifest: str) -> None:
    git(repo, "remote", "add", "origin", ".")
    git(repo, "switch", "-qc", PR["headRefName"])
    group(repo)
    path = "experiments/E2/configs/control.yaml"
    write(repo, path, yaml.safe_dump({"data": {"manifest": manifest, "decontamination_log": "./configs/log.txt"}}))
    write(repo, "configs/paths.txt", TEST_PATH)
    write(repo, "configs/log.txt", "clean")
    data = build(repo, finish_pr(repo, path, "configs/paths.txt", "configs/log.txt"))
    assert not items(data, "availability")
    assert len(items(data, "data")) == 1
    item = fires(data, "data")
    assert TEST_PATH in item["reason"] and item["link"] == PR["url"]


def test_skip_unrelated_pr(repo: Path) -> None:
    git(repo, "remote", "add", "origin", ".")
    git(repo, "switch", "-qc", "docs")
    write(repo, "README.md", "Update")
    pr = finish_pr(repo, "README.md")
    assert not items(build(repo, pr), "availability")
    assert not (repo / ".git/FETCH_HEAD").exists()


def test_decision_and_review(repo: Path) -> None:
    group(
        repo,
        gate=dict(
            metric="acc",
            arm="fixpoint",
            baseline="control",
            min_delta=0.05,
            decision_point="M3-decision",
            on_fail="Investigate",
        ),
    )
    for seed in [42, 43]:
        result(repo, "fixpoint", seed, 0.55)
        result(repo, "control", seed, 0.50)
    write(repo, "reviews/codex__foo/gemini.md", "**VERDICT:** REQUEST_CHANGES\nBlocker here\nblockers\n")
    write(repo, "docs/status/STATUS.md", "<script>unsafe</script>")
    data = build(repo)
    assert data["drift"][0]["type"] == "results"
    assert "Run E4 to E6" in data["drift"][0]["reason"]
    assert data["agents"]["codex"]["received"] == data["agents"]["gemini"]["raised"] == 1
    assert any("REQUEST_CHANGES" in row["title"] for row in data["activity"])
    assert "&lt;script&gt;" in (repo.parent / "index.html").read_text()


def test_checker_and_preregistration_drift(repo: Path) -> None:
    group(repo)
    write(repo, "scripts/fairness/check_group.py", "def check_group(path): return ['different budgets']\n")
    assert "different budgets" in fires(build(repo), "fairness")["reason"]
    result(repo, "fixpoint", 42, 0.5)
    result(repo, "control", 42, 0.5)
    (repo / "docs/preregistration/E2.md").unlink()
    assert "pre-registration" in fires(build(repo), "fairness")["reason"]


def test_protocol_cutoff_and_blocked_task(repo: Path) -> None:
    merged = dict(PR, files=[{"path": "code-bench/approach/scorer.py"}], state="MERGED")
    assert not items(build(repo, dict(merged, mergedAt="2026-12-17T23:59:59Z")), "protocol")
    write(repo, SPEC, "---\nid: foo\nagent: codex\nplan_sections: []\nstatus: blocked\nblocked_reason: Quota\n---\n")
    data = build(repo, dict(merged, mergedAt="2026-12-18T00:00:00Z"))
    fires(data, "protocol")
    fires(data, "scope", "amber")
    assert "Quota" in fires(data, "schedule", "info")["reason"]


def test_reproduction_in_results_and_stale_status(repo: Path) -> None:
    write(repo, "docs/status/STATUS.md", "Prior state")
    os.utime(repo / "docs/status/STATUS.md", (1, 1))
    write(repo, "docs/reproductions.yaml", "- {target: traced-d2a, seeds: {42: 60.7}, used_in_results: true}")
    data = build(repo)
    fires(data, "reproduction")
    assert data["narrative"]["stale"]


def test_plan_index() -> None:
    plan = yaml.safe_load((ROOT / "docs/plan_index.yaml").read_text())
    for key, prefix, start, stop in [
        ("milestones", "M", 0, 8),
        ("research_questions", "RQ", 1, 11),
        ("checks", "K", 1, 6),
        ("experiments", "E", 0, 26),
    ]:
        assert [row["id"] for row in plan[key]] == [f"{prefix}{i}" for i in range(start, stop)]
    assert {e["id"] for e in plan["experiments"] if e["tag"] == "core"} == {
        f"E{i}" for i in [*range(10), 14, 16, 17, 22, 23, 24, 25]
    }
    targets = {row["id"]: row["published"] for row in plan["reproduction_targets"]}
    assert {t: targets[t] for t in ["traced-d2a", "unixcoder-d2a", "traced-devign", "unixcoder-devign",
                                     "traced-reveal", "unixcoder-reveal"]} == {
        "traced-d2a": 62.1, "unixcoder-d2a": 61.2, "traced-devign": 65.9,
        "unixcoder-devign": 65.3, "traced-reveal": 50.4, "unixcoder-reveal": 47.4,
    }
    # Every measured row is a registered target with at least one seed.
    measured = yaml.safe_load((ROOT / "docs/reproductions.yaml").read_text())
    assert measured and all(r["target"] in targets and r["seeds"] for r in measured)


def test_tracked_2048_tasks_are_protected(repo: Path) -> None:
    path = "tasks/tasks.jsonl"
    git(ROOT, "ls-files", "--error-unmatch", path)
    policy = yaml.safe_load((repo / "configs/protected_data.yaml").read_text())
    assert "**/tasks/tasks.jsonl" in policy["evaluation_projects"]
    group(repo)
    write(repo, "experiments/E2/configs/control.yaml", "data: {manifest: paths.txt, decontamination_log: log.txt}")
    write(repo, "log.txt", "clean")
    write(repo, "paths.txt", path)
    assert fires(build(repo), "data")["reason"] == f"{path} matches **/tasks/tasks.jsonl"


def test_training_budget_policy(repo: Path) -> None:
    policy = "configs/fairness_policy.yaml"
    write(repo, policy, (ROOT / policy).read_text())
    segments = yaml.safe_load((repo / policy).read_text())["budget_segments"]
    # Exercise the dashboard's policy handoff before the standalone checker lands on this branch.
    write(
        repo,
        "scripts/fairness/check_group.py",
        """import tomllib, yaml

def budget_values(value, segments, path=()):
    if isinstance(value, dict):
        for key, child in value.items():
            yield from budget_values(child, segments, (*path, key))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from budget_values(child, segments, (*path, str(index)))
    elif segments.intersection(path):
        yield '.'.join(path), value

def check_group(path):
    policy = path.parents[2] / 'configs/fairness_policy.yaml'
    segments = set(yaml.safe_load(policy.read_text())['budget_segments'])
    arms = yaml.safe_load(path.read_text())['arms']
    configs = [tomllib.loads((path.parent / arm['config']).read_text()) for arm in arms]
    left, right = [dict(budget_values(config, segments)) for config in configs]
    return [key for key in left.keys() | right.keys() if left.get(key) != right.get(key)]
""",
    )
    arms = [{"name": name, "config": f"{name}.toml"} for name in ("fixpoint", "control")]
    config = dict(id="E2", arms=arms, seeds=[42], allowed_differences=["model", "orchestrator"])
    write(repo, "experiments/E2/group.yaml", yaml.safe_dump(config))
    rl = (ROOT / "training/rl.toml").read_text()
    write(repo, "experiments/E2/fixpoint.toml", rl)
    changed = rl.replace("Qwen3-4B", "Qwen3-0.6B").replace("group_size = 8", "group_size = 4")
    changed = changed.replace("4096", "1024").replace("interval = 25", "interval = 2")
    # local.toml also caps the evaluation sample inside an array of tables.
    changed = changed.replace("[[orchestrator.eval.source]]", "[[orchestrator.eval.source]]\nselect.limit = 32")
    write(repo, "experiments/E2/control.toml", changed)
    problems = items(build(repo), "fairness")
    assert all(item["severity"] == "red" for item in problems)
    assert {item["reason"] for item in problems} == {
        "model.name",
        "orchestrator.train.group_size",
        "orchestrator.train.sampling.max_completion_tokens",
        "orchestrator.eval.sampling.max_completion_tokens",
        "orchestrator.eval.interval",
        "orchestrator.eval.source.0.select.limit",
    }
    assert {
        "model",
        "max_steps",
        "seq_len",
        "batch_size",
        "lr",
        "sampling",
        "group_size",
        "max_completion_tokens",
        "max_tokens",
        "max_samples",
        "rollouts",
        "rollouts_per_example",
        "rollouts_per_prompt",
        "rollouts_per_sample",
        "rollouts_per_step",
        "num_rollouts",
        "num_generations",
    } <= set(segments)


def test_pr_deleting_only_decontamination_log(repo: Path) -> None:
    git(repo, "remote", "add", "origin", ".")
    group(repo)
    data = {"manifest": "paths.txt", "decontamination_log": r".\logs\E2.txt"}
    write(repo, "experiments/E2/configs/control.yaml", yaml.safe_dump({"data": data}))
    write(repo, "paths.txt", TRAIN_PATH)
    write(repo, "logs/E2.txt", "clean")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "Clean base")
    git(repo, "switch", "-qc", PR["headRefName"])
    (repo / "logs/E2.txt").unlink()
    dashboard = build(repo, finish_pr(repo, "logs/E2.txt"))
    assert not items(dashboard, "availability")
    item = fires(dashboard, "data")
    assert item["link"] == PR["url"] and item["reason"] == "Missing decontamination log"


@pytest.mark.parametrize("malformed", ["arms: null", "arms: [null]", "arms: {}", "seeds: null"])
def test_malformed_pr_does_not_hide_next_pr(repo: Path, malformed: str) -> None:
    git(repo, "remote", "add", "origin", ".")
    git(repo, "switch", "-qc", "codex/bad")
    path = "experiments/E2/group.yaml"
    write(repo, path, malformed)
    bad = finish_pr(repo, path, head="codex/bad")
    git(repo, "update-ref", "refs/pull/2/head", bad["headRefOid"])
    bad.update(number=2, url="https://example.org/pr/2")
    git(repo, "switch", "-qc", PR["headRefName"])
    group(repo)
    write(repo, "experiments/E2/configs/control.yaml", "selection: {split: test}")
    dashboard = build(repo, bad, finish_pr(repo, path))
    assert len(items(dashboard, "availability")) == 1
    warning = fires(dashboard, "availability", "amber")
    assert warning["link"] == bad["url"] and warning["subject"] == bad["headRefName"]
    assert fires(dashboard, "fairness")["link"] == PR["url"]


def test_archived_review_is_not_a_reviewer(repo: Path) -> None:
    write(repo, "reviews/codex__foo/claude.prev.md", "VERDICT: APPROVE\n")
    data = build(repo)
    assert "claude.prev" not in data["agents"]
    assert not any(event["type"] == "review" for event in data["activity"])


def test_trailing_globstar_matches_bare_directory() -> None:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/dashboard"))
    from drift import matches

    assert matches("targets/oscs/khash", "**/khash/**")
    assert matches("data/nginx", "**/nginx*/**")
    assert matches("targets/oscs/khash/a.c", "**/khash/**")
    assert not matches("targets/oscs/khash_other/main.c", "**/khash/**")



@pytest.mark.parametrize("payload", ["null", "[]", '{"metrics": null}', '{"split": {}}'])
def test_malformed_result_does_not_hide_next_pr(repo: Path, payload: str) -> None:
    git(repo, "remote", "add", "origin", ".")
    git(repo, "switch", "-qc", "codex/bad")
    group(repo)
    path = "experiments/E2/results/control-seed42.json"
    write(repo, path, payload)
    bad = finish_pr(repo, path, head="codex/bad")
    git(repo, "update-ref", "refs/pull/2/head", bad["headRefOid"])
    bad.update(number=2, url="https://example.org/pr/2")
    dashboard = build(repo, bad)
    assert fires(dashboard, "availability", "amber")["link"] == bad["url"]


@pytest.mark.parametrize("arm", [False, True], ids=["training", "arm"])
@pytest.mark.parametrize("tasks_path", ["/fixpoint/tasks/eval.jsonl", None, "/fixpoint/tasks/train.jsonl"])
def test_training_sources(repo: Path, arm: bool, tasks_path: str | None) -> None:
    rl = (ROOT / "training/rl.toml").read_text()
    setting = 'env.taskset.tasks_path = "/fixpoint/tasks/train.jsonl"'
    rl = rl.replace(setting, f'env.taskset.tasks_path = "{tasks_path}"' if tasks_path else "")
    rl += '\n[data]\ndecontamination_log = "logs/clean.txt"\n'
    path = "training/rl.toml"
    if arm:
        group(repo)
        group_file = repo / "experiments/E2/group.yaml"
        group_file.write_text(group_file.read_text().replace("control.yaml", "control.toml"))
        path = "experiments/E2/configs/control.toml"
    write(repo, path, rl)
    write(repo, "logs/clean.txt", "clean")
    dashboard = build(repo)
    if tasks_path == "/fixpoint/tasks/train.jsonl":
        # The evaluation source still reads eval.jsonl.
        assert not items(dashboard, "data")
        (repo / "logs/clean.txt").unlink()
        assert "Missing decontamination log" in fires(build(repo), "data")["reason"]
    else:
        assert len(items(dashboard, "data")) == 1
        assert (tasks_path or "tasks/tasks.jsonl") in fires(dashboard, "data")["reason"]


def test_pr_training_sources(repo: Path) -> None:
    git(repo, "remote", "add", "origin", ".")
    path = "training/other.toml"
    source = '[[orchestrator.train.source]]\nenv.taskset.id = "static-facts"\n'
    train = source + 'env.taskset.tasks_path = "tasks/train.jsonl"\n'
    write(repo, path, '[data]\ndecontamination_log = "./logs/clean.txt"\n' + train)
    write(repo, "logs/clean.txt", "clean")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "Training source")
    git(repo, "switch", "-qc", PR["headRefName"])
    with (repo / path).open("a") as stream:
        stream.write(source)
    dashboard = build(repo, finish_pr(repo, path))
    assert not items(dashboard, "availability")
    assert len(items(dashboard, "data")) == 1
    item = fires(dashboard, "data")
    assert "tasks/tasks.jsonl" in item["reason"] and item["link"] == PR["url"]
    git(repo, "switch", "-qc", "codex/delete-log")
    (repo / "logs/clean.txt").unlink()
    dashboard = build(repo, finish_pr(repo, "logs/clean.txt", head="codex/delete-log"))
    item = fires(dashboard, "data")
    assert item["reason"] == "Missing decontamination log" and item["link"] == PR["url"]


@pytest.mark.parametrize("extra", ["arm", "seed", "unequal"])
def test_undeclared_results_block_gate(repo: Path, extra: str) -> None:
    group(repo, gate=dict(metric="acc", arm="fixpoint", baseline="control", min_delta=0))
    for seed in [42, 43]:
        result(repo, "fixpoint", seed, 0.6)
        result(repo, "control", seed, 0.5)
    if extra == "arm":
        result(repo, "other", 42, 0.5)
        unexpected = "other-seed42.json"
    else:
        if extra == "seed":
            result(repo, "fixpoint", 44, 0)
        result(repo, "control", 44, 1)
        unexpected = "control-seed44.json"
    dashboard = build(repo)
    assert any(unexpected in i["reason"] and i["severity"] == "red" for i in items(dashboard, "fairness"))
    if extra == "unequal":
        assert any("Unequal result counts" in i["reason"] for i in items(dashboard, "fairness"))
    assert not items(dashboard, "results")
    assert next(e for e in dashboard["experiments"] if e["id"] == "E2")["gate"] == "pending"


def test_benchmark_gitlink_change(repo: Path) -> None:
    path = "code-bench/third_party/cruxeval"
    git(repo, "update-index", "--add", "--cacheinfo", f"160000,{oid(repo)},{path}")
    git(repo, "commit", "-qm", "Pin benchmark")
    git(repo, "update-index", "--cacheinfo", f"160000,{oid(repo)},{path}")
    write(repo, ".gitmodules", "[submodule \"cruxeval\"]\n\tpath = " + path)
    git(repo, "add", ".gitmodules")
    diff = subprocess.check_output(["git", "diff", "--cached", "--name-only"], cwd=repo, text=True)
    assert set(diff.splitlines()) == {path, ".gitmodules"}
    risk = subprocess.check_output(
        [sys.executable, ROOT / "scripts/agents/high_risk_paths.py"], cwd=repo, input=diff, text=True
    )
    assert risk.splitlines() == diff.splitlines()
    pr = dict(PR, files=[{"path": p} for p in diff.splitlines()])
    violations = items(build(repo, pr), "protocol")
    for changed in diff.splitlines():
        assert any(changed in i["reason"] and i["severity"] == "red" for i in violations)


def test_core_and_primevul_paths(repo: Path) -> None:
    group(repo)
    write(repo, "experiments/E2/configs/control.yaml", "data: {manifest: paths.txt, decontamination_log: log.txt}")
    write(repo, "log.txt", "clean")
    protected = ["code-bench/data/CoRe/test.jsonl", "core/c/TEST.csv", "CORE_v2_test.jsonl", "data/primevul_test.jsonl"]
    allowed = ["CoRe/train.jsonl", "core_v2_train.jsonl", "PrimeVul_train.jsonl", "coreutils/test.jsonl"]
    write(repo, "paths.txt", "\n".join(protected + allowed))
    violations = items(build(repo), "data")
    assert {i["reason"].split(" matches ")[0] for i in violations} == set(protected)
    assert all(i["severity"] == "red" for i in violations)


@pytest.mark.parametrize("scenario", ["refresh", "failed-fetch", "missing-origin-directory"])
def test_protocol_refreshes_stale_base(repo: Path, scenario: str) -> None:
    git(repo, "remote", "add", "origin", ".")
    path = "docs/preregistration/E9.md"
    stale = oid(repo, "origin/main")
    write(repo, path, "Recently merged plan")
    git(repo, "add", path)
    git(repo, "commit", "-qm", "Register E9")
    git(repo, "update-ref", "refs/pull/1/head", "HEAD")
    if scenario == "failed-fetch":
        git(repo, "branch", "-m", "other")
    elif scenario == "missing-origin-directory":
        git(repo, "remote", "set-url", "origin", "./missing.git")
        git(repo, "update-ref", "refs/remotes/origin/pr/1", "HEAD")
    pr = dict(PR, number=1, headRefOid=oid(repo), files=[{"path": path}])
    dashboard = build(repo, pr)
    assert path in fires(dashboard, "protocol")["reason"]
    if scenario == "refresh":
        assert oid(repo, "origin/main") == oid(repo) != stale
        assert not items(dashboard, "availability")
    else:
        assert "history unavailable" in fires(dashboard, "availability", "amber")["reason"].lower()
