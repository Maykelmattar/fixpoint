#!/usr/bin/env python3
"""Print the changed paths (one per line on stdin) that match docs/plan_index.yaml high_risk_paths.

Exit 0 on success whether or not a path matched (output means escalate); nonzero only on errors. Used by review.sh to escalate a task declared risk: low.
"""

import fnmatch
import subprocess
import sys
from pathlib import Path

import yaml


def patterns(glob: str) -> set[str]:
    """fnmatch treats ** like *; also let `**/` match zero directories."""
    before, marker, after = glob.partition("**/")
    if not marker:
        return {glob, glob[:-3]} if glob.endswith("/**") else {glob}
    return {before + part + tail for tail in patterns(after) for part in ("", marker)}


def main() -> int:
    root = Path(subprocess.check_output(["git", "rev-parse", "--show-toplevel"], text=True).strip())
    globs = yaml.safe_load((root / "docs/plan_index.yaml").read_text())["high_risk_paths"]
    hits = [
        path
        for path in (line.strip() for line in sys.stdin)
        if path and any(fnmatch.fnmatchcase(path, p) for g in globs for p in patterns(g))
    ]
    print("\n".join(hits))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
