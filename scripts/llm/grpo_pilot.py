"""The LLM pilot on one GPU: GRPO with TRL, vLLM in the same process, the static-facts reward.

    grpo_pilot.py sample --tasks <dir or jsonl> --n 40 --seed 42 --out runs/llm-pilot/train.jsonl
    grpo_pilot.py train  --train runs/llm-pilot/train.jsonl --arm fixpoint|shuffled --out runs/llm-pilot/<arm> [...]
    grpo_pilot.py eval   --model <dir or hub id> --eval tasks/eval.jsonl --out <dir>/eval-<tag>.jsonl [...]

`sample` draws the training prompts once, so both arms train on the same prompts in the same order. `train` gives
the `fixpoint` arm the analyzers' answers as reward targets and the `shuffled` arm (PLAN's format control) the same
answers permuted within each family (`fixpoint.tasks.shuffled_answers`). Rewards are `fixpoint.scoring.score`, the
static-facts environment's reward. `eval` decodes greedily and writes one scored row per task.

Replaces prime-rl for the pilot (docs/decisions/2026-12-29-llm-compute.md, option 1): prime-rl needs two GPUs and a
Colab session has one. The run's settings, resolved, are written to `<out>/settings.json`.

Training is full fine-tuning by default (an A100). `--lora R` trains rank-R LoRA adapters on every linear layer of
the attention and MLP blocks instead, through PEFT, or through Unsloth with `--unsloth` (for a 16 GB T4; Unsloth
needs a GPU, so that path is first exercised by a GPU probe). The learning rate is constant, as in K4-llm.
"""

import argparse
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from fixpoint.scoring import final_answer, score, tagged_answer  # noqa: E402
from fixpoint.tasks import shuffled_answers  # noqa: E402

FIELDS = ("id", "family", "format", "answer", "prompt")


def task_files(path: Path) -> list[Path]:
    return sorted(path.glob("tasks-*.jsonl")) if path.is_dir() else [path]


def sample(paths: list[Path], n: int, seed: int) -> list[dict]:
    """A seeded uniform sample of n tasks (reservoir sampling over the files in order), then shuffled."""
    rng = random.Random(seed)
    chosen: list[dict] = []
    seen = 0
    for path in paths:
        with path.open(encoding="utf-8") as stream:
            for line in stream:
                if not line.strip():
                    continue
                seen += 1
                if len(chosen) < n:
                    chosen.append(json.loads(line))
                else:
                    j = rng.randrange(seen)
                    if j < n:
                        chosen[j] = json.loads(line)
    if len(chosen) < n:
        raise SystemExit(f"only {len(chosen)} tasks, {n} asked")
    rng.shuffle(chosen)
    return [{key: row[key] for key in FIELDS} for row in chosen]


def read_rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def messages(prompt: str) -> list[dict]:
    return [{"role": "user", "content": prompt}]


def reward(completions, format, answer, **_) -> list[float]:  # noqa: A002 (the dataset column's name)
    """TRL reward function: one score in [0, 1] per completion, against that row's target."""
    return [score({"format": f, "answer": json.loads(a)}, c[-1]["content"]) for c, f, a in
            zip(completions, format, answer, strict=True)]


LORA_TARGETS = ["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"]


def policy(args: argparse.Namespace):
    """The model GRPOTrainer gets, its tokenizer (None: TRL loads it) and its PEFT config (None: none or Unsloth's)."""
    if args.unsloth:
        from unsloth import FastLanguageModel  # must come before TRL's import to patch it

        model, tokenizer = FastLanguageModel.from_pretrained(
            args.model, max_seq_length=args.max_seq, load_in_4bit=False, fast_inference=args.vllm,
            max_lora_rank=args.lora, gpu_memory_utilization=args.vllm_memory)
        model = FastLanguageModel.get_peft_model(
            model, r=args.lora, lora_alpha=2 * args.lora, target_modules=LORA_TARGETS,
            use_gradient_checkpointing="unsloth", random_state=args.seed)
        return model, tokenizer, None
    if args.lora:
        from peft import LoraConfig

        return args.model, None, LoraConfig(r=args.lora, lora_alpha=2 * args.lora, target_modules=LORA_TARGETS,
                                            task_type="CAUSAL_LM")
    return args.model, None, None


def arm_rows(args: argparse.Namespace) -> list[dict]:
    """The arm's training rows; the format control's answers are permuted within each family."""
    rows = read_rows(args.train)
    if len(rows) * args.group != args.steps * args.rollouts:
        raise SystemExit(f"{len(rows)} prompts x {args.group} != {args.steps} steps x {args.rollouts} rollouts: "
                         "each prompt is used once")
    return shuffled_answers(rows, args.seed) if args.arm == "shuffled" else rows


def train(args: argparse.Namespace) -> None:
    rows = arm_rows(args)
    model, tokenizer, peft_config = policy(args)
    from datasets import Dataset
    from trl import GRPOConfig, GRPOTrainer
    data = Dataset.from_list([{"prompt": messages(r["prompt"]), "id": r["id"], "family": r["family"],
                               "format": r["format"], "answer": json.dumps(r["answer"])} for r in rows])
    args.out.mkdir(parents=True, exist_ok=True)
    accumulation = args.rollouts // args.micro_batch
    config = GRPOConfig(
        output_dir=str(args.out),
        max_steps=args.steps,
        learning_rate=args.lr,
        lr_scheduler_type="constant",
        warmup_steps=0,
        per_device_train_batch_size=args.micro_batch,
        gradient_accumulation_steps=accumulation,  # one optimizer update per step's rollouts
        num_generations=args.group,
        max_completion_length=args.max_completion,
        temperature=1.0,
        top_p=1.0,
        shuffle_dataset=False,  # the sample is already shuffled, and both arms keep its order
        seed=args.seed,
        bf16=args.bf16,
        use_vllm=args.vllm,
        vllm_mode="colocate",
        vllm_gpu_memory_utilization=args.vllm_memory,
        # vLLM releases its memory while the trainer steps, so full fine-tuning (about 27 GB of fp32 weights, gradients
        # and AdamW moments for 1.7B) fits a 40 GB A100 beside it. Unsloth manages its own vLLM.
        vllm_enable_sleep_mode=args.vllm and not args.unsloth,
        # fp32 master weights (TRL's default, stated): at lr 1e-6 a bf16 weight would not change.
        model_init_kwargs=None if args.unsloth else {"dtype": "float32"},
        gradient_checkpointing=True,
        chat_template_kwargs={"enable_thinking": args.thinking},
        logging_steps=1,
        save_strategy="no",
        report_to="none",
    )
    trainer = GRPOTrainer(model=model, reward_funcs=reward, args=config, train_dataset=data,
                          processing_class=tokenizer, peft_config=peft_config)
    settings = {"arm": args.arm, "model": args.model, "train": str(args.train), "prompts": len(rows),
                "lora": args.lora, "unsloth": args.unsloth, "trl": __import__("trl").__version__,
                "config": config.to_dict()}
    (args.out / "settings.json").write_text(json.dumps(settings, indent=2, default=str) + "\n")
    trainer.train()
    if args.lora:  # a merged checkpoint, so `eval` loads it like a full one
        merged = trainer.model.merge_and_unload()
        merged.save_pretrained(str(args.out / "final"))
        trainer.processing_class.save_pretrained(str(args.out / "final"))
    else:
        trainer.save_model(str(args.out / "final"))
    (args.out / "log_history.json").write_text(json.dumps(trainer.state.log_history, indent=2) + "\n")
    import torch

    if torch.cuda.is_available():  # the trainer's peak (vLLM's own allocations are outside PyTorch's counter)
        peak = {"max_memory_allocated_gib": torch.cuda.max_memory_allocated() / 2**30,
                "max_memory_reserved_gib": torch.cuda.max_memory_reserved() / 2**30}
        (args.out / "memory.json").write_text(json.dumps(peak, indent=2) + "\n")


def generate(model: str, prompts: list[str], max_tokens: int, thinking: bool, vllm: bool,
             dtype: str) -> list[tuple[str, int, str]]:
    """Greedy replies, each with its token count and finish reason ("length" when cut at max_tokens)."""
    if vllm:
        from vllm import LLM, SamplingParams

        llm = LLM(model=model, seed=0, dtype=dtype)
        params = SamplingParams(temperature=0.0, top_p=1.0, max_tokens=max_tokens)
        outputs = llm.chat([messages(p) for p in prompts], params,
                           chat_template_kwargs={"enable_thinking": thinking})
        return [(o.outputs[0].text, len(o.outputs[0].token_ids), o.outputs[0].finish_reason) for o in outputs]
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(model)
    lm = AutoModelForCausalLM.from_pretrained(model, dtype=getattr(torch, dtype))
    replies = []
    for prompt in prompts:
        ids = tokenizer.apply_chat_template(messages(prompt), add_generation_prompt=True, return_tensors="pt",
                                            enable_thinking=thinking, return_dict=True)
        out = lm.generate(**ids, max_new_tokens=max_tokens, do_sample=False)
        new = out[0, ids["input_ids"].shape[1]:]
        finish = "length" if len(new) >= max_tokens else "stop"
        replies.append((tokenizer.decode(new, skip_special_tokens=True), len(new), finish))
    return replies


def evaluate(args: argparse.Namespace) -> None:
    rows = read_rows(args.eval)
    replies = generate(args.model, [r["prompt"] for r in rows], args.max_completion, args.thinking, args.vllm,
                       args.dtype)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", encoding="utf-8") as stream:
        for row, (reply, tokens, finish) in zip(rows, replies, strict=True):
            task = {"format": row["format"], "answer": row["answer"]}
            stream.write(json.dumps({"id": row["id"], "family": row["family"], "score": score(task, reply),
                                     "tagged": tagged_answer(reply) is not None,
                                     "answered": final_answer(reply) is not None, "tokens": tokens,
                                     "finish": finish, "reply": reply}) + "\n")
    scores = [json.loads(line)["score"] for line in args.out.read_text().splitlines()]
    print(json.dumps({"model": args.model, "n": len(scores), "mean": sum(scores) / len(scores)}))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    s = sub.add_parser("sample")
    s.add_argument("--tasks", type=Path, required=True, help="a build_tasks.py output dir, or one jsonl")
    s.add_argument("--n", type=int, required=True)
    s.add_argument("--seed", type=int, default=42)
    s.add_argument("--out", type=Path, required=True)
    for name in ("train", "eval"):
        p = sub.add_parser(name)
        p.add_argument("--model", default="Qwen/Qwen3-1.7B")
        p.add_argument("--out", type=Path, required=True)
        p.add_argument("--max-completion", type=int, default=1024)
        p.add_argument("--thinking", action=argparse.BooleanOptionalAction, default=False)
        p.add_argument("--vllm", action=argparse.BooleanOptionalAction, default=True)
    t = sub.choices["train"]
    t.add_argument("--train", type=Path, required=True)
    t.add_argument("--arm", choices=("fixpoint", "shuffled"), required=True)
    t.add_argument("--steps", type=int, default=10)
    t.add_argument("--rollouts", type=int, default=16, help="rollouts per optimizer update")
    t.add_argument("--group", type=int, default=4, help="rollouts per prompt")
    t.add_argument("--micro-batch", type=int, default=4)
    t.add_argument("--lr", type=float, default=1e-6)
    t.add_argument("--seed", type=int, default=42)
    t.add_argument("--bf16", action=argparse.BooleanOptionalAction, default=True)
    t.add_argument("--vllm-memory", type=float, default=0.3, help="share of GPU memory for the colocated vLLM")
    t.add_argument("--lora", type=int, default=0, help="LoRA rank (0: full fine-tuning)")
    t.add_argument("--unsloth", action="store_true", help="load and train through Unsloth (needs --lora and a GPU)")
    t.add_argument("--max-seq", type=int, default=8192, help="Unsloth's maximum sequence length")
    e = sub.choices["eval"]
    e.add_argument("--eval", type=Path, required=True)
    # fp32 by default: 10 updates at 1e-6 move a weight by at most about 1e-5, below bf16's resolution for most
    # weights, so a bf16 evaluation would round most of the training away.
    e.add_argument("--dtype", choices=("float32", "bfloat16"), default="float32")
    args = parser.parse_args()
    if args.command == "sample":
        rows = sample(task_files(args.tasks), args.n, args.seed)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    elif args.command == "train":
        if args.rollouts % args.micro_batch or args.rollouts % args.group:
            raise SystemExit("--rollouts must be a multiple of --micro-batch and --group")
        if args.unsloth and not args.lora:
            raise SystemExit("--unsloth needs --lora")
        train(args)
    else:
        evaluate(args)


if __name__ == "__main__":
    main()
