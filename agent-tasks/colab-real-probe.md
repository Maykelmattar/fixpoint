---
id: colab-real-probe
title: "Colab probe with the corpus's token lengths, to price the four A100 runs"
milestone: M3
plan_sections: ["Compute and infrastructure"]
experiments: [E2]
agent: claude
risk: low
status: done
blocked_reason: ""
created: 2026-12-24
done: 2026-12-24
---
# Goal
The first A100 probe (2026-12-24) took 28.5 s per optimizer step, about 9.4 h for a full run. Its synthetic programs
were all ~1,100 words, so every batch ran at 1,024 tokens: the worst case. TRACED's collator pads each batch to its
longest program, so a real run is faster.

Colab shows 9.59 units/h for the A100 and the owner has 198 units. Whether the four E2 runs fit (E2 Amendment 2: all
four on one layout, otherwise all on Kaggle) needs the real time per step.

# Change
In probe mode the notebook now downloads the encoder data too. It gives the probe's programs the UniXcoder token
lengths of every 50th training program, through `PROBE_LENGTHS`, which `pretrain_job.sh` already accepts.

Checked locally on the corpus: 2,234 programs, median 151 tokens, 1.8% cut at 1,024. A batch of 4 averages 409
tokens with the 4 special tokens, 0.40 of the worst case. Over all rows TRACED keeps, it is about 420, so the probe
runs about 3% short.

# Acceptance
- the probe prints its length summary and the time per step in `train.log`.
