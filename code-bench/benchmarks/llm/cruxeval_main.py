"""Run CRUXEval's inference/main.py unchanged on current vLLM and transformers.

Upstream targets vllm 0.2.6 and transformers 4.36. Two calls changed signature since;
both shims only translate arguments, so generation is the same:

- `LLM.generate(prompt_token_ids=...)` was removed: token ids now go in as `TokensPrompt`s.
- `from_pretrained(use_auth_token=...)` was removed: it is now `token=`.

Usage: python cruxeval_main.py <cruxeval inference dir> <main.py arguments...>
"""

import os
import runpy
import sys

import transformers
import vllm
from vllm.inputs import TokensPrompt

_generate = vllm.LLM.generate


def generate(self, prompts=None, sampling_params=None, *, prompt_token_ids=None, **kwargs):
    if prompt_token_ids is not None:
        prompts = [TokensPrompt(prompt_token_ids=ids) for ids in prompt_token_ids]
    return _generate(self, prompts, sampling_params, **kwargs)


_tokenizer_from_pretrained = transformers.AutoTokenizer.from_pretrained


def tokenizer_from_pretrained(*args, use_auth_token=None, **kwargs):
    if use_auth_token:
        kwargs["token"] = True
    return _tokenizer_from_pretrained(*args, **kwargs)


vllm.LLM.generate = generate
transformers.AutoTokenizer.from_pretrained = tokenizer_from_pretrained

inference_dir = os.path.abspath(sys.argv[1])
# main.py imports its siblings, and tasks/ adds ".." to sys.path to find prompts.py.
os.chdir(inference_dir)
sys.path.insert(0, inference_dir)
if os.environ.get("MONOLOGUE") == "1":
    import cruxeval_semcoder

    cruxeval_semcoder.install(inference_dir)
sys.argv = [os.path.join(inference_dir, "main.py"), *sys.argv[2:]]
runpy.run_path(sys.argv[0], run_name="__main__")
