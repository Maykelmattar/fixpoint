import runpy
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/fairness/check_group.py"
FIXTURES = ROOT / "tests/fixtures/fairness"


@pytest.fixture
def group(tmp_path: Path) -> Path:
    (tmp_path / "pyproject.toml").touch()
    (tmp_path / "configs").mkdir()
    shutil.copy(ROOT / "configs/protected_data.yaml", tmp_path / "configs")
    shutil.copy(ROOT / "configs/fairness_policy.yaml", tmp_path / "configs")
    directory = shutil.copytree(FIXTURES, tmp_path / "experiments/E2")
    return directory / "group.yaml"


def update(path: Path, **fields: object) -> None:
    config = yaml.safe_load(path.read_text())
    config.update(fields)
    path.write_text(yaml.safe_dump(config))


def check(*args: str | Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, text=True)


def test_identical(group: Path) -> None:
    run = check(group)
    assert run.returncode == 0
    assert run.stdout.strip() == "OK E2"


def test_lr(group: Path) -> None:
    update(group.parent / "model.yml", optimizer={"lr": 0.00005})
    run = check(group)
    assert run.returncode == 1
    assert "optimizer.lr" in run.stdout
    assert "unixcoder=2e-05 fixpoint=5e-05" in run.stdout


@pytest.mark.parametrize("allowed", ["stage_a.objective", "stage_a"])
def test_objective(group: Path, allowed: str) -> None:
    update(group.parent / "model.yml", stage_a={"objective": "facts"})
    update(group, allowed_differences=[allowed])
    assert check(group).returncode == 0


@pytest.mark.parametrize(
    ("section", "key", "control", "model"),
    [
        ("optimizer", "lr", 0.00002, 0.00005),
        ("training", "max_steps", 100, 200),
        ("stage_a", "batch_size", 16, 32),
    ],
)
def test_allowed_section_cannot_override_budget(
    group: Path, section: str, key: str, control: float, model: float
) -> None:
    update(group, allowed_differences=[section])
    update(group.parent / "control.yaml", **{section: {key: control}})
    update(group.parent / "model.yml", **{section: {key: model}})
    run = check(group)
    assert run.returncode == 1
    assert f"{section}.{key}" in run.stdout
    assert f"unixcoder={control} fixpoint={model}" in run.stdout


@pytest.mark.parametrize("allowed", ["orchestrator.train", "orchestrator.train.source"])
def test_allowed_toml_sources_cannot_override_budget(group: Path, allowed: str) -> None:
    arms = [{"name": name, "config": f"{name}.toml"} for name in ("control", "model")]
    update(group, arms=arms, allowed_differences=[allowed])
    for arm in arms:
        (group.parent / arm["config"]).write_text(
            'selection.split = "valid"\n[[orchestrator.train.source]]\n'
            f'name = "{arm["name"]}"\nmax_samples = 1000\n'
        )
    assert check(group).returncode == 0
    model = group.parent / "model.toml"
    model.write_text(model.read_text().replace("1000", "50000"))
    run = check(group)
    assert run.returncode == 1
    assert "orchestrator.train.source[0].max_samples" in run.stdout
    assert "control=1000 model=50000" in run.stdout
    assert "source[0].name" not in run.stdout


def test_budget_segment_with_list_indices(group: Path) -> None:
    update(group, allowed_differences=["stage_a"])
    update(group.parent / "control.yaml", stage_a={"decoding": [[{"method": "greedy"}]]})
    update(group.parent / "model.yml", stage_a={"decoding": [[{"method": "sample"}]]})
    run = check(group)
    assert run.returncode == 1
    assert "stage_a.decoding[0][0].method" in run.stdout


@pytest.mark.parametrize("entry", ["optimizer", "stage_a.LR", "training.Decoding.method"])
def test_budget_allowance_rejected_even_for_identical_arms(group: Path, entry: str) -> None:
    update(group, allowed_differences=[entry])
    run = check(group)
    assert run.returncode == 1
    assert "allowed_differences" in run.stdout and entry in run.stdout


def test_budget_segments_from_group_repository(group: Path) -> None:
    update(group, allowed_differences=["stage_a"])
    update(group.parent / "model.yml", stage_a={"Custom": {"value": 1}})
    assert check(group).returncode == 0
    update(group.parents[2] / "configs/fairness_policy.yaml", budget_segments=["custom"])
    run = check(group)
    assert run.returncode == 1
    assert "stage_a.Custom.value" in run.stdout and "unixcoder=<missing>" in run.stdout


@pytest.mark.parametrize("segments", [[], "lr", ["lr", ""], ["lr", 1]])
def test_invalid_budget_segments(group: Path, segments: object) -> None:
    update(group.parents[2] / "configs/fairness_policy.yaml", budget_segments=segments)
    run = check(group)
    assert run.returncode == 1
    assert "fairness_policy.yaml" in run.stdout and "budget_segments" in run.stdout
    assert "Traceback" not in run.stdout + run.stderr


def test_missing_key_and_prefix_boundary(group: Path) -> None:
    update(group.parent / "model.yml", stage_ab={"objective": None})
    update(group, allowed_differences=["stage_a"])
    run = check(group)
    assert run.returncode == 1
    assert "stage_ab.objective" in run.stdout


def test_seeds(group: Path) -> None:
    update(group, arm_seeds={"unixcoder": [42, 43, 44], "fixpoint": [42, 43]})
    run = check(group)
    assert run.returncode == 1
    assert "seeds" in run.stdout


def test_seed_types_must_match(group: Path) -> None:
    update(group, seeds=[True], arm_seeds={"fixpoint": [1]})
    run = check(group)
    assert run.returncode == 1
    assert "different arm_seeds: unixcoder=[True] fixpoint=[1]" in run.stdout


def test_nested_flag_types_must_match(group: Path) -> None:
    update(group.parent / "control.yaml", flags=[True, {"bf16": False}])
    update(group.parent / "model.yml", flags=[1, {"bf16": 0}])
    run = check(group)
    assert run.returncode == 1
    assert "flags[0]: unixcoder=True fixpoint=1" in run.stdout
    assert "flags[1].bf16: unixcoder=False fixpoint=0" in run.stdout


def test_partial_seed_override_uses_group_default(group: Path) -> None:
    update(group, arm_seeds={"unixcoder": [42, 43, 44]})
    assert check(group).returncode == 0
    update(group, arm_seeds={"unixcoder": [44, 43, 42]})
    assert check(group).returncode == 1


@pytest.mark.parametrize("split", ["test", "heldout_TEST_split", "valid"])
def test_split(group: Path, split: str) -> None:
    for arm in ("control.yaml", "model.yml"):
        update(group.parent / arm, selection={"split": split})
    run = check(group)
    if split == "valid":
        assert run.returncode == 0
    else:
        assert run.returncode == 1
        assert "selection.split" in run.stdout


@pytest.mark.parametrize("split", [{"eval": "test"}, {"eval": ["valid", "heldout_TEST_split"]}])
def test_nested_test_split(group: Path, split: dict) -> None:
    for arm in ("control.yaml", "model.yml"):
        update(group.parent / arm, selection={"split": split})
    run = check(group)
    assert run.returncode == 1
    assert "selection.split.eval" in run.stdout and "contains test" in run.stdout
    assert "missing selection.split" not in run.stderr


def test_missing_split_in_one_arm(group: Path) -> None:
    (group.parent / "control.yaml").write_text("selection: {split: valid}\n")
    (group.parent / "model.yml").write_text("{}")
    run = check(group)
    assert run.returncode == 1
    assert "selection.split: unixcoder='valid' fixpoint=<missing>" in run.stdout
    check_group = runpy.run_path(str(SCRIPT))["check_group"]
    assert any("selection.split" in problem for problem in check_group(group))


def test_missing_split_warning_and_dashboard_api(group: Path) -> None:
    for arm in ("control.yaml", "model.yml"):
        (group.parent / arm).write_text("{}")
    run = check(group)
    assert run.returncode == 0
    assert "warning" in run.stderr.lower() and "selection.split" in run.stderr
    check_group = runpy.run_path(str(SCRIPT))["check_group"]
    assert check_group(group) == []
    update(group.parent / "control.yaml", optimizer={"lr": 0.00002})
    assert any("optimizer.lr" in problem for problem in check_group(group))


@pytest.mark.parametrize(
    ("entry", "category"),
    [
        ("code-bench/data/traced/vul_detect/devign/test_func.csv", "benchmark_test"),
        ("data/codenet/p00001/s1.c", None),
        ("targets/oscs/khash/main.yaml", "evaluation_projects"),
        ("targets/oscs/khash/", "evaluation_projects"),
        ("data/nginx", "evaluation_projects"),
        ("targets/oscs/khash_other/main.c", None),
        (r"VUL_DETECT\tmp\..\Test.csv", "benchmark_test"),
        ("khash/main.yaml", "evaluation_projects"),
    ],
)
def test_manifest(group: Path, entry: str, category: str | None) -> None:
    manifest = group.parents[2] / "configs/m.txt"
    manifest.write_text(f"# khash/file.c\n\n  {entry}  # a comment\n")
    for arm in ("control.yaml", "model.yml"):
        update(group.parent / arm, data={"manifest": "configs/m.txt"})
    run = check(group)
    if category is None:
        assert run.returncode == 0
    else:
        assert run.returncode == 1
        assert entry in run.stdout and category in run.stdout
        assert "configs/m.txt line 3" in run.stdout
        assert len(run.stdout.splitlines()) == 1


@pytest.mark.parametrize("category", ["benchmark_test", "evaluation_projects"])
@pytest.mark.parametrize("globs", [[], "**/test*", ["**/test*", 1]])
def test_invalid_protected_data(group: Path, category: str, globs: object) -> None:
    update(group.parents[2] / "configs/protected_data.yaml", **{category: globs})
    (group.parents[2] / "configs/m.txt").write_text("data/codenet/p00001/s1.c\n")
    for arm in ("control.yaml", "model.yml"):
        update(group.parent / arm, data={"manifest": "configs/m.txt"})
    run = check(group)
    assert run.returncode == 1
    assert "protected_data.yaml" in run.stdout and category in run.stdout
    assert "Traceback" not in run.stdout + run.stderr


@pytest.mark.parametrize("manifest", [{"train": "configs/m.txt"}, ["configs/m.txt"]])
def test_manifest_must_be_a_path(group: Path, manifest: object) -> None:
    (group.parents[2] / "configs/m.txt").write_text("code-bench/data/traced/vul_detect/devign/test_func.csv\n")
    for arm in ("control.yaml", "model.yml"):
        update(group.parent / arm, data={"manifest": manifest})
    run = check(group)
    assert run.returncode == 1
    assert "expected a path for data.manifest" in run.stdout


def test_missing_manifest(group: Path) -> None:
    update(group, allowed_differences=["data"])
    update(group.parent / "model.yml", data={"manifest": "configs/missing.txt"})
    run = check(group)
    assert run.returncode == 1
    assert "configs/missing.txt" in run.stdout


def test_outside_manifest_does_not_hide_later_violations(group: Path) -> None:
    update(group, allowed_differences=["data.manifest"])
    update(group.parent / "control.yaml", data={"manifest": "../outside.txt"})
    update(group.parent / "model.yml", data={"manifest": "configs/m.txt"})
    (group.parents[2] / "configs/m.txt").write_text("khash/main.yaml\n")
    run = check(group)
    assert run.returncode == 1
    assert "manifest outside repository: ../outside.txt" in run.stdout
    assert "manifest configs/m.txt line 1 'khash/main.yaml' matches evaluation_projects" in run.stdout


def test_allowed_differences_still_check_inherited_split_and_manifest(group: Path) -> None:
    update(group, allowed_differences=["selection", "data"])
    update(group.parent / "model.yml", include="unsafe.yaml", selection={"metric": "acc"})
    (group.parent / "unsafe.yaml").write_text("selection: {split: test}\ndata: {manifest: configs/m.txt}\n")
    (group.parents[2] / "configs/m.txt").write_text("tasks/eval.jsonl\n")
    run = check(group)
    assert run.returncode == 1
    assert "selection.split" in run.stdout and "tasks/eval.jsonl" in run.stdout
    assert "arms differ" not in run.stdout


def test_dotted_key_cannot_hide_test_selection(group: Path) -> None:
    update(group.parent / "model.yml", selection={"split": "test"}, **{"selection.split": "valid"})
    run = check(group)
    assert run.returncode == 1
    assert "ambiguous dotted key selection.split" in run.stdout


def test_includes(group: Path) -> None:
    update(group, arms=[{"name": ext, "config": f"inherited.{ext}"} for ext in ("toml", "yaml")])
    assert check(group).returncode == 0
    update(group.parent / "bases/base.yaml", optimizer={"lr": 0.00005, "decay": 0.1})
    run = check(group)
    assert run.returncode == 1
    assert "optimizer.lr" in run.stdout


@pytest.mark.parametrize("ext", ["toml", "yaml"])
def test_load_config(group: Path, ext: str) -> None:
    load_config = runpy.run_path(str(SCRIPT))["load_config"]
    path = group.parent / f"inherited.{ext}"
    config, files = load_config(path)
    assert config == {"optimizer": {"lr": 0.00002, "decay": 0.2}, "selection": {"split": "valid"}}
    assert files == [group.parent / f"bases/base.{ext}", path]


def test_load_config_override_preserves_yaml_aliases(group: Path) -> None:
    load_config = runpy.run_path(str(SCRIPT))["load_config"]
    (group.parent / "bases/base.yaml").write_text(
        "defaults: &d {lr: 0.00002}\nstage_a: *d\nstage_b: *d\n"
    )
    path = group.parent / "model.yml"
    path.write_text("include: bases/base.yaml\nstage_a: {objective: facts}\n")
    config, _ = load_config(path)
    assert config["stage_a"] == {"lr": 0.00002, "objective": "facts"}
    assert config["defaults"] == config["stage_b"] == {"lr": 0.00002}


def test_load_config_nested_include_order(group: Path) -> None:
    load_config = runpy.run_path(str(SCRIPT))["load_config"]
    directory = group.parent
    update(directory / "model.yml", include=["inherited.toml", "bases/base.yaml"])
    config, files = load_config(directory / "model.yml")
    assert config["optimizer"] == {"lr": 0.00002, "decay": 0.1}
    assert files == [
        directory / "bases/base.toml",
        directory / "inherited.toml",
        directory / "bases/base.yaml",
        directory / "model.yml",
    ]


@pytest.mark.parametrize("missing", ["model.yml", "bases/base.yaml", "configs/fairness_policy.yaml"])
def test_missing_input(group: Path, missing: str) -> None:
    if missing == "bases/base.yaml":
        update(group, arms=[{"name": ext, "config": f"inherited.{ext}"} for ext in ("toml", "yaml")])
    root = group.parents[2] if missing.startswith("configs/") else group.parent
    (root / missing).unlink()
    run = check(group)
    assert run.returncode == 1
    assert "E2:" in run.stdout and missing in run.stdout
    assert "Traceback" not in run.stdout + run.stderr


def test_recursive_overrides_and_lists(group: Path) -> None:
    (group.parent / "bases/middle.yaml").write_text("include: base.yaml\nlayers: [1, 2]\n")
    (group.parent / "last.yml").write_text("optimizer: {lr: 0.1}\nlayers: [3]\n")
    (group.parent / "control.yaml").write_text("include: [bases/middle.yaml, last.yml]\noptimizer: {decay: 0.5}\n")
    (group.parent / "model.yml").write_text(
        "optimizer: {lr: 0.1, decay: 0.5}\nselection: {split: valid}\nlayers: [3]\n"
    )
    assert check(group).returncode == 0
    update(group.parent / "model.yml", layers=[1, 2, 3])
    run = check(group)
    assert run.returncode == 1
    assert "layers:" in run.stdout


def test_include_cycle(group: Path) -> None:
    update(group.parent / "control.yaml", include="bases/base.yaml")
    update(group.parent / "bases/base.yaml", include="../control.yaml")
    run = check(group)
    assert run.returncode == 1
    assert "cycle" in run.stdout.lower()


def test_all(group: Path) -> None:
    experiments = group.parent.parent
    other = shutil.copytree(group.parent, experiments / "E3")
    update(other / "group.yaml", id="E3")
    update(group.parent / "model.yml", optimizer={"lr": 0.00005})
    run = check("--all", experiments)
    assert run.returncode == 1
    assert "OK E3" in run.stdout
    assert "E2:" in run.stdout and "optimizer.lr" in run.stdout
    empty = experiments / "empty"
    assert check("--all", empty).returncode == 0
    empty.mkdir()
    assert check("--all", empty).returncode == 0
