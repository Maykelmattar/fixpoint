"""Score a model's reply to a task against the analyzer's answer, in [0, 1].

The reply's final answer is the content of its last <answer></answer> tags or, failing that,
of its last \\boxed{...} (the habit of math-tuned models such as Qwen3), so scores measure the
answer rather than the format; the taskset's `answered` metric tracks tag use separately.
    range   [min, max]          intersection over union of the integer ranges
    pair    true, false         fraction of the two booleans that match
    yes_no  yes | no            1 if it matches
    names   a, b, c | none      F1 between the name sets
    count   n                   1 if equal, else 1 - |n - expected| / max(n, expected)
"""

import re

ANSWER = re.compile(r"<answer>(.*?)</answer>", re.DOTALL | re.IGNORECASE)
INTEGER = re.compile(r"-?\d+")
IDENTIFIER = re.compile(r"[A-Za-z_]\w*")
LATEX_TEXT = re.compile(r"\\(?:text|texttt|mathrm)\{([^{}]*)\}")


def tagged_answer(reply: str) -> str | None:
    matches = ANSWER.findall(reply or "")
    return matches[-1].strip() if matches else None


def boxed_answer(reply: str) -> str | None:
    """Content of the last \\boxed{...}, braces balanced, \\text{...} unwrapped."""
    start = (reply or "").rfind("\\boxed{")
    if start < 0:
        return None
    depth, i = 0, start + len("\\boxed")
    for j in range(i, len(reply)):
        depth += {"{": 1, "}": -1}.get(reply[j], 0)
        if depth == 0:
            return LATEX_TEXT.sub(r"\1", reply[i + 1 : j]).replace("\\_", "_").strip()
    return None


def final_answer(reply: str) -> str | None:
    answer = tagged_answer(reply)
    return answer if answer is not None else boxed_answer(reply)


def score_range(answer: str, expected: list[int]) -> float:
    numbers = [int(n) for n in INTEGER.findall(answer)]
    if len(numbers) != 2 or numbers[0] > numbers[1]:
        return 0.0
    (low, high), (exp_low, exp_high) = numbers, expected
    overlap = max(0, min(high, exp_high) - max(low, exp_low) + 1)
    union = (high - low + 1) + (exp_high - exp_low + 1) - overlap
    return overlap / union


def boolean(word: str) -> bool | None:
    word = word.strip().strip(".`'\"").lower()
    return {"true": True, "yes": True, "false": False, "no": False}.get(word)


def score_pair(answer: str, expected: list[bool]) -> float:
    values = [boolean(part) for part in answer.split(",")]
    if len(values) != 2 or None in values:
        return 0.0
    return sum(v == e for v, e in zip(values, expected)) / 2


def score_names(answer: str, expected: list[str]) -> float:
    given = set() if answer.strip().lower() in ("none", "") else set(IDENTIFIER.findall(answer))
    wanted = set(expected)
    if not given and not wanted:
        return 1.0
    hits = len(given & wanted)
    if not hits:
        return 0.0
    precision, recall = hits / len(given), hits / len(wanted)
    return 2 * precision * recall / (precision + recall)


def score_count(answer: str, expected: int) -> float:
    numbers = [int(n) for n in INTEGER.findall(answer)]
    if len(numbers) != 1 or numbers[0] < 0:
        return 0.0
    return max(0.0, 1 - abs(numbers[0] - expected) / max(numbers[0], expected, 1))


def score(task: dict, reply: str) -> float:
    answer = final_answer(reply)
    if answer is None:
        return 0.0
    expected, kind = task["answer"], task["format"]
    if kind == "range":
        return score_range(answer, expected)
    if kind == "pair":
        return score_pair(answer, expected)
    if kind == "yes_no":
        return float(boolean(answer) == expected)
    if kind == "names":
        return score_names(answer, expected)
    if kind == "count":
        return score_count(answer, expected)
    raise ValueError(f"unknown answer format {kind!r}")


def gold_reply(task: dict) -> str:
    """A reply carrying the expected answer, for checking tasks end to end."""
    expected, kind = task["answer"], task["format"]
    text = {
        "range": lambda: f"[{expected[0]}, {expected[1]}]",
        "pair": lambda: ", ".join(str(v).lower() for v in expected),
        "yes_no": lambda: "yes" if expected else "no",
        "names": lambda: ", ".join(expected) or "none",
        "count": lambda: str(expected),
    }[kind]()
    return f"<answer>{text}</answer>"


# Parsing analyzer output into the variable names answers are compared on.

def _strip_lvalue(text: str) -> str | None:
    match = IDENTIFIER.match(text.strip().lstrip("&*("))
    return match.group(0) if match else None


def dependency_names(dependencies: str) -> set[str] | None:
    """Variables `\\result` depends on in From's output, or None when the function returns nothing."""
    text = " ".join(dependencies.split())
    match = re.search(r"\\result FROM (.*?)(?= \S+ FROM |$)", text)
    if not match:
        return None
    deps = match.group(1).replace("(and SELF)", "")
    names = {_strip_lvalue(part) for part in deps.split(";")}
    return {name for name in names if name and name not in ("nothing",)}


def base_names(targets: str) -> set[str]:
    """Variables in an Eva location such as `{{ board -> [0..120],0%8 ; &x }} (size:<8>)`."""
    body = targets.split("}}")[0].lstrip("{ ")
    parts, depth, current = [], 0, ""
    for char in body:
        depth += {"{": 1, "}": -1, "[": 1, "]": -1}.get(char, 0)
        if char == ";" and depth == 0:
            parts.append(current)
            current = ""
        else:
            current += char
    parts.append(current)
    names = {_strip_lvalue(part.split("->")[0]) for part in parts}
    return {name for name in names if name and name != "NULL"}
