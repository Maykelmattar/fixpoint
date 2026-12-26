import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


m1 = load("m1_encoders", "scripts/cluster/m1_encoders.py")
select_lr = load("select_lr", "scripts/p3/select_lr.py")


def test_e2_matrix_lists_the_two_arms_on_the_four_tasks():
    rows = m1.matrix(yaml.safe_load((ROOT / "configs/e2_finetune.yaml").read_text()))
    assert len(rows) == 4 * 2 * 3
    assert {task for task, _, _ in rows} == {"poj104", "devign", "reveal", "d2a"}
    assert {model for _, model, _ in rows} == {"fixpoint", "mlm"}
    out = subprocess.run([sys.executable, str(ROOT / "scripts/cluster/m1_encoders.py"), "--list"], check=True,
                         cwd=ROOT, capture_output=True, text=True,
                         env={"MATRIX_CONFIG": "configs/e2_finetune.yaml", "PATH": "/usr/bin:/bin"}).stdout
    assert out.splitlines()[0] == "0\tpoj104\tfixpoint\t42"
    assert len(out.splitlines()) == 24


def test_model_path_needs_a_selected_rate_and_one_checkpoint(tmp_path):
    config = {"lr": {"fixpoint": None}, "paths": {"fixpoint": f"{tmp_path}/**/p3/fixpoint-lr{{lr}}"}}
    assert m1.model_path(config, "unixcoder") == "unixcoder"  # no path: the name, as M1
    with pytest.raises(SystemExit, match="no learning rate"):
        m1.model_path(config, "fixpoint")
    config["lr"]["fixpoint"] = "2e-5"
    with pytest.raises(SystemExit, match="0 checkpoints"):
        m1.model_path(config, "fixpoint")
    run = tmp_path / "notebooks/owner/fixpoint-p3-fixpoint-2em5/p3/fixpoint-lr2e-5"
    run.mkdir(parents=True)
    with pytest.raises(SystemExit, match="0 checkpoints"):  # a folder without the saved model does not count
        m1.model_path(config, "fixpoint")
    (run / "pytorch_model.bin").write_text("x")
    (tmp_path / "other/p3/fixpoint-lr5e-5").mkdir(parents=True)
    (tmp_path / "other/p3/fixpoint-lr5e-5/pytorch_model.bin").write_text("x")
    assert m1.model_path(config, "fixpoint") == str(run)
    copy = tmp_path / "copy/p3/fixpoint-lr2e-5"
    copy.mkdir(parents=True)
    (copy / "pytorch_model.bin").write_text("x")
    with pytest.raises(SystemExit, match="2 checkpoints"):
        m1.model_path(config, "fixpoint")


def test_e2_config_refuses_to_run_before_selection():
    config = yaml.safe_load((ROOT / "configs/e2_finetune.yaml").read_text())
    for arm in ("fixpoint", "mlm"):
        rate = config["lr"][arm]
        if rate is None:  # not selected yet
            with pytest.raises(SystemExit, match="no learning rate"):
                m1.model_path(config, arm)
        else:  # a selected rate is one of K5's grid, and the run looks for that rate's checkpoint only
            assert rate in ("2e-5", "5e-5")
            with pytest.raises(SystemExit, match=f"{arm}-lr{rate}"):
                m1.model_path(config, arm)


def write_run(path: Path, total: float, mlm: float, steps: int = 1190, saved: bool = True, done: bool = True):
    path.mkdir(parents=True)
    bar = f"100%|##########| {steps}/{steps} [6:01:00<00:00, 18.2s/it]" if done else "50%| 595/1190 ["
    path.joinpath("train.log").write_text(
        f"INFO -   Total optimization steps = {steps}\n"
        "INFO - epoch 0 --- eval_loss: 99.0, eval_perplexity: 1.0, eval_mlm_loss: 99.0, eval_var_type_loss: 1.0\n"
        f"{bar}\rINFO - ***** Running evaluation *****\n"
        f"INFO - epoch 11 --- eval_loss: {total}, eval_perplexity: 3.0, eval_mlm_loss: {mlm}, eval_var_type_loss: 0.1\n")
    if saved:
        path.joinpath("pytorch_model.bin").write_text("x")


def test_select_lr_uses_each_arms_own_objective(tmp_path):
    write_run(tmp_path / "f2", total=3.0, mlm=1.0)
    write_run(tmp_path / "f5", total=2.5, mlm=1.2)
    chosen = select_lr.select("fixpoint", {"2e-5": tmp_path / "f2", "5e-5": tmp_path / "f5"})
    assert chosen["lr"] == "5e-5" and chosen["losses"] == {"2e-5": 3.0, "5e-5": 2.5}  # the total loss
    assert select_lr.select("mlm", {"2e-5": tmp_path / "f2", "5e-5": tmp_path / "f5"})["lr"] == "2e-5"  # MLM loss
    write_run(tmp_path / "t2", total=2.0, mlm=1.0)
    write_run(tmp_path / "t5", total=2.0, mlm=1.0)
    assert select_lr.select("fixpoint", {"2e-5": tmp_path / "t2", "5e-5": tmp_path / "t5"})["lr"] == "2e-5"  # tie
    pdbert = select_lr.select("pdbert", {"2e-5": tmp_path / "f2", "5e-5": tmp_path / "f5"})
    assert pdbert["lr"] == "5e-5" and pdbert["objective"] == "total"  # MLM and the weighted dependence losses


@pytest.mark.parametrize("kwargs, message", [({"steps": 4}, "Total optimization steps"),
                                             ({"done": False}, "never reached"),
                                             ({"saved": False}, "pytorch_model.bin")])
def test_select_lr_refuses_unfinished_runs(tmp_path, kwargs, message):
    write_run(tmp_path / "bad", total=1.0, mlm=1.0, **kwargs)
    write_run(tmp_path / "good", total=2.0, mlm=2.0)
    with pytest.raises(SystemExit, match=message):
        select_lr.select("fixpoint", {"2e-5": tmp_path / "bad", "5e-5": tmp_path / "good"})


def test_exec_job_resolves_one_checkpoint(tmp_path):
    script = (ROOT / "scripts/kaggle/exec_job.sh").read_text()
    resolve = re.search(r"^resolve\(\) \{.*?^\}\n", script, re.S | re.M).group(0)
    run = tmp_path / "notebooks/owner/k/p3/fixpoint-lr2e-5"
    run.mkdir(parents=True)
    (run / "pytorch_model.bin").write_text("x")
    found = subprocess.run(["bash", "-c", resolve + f'resolve "{tmp_path}/**/p3/fixpoint-lr2e-5"'],
                           capture_output=True, text=True)
    assert found.returncode == 0 and found.stdout.strip() == str(run)
    missing = subprocess.run(["bash", "-c", resolve + f'resolve "{tmp_path}/**/p3/mlm-lr2e-5"'],
                             capture_output=True, text=True)
    assert missing.returncode != 0 and "0 checkpoints" in missing.stderr


def test_push_passes_the_matrix_and_kernel_sources(tmp_path):
    remote = subprocess.run(["git", "branch", "-r", "--contains", "HEAD"], cwd=ROOT, capture_output=True, text=True)
    if not remote.stdout.strip():
        pytest.skip("push.sh needs a commit that is on a remote branch")
    out = subprocess.run(["bash", "scripts/kaggle/push.sh", "e2-test", "0 1", "HEAD"], cwd=ROOT, capture_output=True,
                         text=True, check=True,
                         env={"PATH": "/usr/bin:/bin", "NO_PUSH": "1", "TMPDIR": str(tmp_path), "MATRIX": "configs/e2_finetune.yaml",
                              "KERNEL_SOURCES": "me/fixpoint-p3-fixpoint-2em5 me/fixpoint-p3-mlm-2em5"}).stdout
    folder = Path(out.strip().splitlines()[-1])
    meta = json.loads((folder / "kernel-metadata.json").read_text())
    assert meta["kernel_sources"] == ["me/fixpoint-p3-fixpoint-2em5", "me/fixpoint-p3-mlm-2em5"]
    assert "MATRIX_CONFIG='configs/e2_finetune.yaml'" in (folder / "kernel.py").read_text()


def test_select_lr_refuses_a_step_past_the_budget_and_records_the_checkpoint(tmp_path):
    write_run(tmp_path / "over", total=1.0, mlm=1.0)
    with (tmp_path / "over/train.log").open("a") as log:
        log.write("100%|##########| 1191/1190 [6:02:00<00:00, 18.2s/it]\n")
    write_run(tmp_path / "good", total=2.0, mlm=2.0)
    with pytest.raises(SystemExit, match="past 1190"):
        select_lr.select("fixpoint", {"2e-5": tmp_path / "over", "5e-5": tmp_path / "good"})
    write_run(tmp_path / "good2", total=3.0, mlm=3.0)
    chosen = select_lr.select("fixpoint", {"2e-5": tmp_path / "good", "5e-5": tmp_path / "good2"})
    assert chosen["sha256"] == m1.checksum(str(tmp_path / "good")).split()[1]


def test_each_matrix_has_its_own_root():
    def root(config):
        return subprocess.run([sys.executable, str(ROOT / "scripts/cluster/m1_encoders.py"), "--root"], check=True,
                              cwd=ROOT, capture_output=True, text=True,
                              env={"MATRIX_CONFIG": config, "PATH": "/usr/bin:/bin"}).stdout.strip()
    assert root("configs/m1_encoders.yaml") == "runs/m1"
    assert root("configs/e2_finetune.yaml") == "runs/e2"
    assert "runs/m1" not in (ROOT / "scripts/gpu/run.sh").read_text().replace("(runs/m1, or", "")
