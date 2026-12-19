Reviewed: 37c57f3785e7a34066a9051d2087cc51b3d1ddcd
VERDICT: REQUEST_CHANGES

1. **major** — [scripts/fairness/check_group.py:162-191](file:///tmp/tmp.P3fRXPYMG2/scripts/fairness/check_group.py#L162-L191): Directory entries in `data.manifest` bypass `**/.../**` globs in [configs/protected_data.yaml](file:///tmp/tmp.P3fRXPYMG2/configs/protected_data.yaml#L35-L60).
   - **What is wrong:** `posixpath.normpath()` strips trailing slashes (and trailing `/.`), and `patterns()` only expands `**/` (leading or interior zero directories), not trailing `/**`. Seven `evaluation_projects` entries in `configs/protected_data.yaml` (`**/2048/**`, `**/semver/**`, `**/khash/**`, `**/libav*/**`, `**/nginx*/**`, `**/httpd*/**`, `**/libtiff*/**`) have no bare-directory pattern without `/**`, so `normpath` actively breaks matching for directory entries that end with `/`, and bare directory entries also miss.
   - **Concrete failure scenario:** A training manifest includes a held-out project directory such as `targets/oscs/khash/`, `targets/oscs/2048/`, `targets/oscs/semver/`, or `data/nginx/` (or the same paths without a trailing slash, or `targets/oscs/khash/.`). `posixpath.normpath()` normalizes `targets/oscs/khash/` to `targets/oscs/khash`, which matches neither `khash/**` nor `**/khash/**`. `check_group.py` prints `OK <id>` and exits `0`, letting held-out evaluation projects enter training data.
   - **Suggested fix:** Expand trailing `/**` in `patterns()` as well:
     ```python
     @cache
     def patterns(glob: str) -> tuple[str, ...]:
         """fnmatch requires a slash for **/, so also omit each **/ and any trailing /**."""
         head, marker, tail = glob.partition("**/")
         if not marker:
             return (glob, glob[:-3]) if glob.endswith("/**") else (glob,)
         return tuple(head + part + rest for part in ("", marker) for rest in patterns(tail))
     ```
     Add manifest test cases in [tests/test_fairness.py](file:///tmp/tmp.P3fRXPYMG2/tests/test_fairness.py#L204-L227) for directory entries like `targets/oscs/khash/` and `data/nginx` (plus a negative check such as `targets/oscs/khash_other/main.c`).

2. **minor** — [scripts/fairness/check_group.py:128-133](file:///tmp/tmp.P3fRXPYMG2/scripts/fairness/check_group.py#L128-L133) and [scripts/fairness/check_group.py:177-181](file:///tmp/tmp.P3fRXPYMG2/scripts/fairness/check_group.py#L177-L181): Incomplete policy schema validation (`budget_segments` allows empty lists; `protected_data` categories are not validated as lists of strings).
   - **What is wrong:** `budget_segments()` accepts `budget_segments: []` (returning an empty set and silently disabling budget-key protection). `check_manifest()` iterates `protected[category]` without checking that it is a non-empty list of strings; a scalar string is iterated character-by-character, and a non-string YAML scalar (e.g. an unquoted integer) raises `AttributeError` on `glob.lower()`, which is not in `INPUT_ERRORS` and escapes as a traceback.
   - **Concrete failure scenario:** If `configs/fairness_policy.yaml` is accidentally emptied to `budget_segments: []`, `allowed_differences: [optimizer]` with differing `optimizer.lr` passes with exit `0`. If `configs/protected_data.yaml` contains a non-string item such as `- 2048`, `check_group.py` crashes with an unhandled `AttributeError` traceback instead of reporting a clean exit-1 problem.
   - **Suggested fix:** Require `segments` in `budget_segments()` to be a non-empty list of non-empty strings, and validate each `protected[category]` in `check_manifest()` as a non-empty list of strings (raising `ValueError` otherwise).
