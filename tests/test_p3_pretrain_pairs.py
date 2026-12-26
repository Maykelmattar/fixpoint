"""scripts/p3/pretrain.py's pairwise dependence objectives: features, collator, pooling, loss and the arms without
them. Needs TRACED's environment (torch, transformers 4.24) and the cached unixcoder-base-nine tokenizer; skipped
otherwise. Run with that environment's Python, for example ~/.local/share/fixpoint-tools/traced-cpu/bin/python -m
pytest tests/test_p3_pretrain_pairs.py, after `git submodule update --init code-bench/third_party/TRACED_ICSE_24`.
That CPU environment was made with:

    uv venv --python 3.8 traced-cpu
    uv pip install --python traced-cpu/bin/python --index-url https://download.pytorch.org/whl/cpu torch==2.0.1
    uv pip install --python traced-cpu/bin/python transformers==4.24.0 tokenizers==0.13.2 accelerate==0.14.0 \
        datasets==2.6.1 evaluate==0.3.0 huggingface-hub==0.10.1 numpy==1.23.4 pytest tqdm==4.64.1 \
        scikit-learn==1.1.3 pandas==1.5.1 pyarrow==10.0.0
"""

import importlib.util
import os
import types
from pathlib import Path

import pytest

torch = pytest.importorskip("torch")
transformers = pytest.importorskip("transformers")
os.environ.setdefault("HF_HUB_OFFLINE", "1")

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("pretrain", ROOT / "scripts/p3/pretrain.py")
pretrain = importlib.util.module_from_spec(spec)
try:
    spec.loader.exec_module(pretrain)
    TOKENIZER = transformers.AutoTokenizer.from_pretrained("microsoft/unixcoder-base-nine")
except Exception as error:  # TRACED's packages or the tokenizer missing
    pytest.skip(f"needs TRACED's environment and the tokenizer: {error}", allow_module_level=True)

# Lines 1-5: `int main() {` has no statement, 2-4 are statements, `}` has none.
WORDS = "int main ( ) { int x = 1 ; if ( x ) x = 2 ; return x ; }"
LINES = "1 1 1 1 1 2 2 2 2 2 3 3 3 3 3 3 3 3 4 4 4 5"


def examples(ctrl="3:3 4:3", data="3:2 4:2 4:3"):
    labels = " ".join(["##"] * len(WORDS.split()))
    varied = " ".join(["a", "b"] * (len(WORDS.split()) // 2))  # TRACED's filter needs two distinct labels
    return {"src_seq": [WORDS], "entry_variables": [""], "var_type_seq": [varied], "value_type_seq": [varied],
            "abstract_value_seq": [varied], "reach_seq": [labels], "branch_seq": [labels], "rte_seq": [labels],
            "line_seq": [LINES], "dep_lines": ["2 3 4"], "ctrl_pairs": [ctrl], "data_pairs": [data]}


@pytest.fixture
def pairs_on(monkeypatch):
    monkeypatch.setitem(pretrain.SETTINGS, "pair_weights", {"ctrl": 1.0, "data": 1.0})


def features(max_length=512):
    args = types.SimpleNamespace(max_input_value_length=16, max_seq_length=max_length)
    vocab = {name: {"a": 0, "b": 1} for name in ("var_type_seq", "value_type_seq", "abstract_value_seq")}
    keys = {**pretrain.KEYS, **vocab}
    old = pretrain.KEYS
    pretrain.KEYS = keys
    try:
        return pretrain.process(args, TOKENIZER, examples())
    finally:
        pretrain.KEYS = old


def test_pair_features_align_with_lines(pairs_on):
    out = features()
    node_ids, tokens = out["node_ids"][0], out["input_ids"][0]
    assert len(node_ids) == len(tokens)
    words = [TOKENIZER._convert_id_to_token(t) for t in tokens]
    by_line = {}
    for word, node in zip(words, node_ids):
        by_line.setdefault(node, []).append(word.lstrip("Ġ"))
    assert by_line[0] == ["int", "x", "=", "1", ";"]  # line 2
    assert by_line[1][:2] == ["if", "("] and by_line[2] == ["return", "x", ";"]
    assert "main" in by_line[-1] and "}" in by_line[-1]  # line 1 and 5 have no statement
    # the count first, then the pairs between node numbers: line 3 is node 1, line 2 node 0, line 4 node 2
    assert out["ctrl_pairs"][0] == [1, 2, 1]  # 3:3 is a self pair: never a label
    assert out["data_pairs"][0] == [3, 1, 0, 2, 0, 2, 1]


def test_truncation_drops_lines_and_their_pairs(pairs_on):
    full = features()
    cut = next(k for k, node in enumerate(full["node_ids"][0]) if node == 2)  # the first token of line 4
    out = features(max_length=cut)
    assert max(out["node_ids"][0]) == 1 and len(out["node_ids"][0]) == cut
    assert out["ctrl_pairs"][0] == [0] and out["data_pairs"][0] == [1, 1, 0]


def test_collator_builds_label_matrices(pairs_on):
    out = features()
    rows = [{name: out[name][0] for name in out}]
    short = {name: (value[:4] if isinstance(value, list) and not name.endswith("_pairs") else value)
             for name, value in rows[0].items()}
    short["ctrl_pairs"], short["data_pairs"] = [0], [0]
    batch = pretrain.Collator(TOKENIZER)([rows[0], short])
    assert batch["node_ids"].shape == batch["input_ids"].shape and int(batch["node_ids"][1, 4:].max()) == -1
    assert batch["ctrl_labels"].shape == (2, 3, 3)
    assert batch["ctrl_labels"][0].nonzero().tolist() == [[2, 1]]
    assert batch["data_labels"][0].nonzero().tolist() == [[1, 0], [2, 0], [2, 1]]
    assert int(batch["data_labels"][1].sum()) == 0


def test_pool_lines_and_pair_loss():
    hidden = torch.arange(2 * 4 * 2, dtype=torch.float).view(2, 4, 2)
    node_ids = torch.tensor([[-1, 0, 0, 1], [1, -1, -1, -1]])
    lines, present = pretrain.pool_lines(hidden, node_ids)
    assert torch.allclose(lines[0, 0], hidden[0, 1:3].mean(0)) and torch.allclose(lines[0, 1], hidden[0, 3])
    assert present.tolist() == [[True, True], [False, True]]
    logits = torch.zeros(2, 2, 2, requires_grad=True)
    labels = torch.tensor([[[0, 1], [0, 0]], [[1, 1], [1, 1]]], dtype=torch.uint8)
    loss = pretrain.pair_loss(logits, labels, present)
    # pairs (0,1) and (1,0) of the first program only: the diagonal and the absent line 0 of the second are masked
    assert loss.item() == pytest.approx(torch.nn.functional.binary_cross_entropy_with_logits(
        torch.zeros(2), torch.tensor([1.0, 0.0])).item())
    none = pretrain.pair_loss(logits, labels, torch.tensor([[True, False], [False, False]]))
    none.backward()
    assert none.item() == 0.0 and logits.grad is not None


def tiny_model():
    config = transformers.RobertaConfig(vocab_size=TOKENIZER.vocab_size, hidden_size=32, num_hidden_layers=2,
                                        num_attention_heads=2, intermediate_size=64, max_position_embeddings=600)
    torch.manual_seed(0)
    return pretrain.FixpointModel(config, num_abs_value=len(pretrain.ABS_VALUE))


def test_model_trains_the_pair_heads(pairs_on):
    out = features()
    batch = pretrain.Collator(TOKENIZER)([{name: out[name][0] for name in out}])
    model = tiny_model()
    outputs = model(**batch)
    assert len(outputs) == 9 + 6 + 2
    ctrl, data = outputs[-2], outputs[-1]
    assert ctrl.item() > 0 and data.item() > 0
    outputs[0].backward()
    assert all(p.grad is not None for p in model.pair_cls.parameters())


def test_arms_without_pairs_are_unchanged():
    # E2's arms run without the pairwise weights: no pair head, the same outputs as before
    assert pretrain.SETTINGS["pair_weights"] == {}
    model = tiny_model()
    assert not any(name.startswith("pair_cls") for name, _ in model.named_parameters())
    out = features()
    assert "node_ids" not in out
    batch = pretrain.Collator(TOKENIZER)([{name: out[name][0] for name in out}])
    assert not any(name in batch for name in ("node_ids", "ctrl_labels", "data_labels"))
    outputs = model(**batch)
    assert len(outputs) == 9 + 6  # the loss, 7 losses, the MLM scores and 6 heads' logits


def test_datasets_map_keeps_the_pair_lists(pairs_on):
    datasets = pytest.importorskip("datasets")
    rows = {name: values * 2 for name, values in examples().items()}
    rows["ctrl_pairs"], rows["data_pairs"] = ["", "4:3"], ["", "3:2"]  # the first program has no pair
    args = types.SimpleNamespace(max_input_value_length=16, max_seq_length=512)
    vocab = {name: {"a": 0, "b": 1} for name in ("var_type_seq", "value_type_seq", "abstract_value_seq")}
    old, pretrain.KEYS = pretrain.KEYS, {**pretrain.KEYS, **vocab}
    try:
        data = datasets.Dataset.from_dict(rows).map(lambda batch: pretrain.process(args, TOKENIZER, batch),
                                                    batched=True, batch_size=1, remove_columns=list(rows))
    finally:
        pretrain.KEYS = old
    assert data["ctrl_pairs"] == [[0], [1, 2, 1]] and data["data_pairs"] == [[0], [1, 1, 0]]
    batch = pretrain.Collator(TOKENIZER)([data[0], data[1]])
    assert int(batch["ctrl_labels"][0].sum()) == 0 and batch["ctrl_labels"][1].nonzero().tolist() == [[2, 1]]


@pytest.mark.parametrize("checkpoint", ["backbone", "model"])
def test_pair_heads_leave_the_random_stream_alone(tmp_path, monkeypatch, checkpoint):
    # TRACED seeds before building the model and then shuffles and masks from the same stream: the pair heads must
    # not move it, or the PDBERT-style arm would see other batches and masks than the other arms. "backbone" is a
    # checkpoint without heads, as unixcoder-base-nine (every head initialized as a missing key).
    model = tiny_model()
    (model.roberta if checkpoint == "backbone" else model).save_pretrained(tmp_path)
    after, built = {}, {}
    for arm, weights in (("off", {}), ("on", {"ctrl": 1.0, "data": 1.0})):
        monkeypatch.setitem(pretrain.SETTINGS, "pair_weights", weights)
        torch.manual_seed(42)
        built[arm] = pretrain.FixpointModel.from_pretrained(tmp_path, num_abs_value=len(pretrain.ABS_VALUE))
        after[arm] = torch.get_rng_state()
        torch.manual_seed(42)
        built[arm + "-fresh"] = pretrain.FixpointModel(model.config, num_abs_value=len(pretrain.ABS_VALUE))
        after[arm + "-fresh"] = torch.get_rng_state()
    assert torch.equal(after["off"], after["on"]) and torch.equal(after["off-fresh"], after["on-fresh"])
    for kind in ("", "-fresh"):  # every other weight is the same; each head gets its own initialization
        off, on = dict(built["off" + kind].named_parameters()), dict(built["on" + kind].named_parameters())
        assert all(torch.equal(value, on[name]) for name, value in off.items())
        assert not torch.equal(on["pair_cls.ctrl.mlp.weight"], on["pair_cls.data.mlp.weight"])


def test_pair_heads_leave_the_cuda_seed_alone(monkeypatch):
    # dropout draws on the GPU: building the heads must not reseed CUDA (the fork restores only the CPU stream)
    calls = []
    monkeypatch.setattr(torch.cuda, "manual_seed_all", lambda seed: calls.append(seed))
    monkeypatch.setattr(torch.cuda, "manual_seed", lambda seed: calls.append(seed))
    monkeypatch.setitem(pretrain.SETTINGS, "pair_weights", {"ctrl": 1.0, "data": 1.0})
    tiny_model()
    assert calls == [0]  # tiny_model's own torch.manual_seed(0), nothing from the heads
