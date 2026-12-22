"""Phase 2 corpus decontamination against evaluation benchmarks.

Provides:
- Deterministic C/C++ token normalization (strip comments/whitespace, map identifiers
  and literals to placeholders, keep keywords/preprocessor directives/operators).
- k-token shingling with deterministic 64-bit hashes.
- Banded MinHash LSH (numpy-accelerated with pure-Python stdlib fallback) and exact
  Jaccard verification of every candidate pair.
- Loaders for every evaluation set (POJ-104, Devign, ReVeal, D2A, TRACED CodeNet
  execution estimation, PrimeVul, held-out static-facts, CRUXEval-X C++).
- Project-level and CodeNet problem-level exclusions including identical_problem_clusters
  twins.
"""

from __future__ import annotations

import csv
import hashlib
import json
import os
import posixpath
import random
import re
import sys
from collections import defaultdict
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

try:
    import numpy as np
except ImportError:  # pragma: no cover - fallback when running without optional env group
    np = None  # type: ignore[assignment]

csv.field_size_limit(sys.maxsize)

EVAL_SET_NAMES: tuple[str, ...] = (
    "poj104",
    "devign",
    "reveal",
    "d2a",
    "traced_exec",
    "primevul",
    "static_facts",
    "cruxeval_x_cpp",
)

# ---------------------------------------------------------------------------
# C / C++ token normalization
# ---------------------------------------------------------------------------
# Normalization scheme:
#   1. Remove C phase-2 line splices (`\\\n` and `\\\r\n`).
#   2. Strip all `// ...` line comments, `/* ... */` block comments, and whitespace.
#   3. Replace string literals with `STR`, character literals with `CHAR`, and
#      integer/floating-point numeric literals with `NUM`.
#   4. Keep C11/C23 and core C++ keywords verbatim, as well as preprocessor directive
#      names immediately following `#` (e.g. `# include`, `# define`).
#   5. Replace all remaining identifiers (variable, function, struct, type, and macro
#      names) with `ID`.
#   6. Keep all multi-character and single-character operators and punctuators verbatim.
#
# This makes the token stream invariant to Type-1 (whitespace/comment) and Type-2
# (identifier/literal renaming) transformations while preserving control-flow and
# syntactic structure.

C_CPP_KEYWORDS: frozenset[str] = frozenset(
    {
        # C89 / C99 / C11 / C23
        "auto",
        "break",
        "case",
        "char",
        "const",
        "continue",
        "default",
        "do",
        "double",
        "else",
        "enum",
        "extern",
        "float",
        "for",
        "goto",
        "if",
        "inline",
        "int",
        "long",
        "register",
        "restrict",
        "return",
        "short",
        "signed",
        "sizeof",
        "static",
        "struct",
        "switch",
        "typedef",
        "union",
        "unsigned",
        "void",
        "volatile",
        "while",
        "_Alignas",
        "_Alignof",
        "_Atomic",
        "_Bool",
        "_Complex",
        "_Generic",
        "_Imaginary",
        "_Noreturn",
        "_Static_assert",
        "_Thread_local",
        "alignas",
        "alignof",
        "bool",
        "constexpr",
        "false",
        "nullptr",
        "static_assert",
        "thread_local",
        "true",
        "typeof",
        "typeof_unqual",
        # Core C++ keywords (CRUXEval-X C++, POJ-104, PrimeVul, ReVeal)
        "catch",
        "char8_t",
        "char16_t",
        "char32_t",
        "class",
        "const_cast",
        "decltype",
        "delete",
        "dynamic_cast",
        "explicit",
        "friend",
        "mutable",
        "namespace",
        "new",
        "noexcept",
        "operator",
        "override",
        "final",
        "private",
        "protected",
        "public",
        "reinterpret_cast",
        "static_cast",
        "template",
        "this",
        "throw",
        "try",
        "typename",
        "using",
        "virtual",
        "wchar_t",
    }
)

PP_DIRECTIVES: frozenset[str] = frozenset(
    {
        "define",
        "elif",
        "elifdef",
        "elifndef",
        "else",
        "endif",
        "error",
        "if",
        "ifdef",
        "ifndef",
        "include",
        "line",
        "pragma",
        "undef",
        "warning",
    }
)

_LINE_SPLICE_RE = re.compile(r"\\\r?\n")

_TOKEN_RE = re.compile(
    r"""
      (?P<comment>//[^\n]*|/\*[\s\S]*?(?:\*/|$))
    | (?P<ws>\s+)
    | (?P<str>(?:u8|u|U|L)?"(?:\\[\s\S]|[^"\\])*")
    | (?P<char>(?:u8|u|U|L)?'(?:\\[\s\S]|[^'\\])*')
    | (?P<num>0[xX][0-9a-fA-F']+(?:\.[0-9a-fA-F']*)?(?:[pP][+-]?[0-9']+)?[uUlLfFdD]*
            | 0[bB][01']+[uUlL]*
            | (?:\d[\d']*(?:\.[\d']*)?|\.\d[\d']*)(?:[eE][+-]?[\d']+)?[uUlLfFdD]*)
    | (?P<ident>[A-Za-z_][A-Za-z0-9_]*)
    | (?P<op><<=|>>=|\.\.\.|->\*|<=>|->|\+\+|--|<<|>>|<=|>=|==|!=|&&|\|\||\+=|-=|\*=|/=|%=|&=|\^=|\|=|::|\.\*|\#\#
            |[{}()\[\].,;?:~+\-*/%&|^!=<>#\\])
    | (?P<other>.)
    """,
    re.VERBOSE,
)

_FENCED_CODE_RE = re.compile(r"```[A-Za-z0-9_+-]*\n(.*?)```", re.DOTALL)
_LINE_PREFIX_RE = re.compile(r"^\s*\d+\s*\|\s?", re.MULTILINE)
_CODENET_PID_RE = re.compile(r"\b(p\d{5})\b")

# 64-bit SplitMix / rolling-hash constants (identical in numpy uint64 and Python int).
_MASK64 = 0xFFFFFFFFFFFFFFFF
_SHINGLE_MUL = 0x9E3779B97F4A7C15
_SM_C1 = 0xBF58476D1CE4E5B9
_SM_C2 = 0x94D049BB133111EB

_TOKEN_HASH_CACHE: dict[str, int] = {}


def _token_hash64(token: str) -> int:
    cached = _TOKEN_HASH_CACHE.get(token)
    if cached is not None:
        return cached
    value = int.from_bytes(hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest(), "little")
    _TOKEN_HASH_CACHE[token] = value
    return value


def normalize_c_tokens(code: str) -> list[str]:
    """Tokenize and normalize C/C++ source code into canonical tokens."""
    cleaned = _LINE_SPLICE_RE.sub("", code)
    tokens: list[str] = []
    keywords = C_CPP_KEYWORDS
    directives = PP_DIRECTIVES
    prev_hash = False
    for match in _TOKEN_RE.finditer(cleaned):
        kind = match.lastgroup
        if kind in ("comment", "ws"):
            continue
        if kind == "ident":
            text = match.group()
            if text in keywords or (prev_hash and text in directives):
                tokens.append(text)
            else:
                tokens.append("ID")
            prev_hash = False
        elif kind == "op":
            text = match.group()
            tokens.append(text)
            prev_hash = text == "#"
        elif kind == "num":
            tokens.append("NUM")
            prev_hash = False
        elif kind == "str":
            tokens.append("STR")
            prev_hash = False
        elif kind == "char":
            tokens.append("CHAR")
            prev_hash = False
        else:
            tokens.append("OTHER")
            prev_hash = False
    return tokens


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DecontamConfig:
    shingle_k: int = 5
    jaccard_threshold: float = 0.8
    num_perm: int = 144
    lsh_bands: int = 24
    lsh_rows: int = 6
    min_tokens: int = 5
    seed: int = 42

    def __post_init__(self) -> None:
        if self.shingle_k < 1:
            raise ValueError(f"shingle_k must be >= 1, got {self.shingle_k}")
        if not (0.0 < self.jaccard_threshold <= 1.0):
            raise ValueError(f"jaccard_threshold must be in (0, 1], got {self.jaccard_threshold}")
        if self.num_perm < 1 or self.lsh_bands < 1 or self.lsh_rows < 1:
            raise ValueError("num_perm, lsh_bands, and lsh_rows must be >= 1")
        if self.lsh_bands * self.lsh_rows != self.num_perm:
            raise ValueError(
                f"lsh_bands * lsh_rows ({self.lsh_bands} * {self.lsh_rows}) must equal num_perm ({self.num_perm})"
            )
        if self.min_tokens < 1:
            raise ValueError(f"min_tokens must be >= 1, got {self.min_tokens}")

    @classmethod
    def load(cls, path: Path) -> "DecontamConfig":
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError(f"expected YAML mapping in {path}")
        allowed = {"shingle_k", "jaccard_threshold", "num_perm", "lsh_bands", "lsh_rows", "min_tokens", "seed"}
        unknown = set(raw) - allowed
        if unknown:
            raise ValueError(f"unknown keys in {path}: {sorted(unknown)}")
        return cls(**raw)


# ---------------------------------------------------------------------------
# Shingling, exact Jaccard, MinHash, and banded LSH
# ---------------------------------------------------------------------------


def _splitmix64_py(x: int) -> int:
    x = (x ^ (x >> 30)) & _MASK64
    x = (x * _SM_C1) & _MASK64
    x = (x ^ (x >> 27)) & _MASK64
    x = (x * _SM_C2) & _MASK64
    return (x ^ (x >> 31)) & _MASK64


def shingle_hashes_py(tokens: Sequence[str], k: int = 5, min_tokens: int = 5) -> tuple[int, ...]:
    """Pure-Python deterministic sorted unique 64-bit hashes of k-token shingles."""
    n = len(tokens)
    if n < min_tokens:
        return ()
    ids = [_token_hash64(tok) for tok in tokens]
    if n < k:
        h = ids[0]
        for j in range(1, n):
            h = (h * _SHINGLE_MUL + ids[j] + ((_SM_C1 * j) & _MASK64)) & _MASK64
        return (_splitmix64_py(h),)
    m = n - k + 1
    out: set[int] = set()
    for i in range(m):
        h = ids[i]
        for j in range(1, k):
            h = (h * _SHINGLE_MUL + ids[i + j] + ((_SM_C1 * j) & _MASK64)) & _MASK64
        out.add(_splitmix64_py(h))
    return tuple(sorted(out))


def shingle_hashes(tokens: Sequence[str], k: int = 5, min_tokens: int = 5) -> Any:
    """Return sorted unique 64-bit shingle hashes (numpy uint64 array if numpy available)."""
    if np is None:  # pragma: no cover
        return shingle_hashes_py(tokens, k=k, min_tokens=min_tokens)
    n = len(tokens)
    if n < min_tokens:
        return np.empty(0, dtype=np.uint64)
    ids = np.fromiter((_token_hash64(tok) for tok in tokens), dtype=np.uint64, count=n)
    with np.errstate(over="ignore"):
        mul = np.uint64(_SHINGLE_MUL)
        c1 = np.uint64(_SM_C1)
        c2 = np.uint64(_SM_C2)
        if n < k:
            h = ids[0:1].copy()
            for j in range(1, n):
                h = h * mul + ids[j : j + 1] + np.uint64((_SM_C1 * j) & _MASK64)
        else:
            m = n - k + 1
            h = ids[:m].copy()
            for j in range(1, k):
                h = h * mul + ids[j : m + j] + np.uint64((_SM_C1 * j) & _MASK64)
        h ^= h >> np.uint64(30)
        h *= c1
        h ^= h >> np.uint64(27)
        h *= c2
        h ^= h >> np.uint64(31)
    return np.unique(h)


def code_shingles(code: str, k: int = 5, min_tokens: int = 5) -> Any:
    """Normalize C/C++ code and compute sorted unique 64-bit k-shingle hashes."""
    return shingle_hashes(normalize_c_tokens(code), k=k, min_tokens=min_tokens)


def exact_jaccard(shingles_a: Any, shingles_b: Any) -> float:
    """Exact Jaccard similarity between two sorted unique shingle collections."""
    la, lb = len(shingles_a), len(shingles_b)
    if la == 0 or lb == 0:
        return 0.0
    if np is not None and isinstance(shingles_a, np.ndarray) and isinstance(shingles_b, np.ndarray):
        if la > lb:
            shingles_a, shingles_b = shingles_b, shingles_a
            la, lb = lb, la
        idx = np.searchsorted(shingles_b, shingles_a)
        valid = idx < lb
        matched = int(np.count_nonzero(shingles_b[idx[valid]] == shingles_a[valid]))
    else:
        matched = len(set(shingles_a).intersection(shingles_b))
    union = la + lb - matched
    return matched / union if union else 0.0


class MinHasher:
    """Vectorized 64-bit multiply-shift MinHash (Dietzfelbinger strongly universal family)."""

    def __init__(self, num_perm: int = 144, seed: int = 42) -> None:
        self.num_perm = num_perm
        self.seed = seed
        rng = random.Random(seed)
        a_list = [rng.getrandbits(64) | 1 for _ in range(num_perm)]
        b_list = [rng.getrandbits(64) for _ in range(num_perm)]
        self._a_py = tuple(a_list)
        self._b_py = tuple(b_list)
        if np is not None:
            self._a_np = np.array(a_list, dtype=np.uint64)[:, None]
            self._b_np = np.array(b_list, dtype=np.uint64)[:, None]
        else:  # pragma: no cover
            self._a_np = None
            self._b_np = None

    def signature_py(self, shingles: Sequence[int]) -> tuple[int, ...]:
        """Pure-Python MinHash signature (32-bit unsigned ints)."""
        if not shingles:
            return (0xFFFFFFFF,) * self.num_perm
        sig: list[int] = []
        for a, b in zip(self._a_py, self._b_py):
            m = 0xFFFFFFFF
            for h in shingles:
                v = ((a * h + b) & _MASK64) >> 32
                if v < m:
                    m = v
            sig.append(m)
        return tuple(sig)

    def signature(self, shingles: Any) -> Any:
        """Compute uint32 MinHash signature of length `num_perm`."""
        if np is None or not isinstance(shingles, np.ndarray):
            return self.signature_py(shingles)
        if shingles.size == 0:
            return np.full(self.num_perm, 0xFFFFFFFF, dtype=np.uint32)
        chunk_size = 4096
        a = self._a_np
        b = self._b_np
        shift = np.uint64(32)
        with np.errstate(over="ignore"):
            if shingles.size <= chunk_size:
                return (((a * shingles[None, :] + b) >> shift).min(axis=1)).astype(np.uint32)
            acc = np.full(self.num_perm, 0xFFFFFFFF, dtype=np.uint32)
            for start in range(0, shingles.size, chunk_size):
                chunk = shingles[start : start + chunk_size]
                part = (((a * chunk[None, :] + b) >> shift).min(axis=1)).astype(np.uint32)
                np.minimum(acc, part, out=acc)
            return acc


@dataclass(frozen=True)
class EvalRecord:
    eval_set: str
    item_id: str


@dataclass(frozen=True)
class NearDupMatch:
    eval_set: str
    item_id: str
    jaccard: float


class LSHIndex:
    """Banded MinHash LSH index with exact Jaccard verification of candidates."""

    def __init__(self, config: DecontamConfig) -> None:
        self.config = config
        self.hasher = MinHasher(num_perm=config.num_perm, seed=config.seed)
        self.buckets: list[dict[bytes, list[int]]] = [defaultdict(list) for _ in range(config.lsh_bands)]
        self.records: list[EvalRecord] = []
        self.shingles: list[Any] = []
        self._dedup_map: dict[bytes, int] = {}
        self.total_added: int = 0
        self.skipped_short: int = 0
        # numpy backend: signatures are kept and turned into sorted per-band key arrays on first query.
        # This is ~10x smaller than dicts of lists and is not copied page by page when workers fork.
        self._sigs: list[Any] = []
        self._band_keys_sorted: Any = None  # (bands, n) uint64
        self._band_order: Any = None  # (bands, n) int64
        self._flat: Any = None
        self._offsets: Any = None

    def _band_keys(self, sig: Any) -> list[bytes]:
        rows = self.config.lsh_rows
        bands = self.config.lsh_bands
        if np is not None and isinstance(sig, np.ndarray):
            raw = sig.tobytes()
            stride = rows * 4
            return [raw[i * stride : (i + 1) * stride] for i in range(bands)]
        return [
            b"".join(int(v).to_bytes(4, "little") for v in sig[i * rows : (i + 1) * rows])
            for i in range(bands)
        ]

    @staticmethod
    def _shingle_digest(shingles: Any) -> bytes:
        if np is not None and isinstance(shingles, np.ndarray):
            return hashlib.blake2b(shingles.tobytes(), digest_size=16).digest()
        raw = b"".join(int(x).to_bytes(8, "little") for x in shingles)
        return hashlib.blake2b(raw, digest_size=16).digest()

    def add_prepared(self, eval_set: str, item_id: str, shingles: Any, sig: Any) -> bool:
        """Insert a pre-shingled and pre-hashed evaluation item. Returns True if indexed as unique."""
        self.total_added += 1
        if len(shingles) == 0:
            self.skipped_short += 1
            return False
        digest = self._shingle_digest(shingles)
        if digest in self._dedup_map:
            return False
        idx = len(self.records)
        self._dedup_map[digest] = idx
        self.records.append(EvalRecord(eval_set=eval_set, item_id=item_id))
        self.shingles.append(shingles)
        if np is not None and isinstance(sig, np.ndarray):
            self._sigs.append(sig)
            self._band_keys_sorted = None
        else:
            for band_dict, key in zip(self.buckets, self._band_keys(sig)):
                band_dict[key].append(idx)
        return True

    def _band_hashes(self, sigs: Any) -> Any:
        """(n, num_perm) uint32 signatures -> (bands, n) uint64 band keys (collisions only add candidates)."""
        rows = sigs.reshape(sigs.shape[0], self.config.lsh_bands, self.config.lsh_rows).astype(np.uint64)
        with np.errstate(over="ignore"):
            h = np.full(rows.shape[:2], np.uint64(0x84222325CBF29CE4), dtype=np.uint64)
            for j in range(self.config.lsh_rows):
                h = (h ^ rows[:, :, j]) * np.uint64(_SHINGLE_MUL)
                h ^= h >> np.uint64(29)
        return h.T.copy()

    def _ensure_frozen(self) -> None:
        if np is None or not self._sigs or self._band_keys_sorted is not None:
            return
        keys = self._band_hashes(np.stack(self._sigs))
        order = np.argsort(keys, axis=1, kind="stable")
        self._band_order = order
        self._band_keys_sorted = np.take_along_axis(keys, order, axis=1)
        lengths = np.fromiter((len(sh) for sh in self.shingles), dtype=np.int64, count=len(self.shingles))
        self._offsets = np.concatenate([[0], np.cumsum(lengths)])
        self._flat = np.concatenate(self.shingles) if self.shingles else np.empty(0, dtype=np.uint64)

    def _shingles_of(self, idx: int) -> Any:
        if self._flat is not None:
            return self._flat[self._offsets[idx] : self._offsets[idx + 1]]
        return self.shingles[idx]

    def add_code(self, eval_set: str, item_id: str, code: str) -> bool:
        """Normalize, shingle, hash, and insert one evaluation code snippet."""
        shingles = code_shingles(code, k=self.config.shingle_k, min_tokens=self.config.min_tokens)
        if len(shingles) == 0:
            self.total_added += 1
            self.skipped_short += 1
            return False
        sig = self.hasher.signature(shingles)
        return self.add_prepared(eval_set, item_id, shingles, sig)

    def candidate_indices(self, sig: Any) -> set[int]:
        """Return all indexed evaluation indices colliding in at least one LSH band."""
        candidates: set[int] = set()
        if np is not None and isinstance(sig, np.ndarray) and self._sigs:
            self._ensure_frozen()
            query = self._band_hashes(sig[None, :])[:, 0]
            for band in range(self.config.lsh_bands):
                keys = self._band_keys_sorted[band]
                lo = np.searchsorted(keys, query[band], side="left")
                hi = np.searchsorted(keys, query[band], side="right")
                if hi > lo:
                    candidates.update(self._band_order[band, lo:hi].tolist())
            return candidates
        for band_dict, key in zip(self.buckets, self._band_keys(sig)):
            hit = band_dict.get(key)
            if hit:
                candidates.update(hit)
        return candidates

    def find_best_match(self, shingles: Any, sig: Any, threshold: float | None = None) -> NearDupMatch | None:
        """Probe LSH bands and verify exact Jaccard; return highest-Jaccard match >= threshold."""
        if len(shingles) == 0:
            return None
        thresh = self.config.jaccard_threshold if threshold is None else threshold
        candidates = self.candidate_indices(sig)
        if not candidates:
            return None
        la = len(shingles)
        best: NearDupMatch | None = None
        for idx in candidates:
            other = self._shingles_of(idx)
            lb = len(other)
            # Exact upper bound: J(A, B) <= min(|A|, |B|) / max(|A|, |B|).
            lo, hi = (la, lb) if la <= lb else (lb, la)
            if lo < (thresh - 1e-12) * hi:
                continue
            jaccard = exact_jaccard(shingles, other)
            if jaccard + 1e-12 < thresh:
                continue
            rec = self.records[idx]
            if best is None or jaccard > best.jaccard or (
                jaccard == best.jaccard and (rec.eval_set, rec.item_id) < (best.eval_set, best.item_id)
            ):
                best = NearDupMatch(eval_set=rec.eval_set, item_id=rec.item_id, jaccard=jaccard)
        return best

    def query_code(self, code: str, threshold: float | None = None) -> NearDupMatch | None:
        """Convenience wrapper: normalize, shingle, hash, and query a code string."""
        shingles = code_shingles(code, k=self.config.shingle_k, min_tokens=self.config.min_tokens)
        if len(shingles) == 0:
            return None
        sig = self.hasher.signature(shingles)
        return self.find_best_match(shingles, sig, threshold=threshold)

    def freeze(self) -> None:
        """Drop temporary dedup state and freeze defaultdicts into plain dicts before forking."""
        self._dedup_map.clear()
        self.buckets = [dict(band) for band in self.buckets]
        self._ensure_frozen()
        if self._flat is not None:
            self.shingles = []
            self._sigs = [None]  # keeps the numpy query path; the stacked arrays hold the data


# ---------------------------------------------------------------------------
# Evaluation-set loaders
# ---------------------------------------------------------------------------


class MissingEvalSetError(FileNotFoundError):
    """Raised when a required evaluation dataset is absent and not in --allow-missing."""

    def __init__(self, eval_set: str, detail: str) -> None:
        self.eval_set = eval_set
        self.detail = detail
        super().__init__(f"missing evaluation set {eval_set!r}: {detail}")


def _read_jsonl_rows(path: Path) -> Iterator[dict[str, Any]]:
    with path.open(encoding="utf-8", errors="replace") as handle:
        for line in handle:
            line = line.strip()
            if line:
                yield json.loads(line)


def _read_delimited_code_rows(path: Path, eval_set: str, split: str) -> Iterator[tuple[str, str, str]]:
    with path.open(encoding="utf-8", errors="replace", newline="") as handle:
        first_line = handle.readline()
        if not first_line:
            return
        handle.seek(0)
        delimiter = "\t" if "\t" in first_line else ","
        reader = csv.DictReader(handle, delimiter=delimiter)
        if not reader.fieldnames:
            return
        code_col = next((c for c in ("code", "func", "function") if c in reader.fieldnames), None)
        if code_col is None:
            raise ValueError(f"{path}: no code/func column in header {reader.fieldnames}")
        id_col = next((c for c in ("idx", "id", "index") if c in reader.fieldnames), None)
        for i, row in enumerate(reader):
            code = row.get(code_col) or ""
            if not code.strip():
                continue
            row_id = row[id_col] if id_col and row.get(id_col) not in (None, "") else str(i)
            yield (eval_set, f"{split}:{row_id}", code)


def load_poj104(traced_dir: Path) -> Iterator[tuple[str, str, str]]:
    """Load POJ-104 clone retrieval splits from `<traced_dir>/clone/{train,valid,test}.jsonl`."""
    clone_dir = traced_dir / "clone"
    test_path = clone_dir / "test.jsonl"
    if not test_path.is_file():
        raise MissingEvalSetError("poj104", f"expected {test_path}")
    for split in ("train", "valid", "test"):
        path = clone_dir / f"{split}.jsonl"
        if not path.is_file():
            continue
        for i, row in enumerate(_read_jsonl_rows(path)):
            code = row.get("code") or ""
            if code.strip():
                item_id = f"{split}:{row.get('index', i)}"
                yield ("poj104", item_id, code)


def _load_traced_vul(traced_dir: Path, subdir: str, eval_set: str) -> Iterator[tuple[str, str, str]]:
    vul_dir = traced_dir / "vul_detect" / subdir
    test_path = vul_dir / "test_func.csv"
    if not test_path.is_file():
        raise MissingEvalSetError(eval_set, f"expected {test_path}")
    for split in ("train", "valid", "test"):
        path = vul_dir / f"{split}_func.csv"
        if path.is_file():
            yield from _read_delimited_code_rows(path, eval_set, split)


def load_devign(traced_dir: Path) -> Iterator[tuple[str, str, str]]:
    """Load Devign (CodeXGLUE) functions from `<traced_dir>/vul_detect/CodeXGLUE/*_func.csv`."""
    yield from _load_traced_vul(traced_dir, "CodeXGLUE", "devign")


def load_reveal(traced_dir: Path) -> Iterator[tuple[str, str, str]]:
    """Load ReVeal functions from `<traced_dir>/vul_detect/ReVEAL/*_func.csv`."""
    yield from _load_traced_vul(traced_dir, "ReVEAL", "reveal")


def load_d2a(traced_dir: Path) -> Iterator[tuple[str, str, str]]:
    """Load D2A functions from `<traced_dir>/vul_detect/D2A/*_func.csv`."""
    yield from _load_traced_vul(traced_dir, "D2A", "d2a")


def _extract_traced_exec_files(exec_path: Path) -> tuple[list[tuple[str, Path]], list[Path]]:
    """Return ([(split, jsonl_path), ...], [problem_list_path, ...]) for TRACED exec eval splits."""
    if not exec_path.exists():
        raise MissingEvalSetError("traced_exec", f"expected TRACED execution-estimation split at {exec_path}")
    if exec_path.is_file():
        if exec_path.suffix == ".txt":
            return [], [exec_path]
        return [(exec_path.stem, exec_path)], []
    jsonl_files: list[tuple[str, Path]] = []
    for split in ("test", "valid", "eval"):
        candidate = exec_path / f"{split}.jsonl"
        if candidate.is_file():
            jsonl_files.append((split, candidate))
    prob_files = [
        exec_path / name
        for name in ("test_problems.txt", "valid_problems.txt", "eval_problems.txt")
        if (exec_path / name).is_file()
    ]
    if not jsonl_files and not prob_files:
        raise MissingEvalSetError(
            "traced_exec",
            f"no test/valid/eval .jsonl or *_problems.txt found in {exec_path}",
        )
    return jsonl_files, prob_files


def _traced_row_problem_id(row: dict[str, Any]) -> str | None:
    pid = row.get("problem_id")
    if isinstance(pid, str) and pid.strip():
        return pid.strip()
    filepath = row.get("filepath") or row.get("path") or ""
    if isinstance(filepath, str):
        match = _CODENET_PID_RE.search(filepath)
        if match:
            return match.group(1)
    return None


def load_traced_exec(exec_path: Path) -> Iterator[tuple[str, str, str]]:
    """Load TRACED's CodeNet execution-estimation evaluation split (test/valid/eval)."""
    jsonl_files, _ = _extract_traced_exec_files(exec_path)
    for split, path in jsonl_files:
        for i, row in enumerate(_read_jsonl_rows(path)):
            code = row.get("src") or row.get("code") or ""
            if not code and isinstance(row.get("src_lines"), list):
                code = "\n".join(str(line) for line in row["src_lines"])
            if not code.strip():
                continue
            pid = _traced_row_problem_id(row)
            sub_id = row.get("submission_id") or row.get("id") or row.get("filepath") or str(i)
            item_id = f"{split}:{pid}:{sub_id}" if pid else f"{split}:{sub_id}"
            yield ("traced_exec", item_id, code)


def load_traced_exec_problem_ids(exec_path: Path) -> set[str]:
    """Extract CodeNet problem IDs directly listed in TRACED's execution-estimation eval split."""
    jsonl_files, prob_files = _extract_traced_exec_files(exec_path)
    problems: set[str] = set()
    for prob_file in prob_files:
        for line in prob_file.read_text(encoding="utf-8").splitlines():
            token = line.partition("#")[0].strip()
            if token:
                problems.add(token)
    for _, path in jsonl_files:
        for row in _read_jsonl_rows(path):
            pid = _traced_row_problem_id(row)
            if pid:
                problems.add(pid)
    return problems


def _primevul_split_files(primevul_dir: Path) -> list[tuple[str, Path]]:
    test_path = primevul_dir / "primevul_test.jsonl"
    if not test_path.is_file():
        raise MissingEvalSetError("primevul", f"expected {test_path}")
    splits: list[tuple[str, Path]] = []
    for split in ("train", "train_paired", "valid", "valid_paired", "test", "test_paired"):
        path = primevul_dir / f"primevul_{split}.jsonl"
        if path.is_file():
            splits.append((split, path))
    return splits


def load_primevul(primevul_dir: Path) -> Iterator[tuple[str, str, str]]:
    """Load PrimeVul functions from `primevul_*.jsonl` under `primevul_dir`."""
    for split, path in _primevul_split_files(primevul_dir):
        for i, row in enumerate(_read_jsonl_rows(path)):
            code = row.get("func") or row.get("code") or row.get("function") or ""
            if code.strip():
                row_id = row.get("idx", row.get("id", i))
                yield ("primevul", f"{split}:{row_id}", code)


def load_primevul_projects(primevul_dir: Path) -> set[str]:
    """Collect unique `project` metadata values from PrimeVul JSONL files."""
    projects: set[str] = set()
    for _, path in _primevul_split_files(primevul_dir):
        for row in _read_jsonl_rows(path):
            proj = row.get("project")
            if isinstance(proj, str) and proj.strip():
                projects.add(proj.strip())
    return projects


def _strip_prompt_code(prompt: str) -> str:
    """Extract C code from fenced block in a static-facts prompt, removing line-number prefixes."""
    blocks = _FENCED_CODE_RE.findall(prompt)
    if not blocks:
        return ""
    cleaned = [_LINE_PREFIX_RE.sub("", block) for block in blocks]
    return "\n\n".join(cleaned)


def _resolve_target_sources(
    target_names: set[str],
    targets_dir: Path | None,
    oscs_dir: Path | None,
) -> list[Path]:
    """Resolve source file paths declared in target YAML specs for the named targets."""
    if not targets_dir or not targets_dir.is_dir():
        return []
    oscs_value = str(oscs_dir) if oscs_dir else os.environ.get("OSCS", "")
    resolved: list[Path] = []
    seen: set[Path] = set()
    for spec_path in sorted(targets_dir.rglob("*.yaml")):
        raw = yaml.safe_load(spec_path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            continue
        name = raw.get("name")
        if name not in target_names:
            continue
        for src in raw.get("sources", []):
            if not isinstance(src, str) or src.startswith("$(FRAMAC_SHARE)"):
                continue
            if "${OSCS}" in src or "$OSCS" in src:
                if not oscs_value:
                    continue
                src = src.replace("${OSCS}", oscs_value).replace("$OSCS", oscs_value)
            if "$" in src:
                continue
            candidate = (spec_path.parent / src).resolve()
            if candidate.is_file() and candidate not in seen:
                seen.add(candidate)
                resolved.append(candidate)
    return resolved


def load_static_facts(
    eval_jsonl: Path,
    targets_dir: Path | None = None,
    repo_root: Path | None = None,
    oscs_dir: Path | None = None,
) -> Iterator[tuple[str, str, str]]:
    """Load held-out static-facts snippets from `tasks/eval.jsonl` and its target C sources."""
    if not eval_jsonl.is_file():
        raise MissingEvalSetError("static_facts", f"expected {eval_jsonl}")
    root = repo_root or eval_jsonl.resolve().parent.parent
    targets_root = targets_dir if targets_dir is not None else (root / "targets")
    seen_snippets: set[tuple[str, str]] = set()
    target_names: set[str] = set()
    file_refs: list[str] = []

    for i, row in enumerate(_read_jsonl_rows(eval_jsonl)):
        target = str(row.get("target", ""))
        if target:
            target_names.add(target)
        file_ref = row.get("file")
        if isinstance(file_ref, str) and file_ref:
            file_refs.append(file_ref)
        prompt = row.get("prompt") or ""
        code = _strip_prompt_code(prompt)
        if code.strip():
            key = (target, code)
            if key not in seen_snippets:
                seen_snippets.add(key)
                item_id = f"task:{row.get('id', i)}"
                yield ("static_facts", item_id, code)

    seen_files: set[Path] = set()
    for ref in file_refs:
        candidate = Path(ref)
        if not candidate.is_absolute():
            candidate = (root / ref).resolve()
        if candidate.is_file() and candidate not in seen_files:
            seen_files.add(candidate)
            yield ("static_facts", f"source:{ref}", candidate.read_text(encoding="utf-8", errors="replace"))

    for src_path in _resolve_target_sources(target_names, targets_root, oscs_dir):
        if src_path not in seen_files:
            seen_files.add(src_path)
            try:
                label = str(src_path.relative_to(root))
            except ValueError:
                label = str(src_path)
            yield ("static_facts", f"source:{label}", src_path.read_text(encoding="utf-8", errors="replace"))


def load_cruxeval_x_cpp(cpp_path: Path) -> Iterator[tuple[str, str, str]]:
    """Load the C++ split of CRUXEval-X (`datasets/cruxeval-x/cpp.json`)."""
    if cpp_path.is_dir():
        nested = cpp_path / "cruxeval-x" / "cpp.json"
        direct = cpp_path / "cpp.json"
        cpp_file = nested if nested.is_file() else direct
    else:
        cpp_file = cpp_path
    if not cpp_file.is_file():
        raise MissingEvalSetError("cruxeval_x_cpp", f"expected {cpp_file}")
    rows = json.loads(cpp_file.read_text(encoding="utf-8"))
    if not isinstance(rows, list):
        raise ValueError(f"expected JSON list in {cpp_file}")
    for i, row in enumerate(rows):
        if not isinstance(row, dict):
            continue
        code = row.get("code") or ""
        if code.strip():
            yield ("cruxeval_x_cpp", str(row.get("id", i)), code)
    # Also include few-shot C++ examples if the standard cruxeval-x dataset tree is present.
    examples_file = cpp_file.parent.parent / "examples" / "cpp.json"
    if cpp_file.parent.name == "cruxeval-x" and examples_file.is_file():
        ex_rows = json.loads(examples_file.read_text(encoding="utf-8"))
        if isinstance(ex_rows, list):
            for i, row in enumerate(ex_rows):
                if isinstance(row, dict) and (row.get("code") or "").strip():
                    yield ("cruxeval_x_cpp", f"example:{row.get('id', i)}", row["code"])


@dataclass
class EvalPaths:
    traced_dir: Path
    traced_exec_dir: Path
    primevul_dir: Path
    static_facts_eval: Path
    cruxeval_x_cpp: Path
    targets_dir: Path | None = None
    repo_root: Path | None = None
    oscs_dir: Path | None = None


@dataclass
class EvalCorpus:
    items: list[tuple[str, str, str]] = field(default_factory=list)
    counts: dict[str, int] = field(default_factory=dict)
    source_files: dict[str, list[Path]] = field(default_factory=dict)
    missing_allowed: dict[str, str] = field(default_factory=dict)
    direct_problem_ids: dict[str, tuple[str, str]] = field(default_factory=dict)
    dynamic_projects: dict[str, set[str]] = field(default_factory=dict)


def _eval_source_files(name: str, paths: EvalPaths) -> list[Path]:
    """Return existing input files for an evaluation set (used for SHA-256 audit logging)."""
    if name == "poj104":
        return [p for s in ("train", "valid", "test") if (p := paths.traced_dir / "clone" / f"{s}.jsonl").is_file()]
    if name in ("devign", "reveal", "d2a"):
        sub = {"devign": "CodeXGLUE", "reveal": "ReVEAL", "d2a": "D2A"}[name]
        return [
            p
            for s in ("train", "valid", "test")
            if (p := paths.traced_dir / "vul_detect" / sub / f"{s}_func.csv").is_file()
        ]
    if name == "traced_exec":
        jsonl_files, prob_files = _extract_traced_exec_files(paths.traced_exec_dir)
        return [p for _, p in jsonl_files] + prob_files
    if name == "primevul":
        return [p for _, p in _primevul_split_files(paths.primevul_dir)]
    if name == "static_facts":
        if not paths.static_facts_eval.is_file():
            return []
        root = paths.repo_root or paths.static_facts_eval.resolve().parent.parent
        targets_root = paths.targets_dir if paths.targets_dir is not None else (root / "targets")
        files: list[Path] = [paths.static_facts_eval]
        seen: set[Path] = {paths.static_facts_eval.resolve()}
        target_names: set[str] = set()
        for row in _read_jsonl_rows(paths.static_facts_eval):
            target = str(row.get("target", ""))
            if target:
                target_names.add(target)
            ref = row.get("file")
            if isinstance(ref, str) and ref:
                cand = Path(ref) if Path(ref).is_absolute() else (root / ref).resolve()
                if cand.is_file() and cand.resolve() not in seen:
                    seen.add(cand.resolve())
                    files.append(cand)
        for src in _resolve_target_sources(target_names, targets_root, paths.oscs_dir):
            if src.resolve() not in seen:
                seen.add(src.resolve())
                files.append(src)
        return files
    if name == "cruxeval_x_cpp":
        p = paths.cruxeval_x_cpp
        if p.is_dir():
            p = p / "cruxeval-x" / "cpp.json" if (p / "cruxeval-x" / "cpp.json").is_file() else p / "cpp.json"
        files = [p] if p.is_file() else []
        ex = p.parent.parent / "examples" / "cpp.json"
        if p.parent.name == "cruxeval-x" and ex.is_file():
            files.append(ex)
        return files
    return []


def load_all_eval_sets(paths: EvalPaths, allow_missing: Iterable[str] = ()) -> EvalCorpus:
    """Load every evaluation set; raise MissingEvalSetError if any non-allowed set is missing."""
    allowed = set(allow_missing)
    unknown = allowed - set(EVAL_SET_NAMES)
    if unknown:
        raise ValueError(f"unknown eval set(s) in allow_missing: {sorted(unknown)}; valid: {list(EVAL_SET_NAMES)}")

    loaders: dict[str, Any] = {
        "poj104": lambda: load_poj104(paths.traced_dir),
        "devign": lambda: load_devign(paths.traced_dir),
        "reveal": lambda: load_reveal(paths.traced_dir),
        "d2a": lambda: load_d2a(paths.traced_dir),
        "traced_exec": lambda: load_traced_exec(paths.traced_exec_dir),
        "primevul": lambda: load_primevul(paths.primevul_dir),
        "static_facts": lambda: load_static_facts(
            paths.static_facts_eval,
            targets_dir=paths.targets_dir,
            repo_root=paths.repo_root,
            oscs_dir=paths.oscs_dir,
        ),
        "cruxeval_x_cpp": lambda: load_cruxeval_x_cpp(paths.cruxeval_x_cpp),
    }

    corpus = EvalCorpus()
    missing_errors: list[MissingEvalSetError] = []

    for name in EVAL_SET_NAMES:
        try:
            loaded = list(loaders[name]())
            corpus.source_files[name] = _eval_source_files(name, paths)
            corpus.counts[name] = len(loaded)
            corpus.items.extend(loaded)
            if name == "traced_exec":
                for pid in sorted(load_traced_exec_problem_ids(paths.traced_exec_dir)):
                    corpus.direct_problem_ids.setdefault(pid, ("traced_exec", f"eval_problem:{pid}"))
            elif name == "primevul":
                for proj in load_primevul_projects(paths.primevul_dir):
                    corpus.dynamic_projects.setdefault(proj, set()).add("primevul")
        except MissingEvalSetError as exc:
            if name in allowed:
                corpus.missing_allowed[name] = exc.detail
                corpus.counts[name] = 0
                corpus.source_files[name] = []
            else:
                missing_errors.append(exc)

    if missing_errors:
        joined = "; ".join(f"{e.eval_set} ({e.detail})" for e in missing_errors)
        raise MissingEvalSetError(
            ",".join(e.eval_set for e in missing_errors),
            f"{joined}. Pass --allow-missing <name> to record an explicit gap.",
        )

    return corpus


# ---------------------------------------------------------------------------
# Problem- and project-level exclusions
# ---------------------------------------------------------------------------


def load_identical_problem_clusters(path: Path) -> dict[str, set[str]]:
    """Parse `$CODENET/derived/duplicates/identical_problem_clusters` into equivalence classes.

    Each non-empty, non-comment line lists identical problem IDs separated by commas (or
    whitespace). Transitive overlaps across lines are merged via union-find.
    """
    if not path.is_file():
        raise FileNotFoundError(f"identical_problem_clusters file not found: {path}")

    parent: dict[str, str] = {}

    def find(x: str) -> str:
        while parent.get(x, x) != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: str, b: str) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            if ra < rb:
                parent[rb] = ra
            else:
                parent[ra] = rb

    for line in path.read_text(encoding="utf-8").splitlines():
        cleaned = line.partition("#")[0].strip()
        if not cleaned:
            continue
        parts = [p.strip() for p in cleaned.split(",")] if "," in cleaned else cleaned.split()
        members = [p for p in parts if p]
        if len(members) < 2:
            if members:
                parent.setdefault(members[0], members[0])
            continue
        first = members[0]
        parent.setdefault(first, first)
        for member in members[1:]:
            parent.setdefault(member, member)
            union(first, member)

    groups: dict[str, set[str]] = defaultdict(set)
    for pid in parent:
        groups[find(pid)].add(pid)
    return {pid: set(members) for members in groups.values() for pid in members}


@dataclass(frozen=True)
class ProblemExclusion:
    problem_id: str
    eval_set: str
    matched_item_id: str
    twin_of: str | None = None


def expand_excluded_problems(
    seeds: dict[str, tuple[str, str]],
    clusters: dict[str, set[str]],
) -> dict[str, ProblemExclusion]:
    """Expand seed excluded problem IDs with their identical_problem_clusters twins."""
    excluded: dict[str, ProblemExclusion] = {}
    for pid in sorted(seeds):
        eval_set, matched_item_id = seeds[pid]
        excluded[pid] = ProblemExclusion(
            problem_id=pid,
            eval_set=eval_set,
            matched_item_id=matched_item_id,
            twin_of=None,
        )
    for pid in sorted(seeds):
        eval_set, matched_item_id = seeds[pid]
        for twin in sorted(clusters.get(pid, ())):
            if twin not in excluded:
                excluded[twin] = ProblemExclusion(
                    problem_id=twin,
                    eval_set=eval_set,
                    matched_item_id=f"twin_of:{pid} ({matched_item_id})",
                    twin_of=pid,
                )
    return excluded


@dataclass
class ProjectRule:
    name: str
    eval_sets: tuple[str, ...]
    source: str


class ProjectExcluder:
    """Matches manifest items against excluded evaluation projects (metadata and paths)."""

    def __init__(self, rules: Iterable[tuple[str, ProjectRule]] = ()) -> None:
        self._lookup: dict[str, ProjectRule] = {}
        for key, rule in rules:
            self._lookup[key.lower()] = rule
        self.static_project_count: int = 0
        self.dynamic_project_count: int = 0

    @classmethod
    def load(cls, path: Path) -> "ProjectExcluder":
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict) or not isinstance(raw.get("projects"), list):
            raise ValueError(f"expected mapping with 'projects' list in {path}")
        excluder = cls()
        for entry in raw["projects"]:
            if not isinstance(entry, dict) or not entry.get("name"):
                raise ValueError(f"invalid project entry in {path}: {entry!r}")
            name = str(entry["name"]).strip()
            eval_sets = tuple(str(e) for e in entry.get("eval_sets", ()))
            source = str(entry.get("source", ""))
            rule = ProjectRule(name=name, eval_sets=eval_sets, source=source)
            excluder._register(name, rule)
            for alias in entry.get("aliases", ()):
                excluder._register(str(alias).strip(), rule)
            excluder.static_project_count += 1
        return excluder

    def _register(self, key: str, rule: ProjectRule) -> None:
        norm = key.lower()
        if not norm:
            return
        existing = self._lookup.get(norm)
        if existing is None:
            self._lookup[norm] = rule
        else:
            merged_sets = tuple(sorted(set(existing.eval_sets) | set(rule.eval_sets)))
            self._lookup[norm] = ProjectRule(name=existing.name, eval_sets=merged_sets, source=existing.source)

    def add_dynamic_projects(self, projects: dict[str, set[str]]) -> int:
        added = 0
        for proj, eval_sets in sorted(projects.items()):
            norm = proj.strip().lower()
            if not norm:
                continue
            parts = [norm]
            if "/" in norm:
                parts.append(norm.rsplit("/", 1)[-1])
            rule = ProjectRule(
                name=proj.strip(),
                eval_sets=tuple(sorted(eval_sets)),
                source="dynamic metadata from loaded evaluation set",
            )
            before = len(self._lookup)
            for part in parts:
                self._register(part, rule)
            if len(self._lookup) > before:
                added += 1
        self.dynamic_project_count += added
        return added

    def _match_token(self, token: str) -> ProjectRule | None:
        t = token.lower().strip()
        if not t:
            return None
        if t in self._lookup:
            return self._lookup[t]
        # Strip common file extension (e.g. `2048.c`, `semver.h`).
        stem, dot, _ = t.rpartition(".")
        if dot and stem in self._lookup:
            return self._lookup[stem]
        # Double-underscore target prefix (e.g. `semver__semver`).
        if "__" in t:
            prefix = t.split("__", 1)[0]
            if prefix in self._lookup:
                return self._lookup[prefix]
        # Versioned directory / archive name (e.g. `ffmpeg-6.1`, `openssl_3.0.1`, `qemu-v8.2`).
        m = re.match(r"^([a-z0-9][a-z0-9._+-]*?)[-_](?:v?\d.*)$", t)
        if m and m.group(1) in self._lookup:
            return self._lookup[m.group(1)]
        return None

    def match_item(self, item: dict[str, Any], source_root: Path | None = None) -> ProjectRule | None:
        """Return matching ProjectRule if the manifest item belongs to an excluded project."""
        for field_name in ("project", "repo", "source_project"):
            val = item.get(field_name)
            if isinstance(val, str) and val.strip():
                norm = val.strip().replace("\\", "/")
                rule = self._match_token(norm)
                if rule:
                    return rule
                for seg in norm.split("/"):
                    rule = self._match_token(seg)
                    if rule:
                        return rule
        raw_path = item.get("path")
        if isinstance(raw_path, str) and raw_path.strip():
            path_str = raw_path.replace("\\", "/")
            if source_root is not None:
                p = Path(raw_path)
                if p.is_absolute():
                    try:
                        path_str = p.resolve().relative_to(source_root.resolve()).as_posix()
                    except ValueError:
                        pass
            # Only the top-level directory names the project: deeper segments (src/, net/, kernel/) are
            # generic directory names that are also PrimeVul project names and would remove unrelated files.
            normalized = posixpath.normpath(path_str)
            segments = [seg for seg in normalized.split("/") if seg and seg not in (".", "..")]
            if len(segments) > 1:
                return self._match_token(segments[0])
        return None


# ---------------------------------------------------------------------------
# Audit hashing and log formatting
# ---------------------------------------------------------------------------


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def format_decontamination_log(
    *,
    manifest_path: Path,
    out_dir: Path,
    config_path: Path,
    config: DecontamConfig,
    excluded_projects_path: Path,
    excluder: ProjectExcluder,
    clusters_path: Path | None,
    cluster_count: int,
    eval_corpus: EvalCorpus,
    index_unique_eval: int,
    index_skipped_short: int,
    total_manifest: int,
    kept_count: int,
    removed_records: Sequence[dict[str, Any]],
    seed_problem_count: int,
    total_excluded_problems: int,
    workers: int,
    elapsed_seconds: float,
    input_hashes: Sequence[tuple[str, str]],
    output_hashes: Sequence[tuple[str, str]],
) -> str:
    """Format a human-readable decontamination audit log (docs/cluster.md section 4)."""
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    reason_counts: dict[str, int] = {"project": 0, "problem": 0, "near_dup": 0}
    eval_set_counts: dict[str, int] = defaultdict(int)
    reason_eval_counts: dict[tuple[str, str], int] = defaultdict(int)
    for rec in removed_records:
        reason = str(rec["reason"])
        reason_counts[reason] = reason_counts.get(reason, 0) + 1
        eset = str(rec["matched_eval_set"])
        eval_set_counts[eset] += 1
        reason_eval_counts[(reason, eset)] += 1

    lines: list[str] = [
        "# Fixpoint Phase 2 Decontamination Log",
        f"timestamp_utc: {now}",
        f"manifest: {manifest_path}",
        f"output_dir: {out_dir}",
        f"elapsed_seconds: {elapsed_seconds:.2f}",
        "",
        "## Settings",
        f"config_file: {config_path}",
        "normalization: C/C++ token stream (strip comments/whitespace; ID/NUM/STR/CHAR placeholders; keep keywords/ops)",
        f"shingle_k: {config.shingle_k}",
        f"jaccard_threshold: {config.jaccard_threshold}",
        f"num_perm: {config.num_perm}",
        f"lsh_bands: {config.lsh_bands}",
        f"lsh_rows: {config.lsh_rows}",
        f"min_tokens: {config.min_tokens}",
        f"seed: {config.seed}",
        f"workers: {workers}",
        f"backend: {'numpy' if np is not None else 'stdlib'}",
        "",
        "## Evaluation Sets",
        f"indexed_unique_eval_shingle_sets: {index_unique_eval}",
        f"skipped_short_eval_items: {index_skipped_short}",
    ]
    for name in EVAL_SET_NAMES:
        if name in eval_corpus.missing_allowed:
            lines.append(f"  - {name}: MISSING (allowed) [{eval_corpus.missing_allowed[name]}]")
        else:
            lines.append(
                f"  - {name}: loaded ({eval_corpus.counts.get(name, 0)} items, "
                f"{len(eval_corpus.source_files.get(name, []))} files)"
            )
    if eval_corpus.missing_allowed:
        lines.append(f"allowed_missing_eval_sets: {', '.join(sorted(eval_corpus.missing_allowed))}")
    else:
        lines.append("allowed_missing_eval_sets: none")

    lines.extend(
        [
            "",
            "## Problem and Project Exclusions",
            f"excluded_projects_config: {excluded_projects_path} ({excluder.static_project_count} configured, "
            f"{excluder.dynamic_project_count} dynamic from eval metadata)",
            f"identical_problem_clusters: {clusters_path if clusters_path else 'not provided'} "
            f"({cluster_count} clustered problem IDs)",
            f"seed_excluded_problems: {seed_problem_count}",
            f"total_excluded_problems_with_twins: {total_excluded_problems}",
            "",
            "## Removal Summary",
            f"total_manifest_items: {total_manifest}",
            f"kept_items: {kept_count}",
            f"removed_items: {len(removed_records)}",
            "counts_by_reason:",
            f"  - project: {reason_counts['project']}",
            f"  - problem: {reason_counts['problem']}",
            f"  - near_dup: {reason_counts['near_dup']}",
            "counts_by_eval_set:",
        ]
    )
    if eval_set_counts:
        for eset in sorted(eval_set_counts):
            lines.append(f"  - {eset}: {eval_set_counts[eset]}")
    else:
        lines.append("  - none: 0")

    lines.append("counts_by_reason_and_eval_set:")
    if reason_eval_counts:
        for (reason, eset) in sorted(reason_eval_counts):
            lines.append(f"  - {reason} / {eset}: {reason_eval_counts[(reason, eset)]}")
    else:
        lines.append("  - none: 0")

    lines.extend(["", "## Input SHA-256 Hashes"])
    for digest, label in input_hashes:
        lines.append(f"{digest}  {label}")

    lines.extend(["", "## Output SHA-256 Hashes"])
    for digest, label in output_hashes:
        lines.append(f"{digest}  {label}")

    return "\n".join(lines) + "\n"
