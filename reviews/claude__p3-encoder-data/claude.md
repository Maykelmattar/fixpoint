Reviewed: 4753bf1

Independent Claude reviewer, three rounds. Verdict: approve.

Round 1 (4530d4a) found nothing blocking in the data and label code or in the monkeypatching. It checked:
- `Ġ` alignment;
- label placement;
- that the patched globals are read at call time;
- the model's output tuple;
- the fairness of the `mlm` arm.

It found two blocking problems in the Kaggle run path, both fixed in 250db26:
1. **Lost loss log.** tqdm's `\r` put the log lines on the progress-bar line, and the log filter dropped them.
   Fixed with `tr '\r' '\n'`, and the full `train.log` is kept.
2. **Out of memory.** 8 x 1,024 tokens per T4 does not fit. Fixed with the 4 x 2 x 128 layout and a GPU probe.
   Measured on Kaggle T4 x2: peak 12.6 of 15.4 GB.

Round 2's non-blocking note: TRACED's loop all-reduces gradients on every micro-batch. Addressed in 57a98ca by
`SyncAtStepAccelerator`, which syncs only on the micro-batches where TRACED's loop steps. Round 3 checked it
against torch 1.12 DDP, accelerate 0.14 and TRACED's loop, and approved. Its edge case, a mid-epoch break followed
by another epoch, is fixed in 4753bf1: the counter resets at each new pass over the loader. A two-GPU probe at
4753bf1 ran cleanly.

Other non-blocking notes applied:
- classes absent from training get weight 1, so the evaluation loss stays finite;
- `--train_file=` is parsed;
- the job checks its data path early.

Before merge: build the full corpus after MOPSA, and record its label counts and the program count after TRACED's
filter.
