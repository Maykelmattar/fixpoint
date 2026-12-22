Reviewed: 4819123cff2deab56b84e23bc9a02cdc51a6836c

Verdict: approve. Independent review by a fresh Claude agent, two rounds.
Round 1 (85e9e15): one blocking finding: programs calling qsort without <stdlib.h> (implicit int declaration)
failed to parse with the stub (210 programs). Minor: deterministic insertion sort tied facts to one comparison
order (real value_out_of_range violation on a constant array vs glibc); selection regexes missed 13 programs and
were all-or-nothing; a dead worker broke the pool; stub hash not recorded; $(FRAMAC_SHARE) not expanded in library.
While fixing, the author found the char-swap stub unsound for padded structs (padding reads cut every swap).
Round 2 (1c80513): no blocking issues. New nondeterministic memmove qsort is sound on the micro cases (counting
comparator, cast comparator, 200k global array, nmemb 0/1, partial arrays) and on 18 random kept programs
(plain / old / new): no violations, identical dead statements, no invalid alarms, alarm counts equal or lower,
precision equal or better, same run time. All 210 parse-breaking programs dropped; earlier misses fixed.
Addressed after round 2: quoted #include "stdlib.h" accepted. Accepted as minor: a program that always
OOM-kills its worker stops each rerun without a log row (none seen; fix if it happens); ~8 programs using
<malloc.h> or their own extern qsort declaration are dropped; local arrays filled to an unknown n make
copied cells possibly uninitialized after qsort (possible_ub, as before).
Operations: the drop step changes sampling, so decontam's kept.jsonl must be regenerated before extraction.
