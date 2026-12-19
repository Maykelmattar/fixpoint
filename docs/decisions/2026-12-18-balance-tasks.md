# Answer balance for E7 and E20

## Context

Evaluation keeps its natural distribution by default.

## Options considered

Balancing each target separately could discard a target whose only answer
is rare across the whole run. Equalizing every class to the smallest
would discard extra tasks whenever the cap allows a larger sample.
Relaxing the cap would leave an answer shortcut.

## Decision

The optional `fixpoint tasks --balance MAX_SHARE` step pools targets after
the usual per-target selection.

Within each yes/no or pair family, cap all class counts at the largest feasible
integer `k`.
With `n` observed classes the smallest possible majority share is `1/n`.
If the requested cap is lower, drop the family and warn, including when
there is only one class.

The sidecar records counts for all families before and after sampling so
the natural rates and any exclusions remain visible.

## Reasons

For a given largest class of size `k`, retaining up to `k` items from every
other class gives the largest possible total and the smallest possible
majority share. This share increases or stays constant as `k` grows,
so binary search finds the maximum.
