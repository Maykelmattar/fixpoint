Reviewed: cc88b05

Independent Claude reviewer, one round. Verdict: approve.

The reviewer streamed `train.json` and `valid.json` and recomputed every number in the section, and all match:
- programs written;
- programs kept by TRACED's filter;
- word percentiles;
- all six label heads (also against `card.json`);
- the quoted shares;
- 11.4 epochs.

It checked the NULL sentence on a small Eva program and in `parse_value`. It confirmed the data was built with main's MOPSA rule: main's `encoder_data.build` on 300 valid programs gives the stored sequences, and the pre-fix code differs on 1 of them.

The private Kaggle dataset's file sizes match the local build exactly (version 2).
