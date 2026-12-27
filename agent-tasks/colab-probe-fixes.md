---
id: colab-probe-fixes
title: "Colab notebook: strip pasted secrets; the first probe's measurements"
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
The first Colab probe (2026-12-24, L4, main at d457677) trained and saved its model, then could not save it to Kaggle.
The `KAGGLE_USERNAME` secret ended in a line break, so the dataset id became `maykelmattar\r\n/fixpoint-p3-run-probe`
("Invalid Owner Id"). The notebook now strips secrets and checks the user name before using it.

# Probe measurements (L4, 4 x 1 x 256, synthetic programs with the corpus's length distribution)
- Exit status 0. Peak GPU memory 12,424 of 23,034 MiB.
- 4 optimizer steps took 307 s: the training progress bar (`4/4 [05:07]`), from "Running training" at 12:45:25 to evaluation at 12:50:33, without setup (the whole job took 485 s). TRACED's loop steps at micro-batch 0 and then every 256, so this is 769 micro-batches
  at about 0.40 s each.
- A full run (1,190 steps, about 304,400 micro-batches) would take about 34 h on an L4.
- The A100 time is still to be measured. A probe on an A100 gives it before any real run.

# Acceptance
- Secrets are stripped, and a user name with other characters stops the notebook with a message.
