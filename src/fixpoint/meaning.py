"""Why each task is worth asking.

A task stays only if it has a reason to be there:

- it is well posed: the prompt shows the function it asks about, it has a real answer (a loop whose only bound is the
  counter's type has none), and no other question with the same text has a different answer;
- its answer takes semantic reasoning, not reading one line of syntax: "can the first lines of `main` run", "the
  value of `x` just after `x = 0;`", "the iterations of `for (i = 0; i < 10; i++)`", "the targets of `a[i]` for
  a local array `a`", "what `main` returning 0 depends on" are dropped;
- it says something no other kept question says: one reachability question per block (every line of a block runs
  if any does, up to an exit inside it) and per called function, one copy of repeated questions.

The rules read only the task (the code it shows and its question), never its answer, except the well-posedness of
loop bounds, so a model cannot learn the selection from the answers. `reason(task)` gives the reason as text, or None;
`select(tasks)` applies every rule and reports what it dropped and why.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass, field
from functools import cached_property

SIGNATURE = re.compile(r"([A-Za-z_]\w*)\s*\((?:[^()]|\([^()]*\))*\)\s*$")
LINE = re.compile(r"^\s*(\d+) \| ?(.*)$")
IDENT = re.compile(r"[A-Za-z_]\w*")
KEYWORDS = frozenset(
    "auto break case char const continue default do double else enum extern float for goto if inline int long "
    "register restrict return short signed sizeof static struct switch typedef union unsigned void volatile while "
    "_Bool bool true false NULL".split())
LABEL = re.compile(r"^\s*(?:case\b|default\s*:|[A-Za-z_]\w*\s*:(?!:))")
TYPES = ("int char short long float double signed unsigned bool _Bool void size_t const static register volatile "
         "extern struct union enum").split()
CONTROL = re.compile(r"^\s*(?:\}\s*)?(if|else|for|while|do|switch)\b")
# Statements after which the rest of the function may not run; `break` and `continue` only leave the enclosing block.
LEAVE = r"\b(?:return|goto|exit|_Exit|abort|longjmp|assert)\b|\bwhile\s*\(\s*(?:1|true)\s*\)|\bfor\s*\(\s*;\s*;\s*\)"
EXIT = {False: re.compile(LEAVE), True: re.compile(LEAVE + r"|\b(?:break|continue)\b")}
LITERAL = r"[-+]?\s*(?:0[xX][0-9a-fA-F]+|\d+(?:\.\d*)?(?:[eE][-+]?\d+)?|''|\"\")[uUlLfF]*"
UNBOUNDED = 2**31 - 1  # the Loop plugin's estimate when only the counter's type bounds the loop


def type_bound(answer: int) -> bool:
    """Whether a Loop plugin bound comes from an int's range rather than from the program.

    When the loop's limit is an input Eva knows nothing about (a `scanf`ed `n`), the bound is the int range divided
    by the step, less the start: 2147483646 for `for (i = 1; i < n; i++)`, 1073741823 for a step of 2, 46340 for
    `i * i <= n`. Such a bound says nothing about the program. Matched within 0.1% below 2^31 / k + 1 for a step k of
    at most 16 (the + 1 for a `<=` test), and near the integer square root of INT_MAX, 46340, or half of it."""
    return (any(UNBOUNDED / k * 0.999 <= answer <= (UNBOUNDED + 1) / k + 1 for k in range(1, 17))
            or 46330 <= answer <= 46343 or 23165 <= answer <= 23171)
QUESTIONS = {
    "value_range": re.compile(r"Just before line (\d+) executes, which values can `(.+?)` hold\?"),
    "branch": re.compile(r"At line (\d+), can the condition `(.+)` be true\? Can it be false\?"),
    "reachability": re.compile(r"Can line (\d+) ever execute\?"),
    "runtime_error": re.compile(r"At line (\d+), the (.+?) check `(.+)` guards against undefined behavior"),
    "local_safety": re.compile(r"At line (\d+), the (.+?) check `(.+)` guards against undefined behavior"),
    "dependencies": re.compile(r"value returned by `(\w+)` depend on\?"),
    "loop_bound": re.compile(r"the loop at line (\d+) is entered"),
    "pointer_targets": re.compile(r"At line (\d+), which variables can the access `(.+)` read or write\?"),
}


def blank(text: str) -> str:
    """C text with comments removed and string and character literals emptied, newlines kept."""
    out, i, n = [], 0, len(text)
    while i < n:
        c = text[i]
        if text.startswith("//", i):
            j = text.find("\n", i)
            i = n if j < 0 else j
        elif text.startswith("/*", i):
            j = text.find("*/", i + 2)
            j = n if j < 0 else j + 2
            out.append("\n" * text.count("\n", i, j) or " ")
            i = j
        elif c in "\"'":
            j, spliced = i + 1, 0
            while j < n and text[j] != c and text[j] != "\n":
                if text[j] == "\\" and j + 1 < n:
                    spliced += text[j + 1] == "\n"  # a backslash-newline inside the literal
                    j += 2
                else:
                    j += 1
            out.append(c + c + "\n" * spliced)
            i = j + 1 if j < n and text[j] == c else j  # an unterminated literal ends before its newline
        else:
            out.append(c)
            i += 1
    return "".join(out)


@dataclass
class Block:
    line: int  # line of the opening brace
    header: str  # text before the brace: `for (i = 0; i < n; i++)`, `int f(int x)`, ...
    function: str | None = None  # set on a function body
    control: bool = False
    end: int = 0  # line of the closing brace


@dataclass
class Code:
    """The code a prompt shows, with the block structure of each line."""

    lines: dict[int, str]
    text: dict[int, str] = field(init=False)  # blanked lines
    open_at: dict[int, list[Block]] = field(init=False)  # blocks open at the start of each line
    braceless: set[int] = field(init=False)  # lines inside the body of a control statement without braces
    functions: dict[str, tuple[int, int, str]] = field(init=False)  # name -> (first, last line, header)

    def __post_init__(self):
        first, last = min(self.lines), max(self.lines)
        joined = blank("\n".join(self.lines.get(n, "") for n in range(first, last + 1))).split("\n")
        if len(joined) != last - first + 1:
            raise ValueError("blank() must keep every line")
        self.text = dict(zip(range(first, last + 1), joined))
        self.open_at, self.braceless, self.functions = {}, set(), {}
        self.blocks: list[Block] = []
        stack: list[Block] = []
        start: list[int] = []
        header, header_line, parens = "", first, 0
        directive = False
        for n in range(first, last + 1):
            self.open_at[n] = list(stack)
            if directive or self.text[n].lstrip().startswith("#"):
                directive = self.text[n].rstrip().endswith("\\")  # a directive continues after a backslash
                continue
            for c in self.text[n] + "\n":
                if not header.strip():
                    header_line = n
                if c == "(":
                    parens += 1
                elif c == ")":
                    parens = max(0, parens - 1)
                if c == "{" and parens == 0:
                    block = Block(n, header.strip())
                    sig = SIGNATURE.search(header) if not stack else None
                    if sig and not header.strip().startswith(("struct", "enum", "union")):
                        # The name before the final parameter list: a macro call may come before it, unterminated.
                        block.function = sig.group(1)
                        block.header = header[sig.start():].strip()
                        header_line += header[:sig.start()].count("\n") - header[:len(header) - len(header.lstrip())].count("\n")
                    else:
                        macro = SIGNATURE.search(header)  # `rep(i, n) {`: a loop macro
                        block.control = (bool(CONTROL.match(header)) or header.strip().startswith(("case", "default"))
                                         or bool(macro and "=" not in header and not header.strip().startswith(
                                             ("struct", "enum", "union"))))
                    stack.append(block)
                    start.append(header_line)
                    header = ""
                elif c == "}" and parens == 0:
                    if stack:
                        block, began = stack.pop(), start.pop()
                        block.end = n
                        self.blocks.append(block)
                        if block.function:
                            self.functions[block.function] = (began, n, block.header)
                    header = ""
                elif c == ";" and parens == 0:
                    statement = header.strip()
                    if CONTROL.match(statement) and header_line < n:
                        self.braceless.update(range(header_line + 1, n + 1))
                    elif re.match(r"(?:\}\s*)?else\b", statement):
                        self.braceless.add(n)  # `else x = 2;` on one line runs only when the `if` fails
                    # `if (c) x = 1;` on one line: the line runs whenever the `if` does
                    header = ""
                else:
                    header += c

    def starts_statement(self, line: int) -> bool:
        """Whether `line` begins a statement rather than continuing one (a condition split over lines)."""
        prev = max((n for n in self.text if n < line and self.text[n].strip()), default=None)
        if prev is None:
            return True
        text = self.text[prev].strip()
        return (text.startswith("#") or text.endswith((";", "{", "}", ":")) or text in ("else", "do")
                or bool(CONTROL.match(text)) and text.endswith(")"))

    @cached_property
    def source(self) -> str:
        return "\n".join(self.text[n] for n in sorted(self.text))

    @cached_property
    def constants(self) -> set[str]:
        """Names whose value is fixed by the shown code: object-like macros, enum constants, `const` variables."""
        src = self.source
        names = set(re.findall(r"^\s*#\s*define\s+([A-Za-z_]\w*)\b(?!\()", src, re.M))
        for body in re.findall(r"\benum\b[^;{]*\{([^}]*)\}", src):
            names.update(re.findall(r"([A-Za-z_]\w*)\s*(?:=[^,]*)?(?:,|$)", body.strip()))
        names.update(re.findall(r"\bconst\b[^;=()]*?\b([A-Za-z_]\w*)\s*=", src))
        return names

    @cached_property
    def declared(self) -> tuple[set[str], set[str]]:
        """(arrays, pointers) declared anywhere in the shown code, outside parameter lists."""
        return self.declarations(self.source)

    def scoped(self, function: str) -> tuple[set[str], set[str]]:
        """(arrays, pointers) as seen inside `function`: its parameters are pointers, then its locals, then globals."""
        first, last, header = self.functions[function]
        inside = self.declarations("\n".join(self.text[n] for n in range(first, last + 1)))
        spans = [range(a, b + 1) for a, b, _ in self.functions.values()]
        outside = self.declarations("\n".join(t for n, t in self.text.items() if not any(n in r for r in spans)))
        params = set(parameters(header))
        arrays = (inside[0] | (outside[0] - inside[1])) - params
        return arrays, inside[1] | outside[1] | params

    def declarations(self, src: str) -> tuple[set[str], set[str]]:
        """(arrays, pointers): names declared in `src` as arrays, or as pointers, outside parameter lists."""
        types = set(TYPES) | set(re.findall(r"\btypedef\b[^;]*?\b([A-Za-z_]\w*)\s*;", self.source))
        types |= set(re.findall(r"^\s*#\s*define\s+([A-Za-z_]\w*)\s+[A-Za-z_]", self.source, re.M))  # `#define ll long long`
        arrays, pointers = set(), set()
        for segment in re.split(r"[;{}]", "\n".join(t for t in src.splitlines() if not t.lstrip().startswith("#"))):
            words = segment.split()
            if not words or not (words[0] in types or re.fullmatch(r"\w+_t", words[0])):
                continue
            body = re.sub(r"^\s*(?:(?:" + "|".join(map(re.escape, sorted(types, key=len, reverse=True)))
                          + r"|\w+_t)\b\s*)+(?:[A-Za-z_]\w*\s+)?", "", segment)
            if "(" in body.split("=", 1)[0]:
                continue  # a function or its parameters
            depth, part, parts = 0, "", []
            for c in body + ",":
                depth += (c in "([") - (c in ")]")
                if c == "," and depth == 0:
                    parts.append(part)
                    part = ""
                else:
                    part += c
            for d in parts:
                d = d.split("=", 1)[0]
                m = re.match(r"\s*(\**)\s*([A-Za-z_]\w*)\s*(\[)?", d)
                if m:  # `*a[3]` and `a[] = {...}` are arrays (of pointers): `[` binds tighter than `*`
                    (arrays if m.group(3) else pointers if m.group(1) else set()).add(m.group(2))
        return arrays, pointers

    def assigned(self, name: str, first: int, last: int, path: str | None = None) -> bool:
        """Whether lines first..last-1 may change `name`, or with `path` (`x->f`), that access or `name` itself."""
        n = re.escape(name)
        if path is not None:  # `x->f` changes by `x->f = ...` or `x = ...`, not by `x->g = ...`
            exact = r"\s*".join(map(re.escape, re.findall(r"->|\w+|\S", path)))
            lval = rf"(?<![\w.>])(?:{exact}|{n}(?!\s*(?:\.|->|\[)))"
        else:
            lval = rf"(?<![\w.>]){n}\b(?:\s*(?:\.|->)\s*\w+|\s*\[[^\]]*\])*"  # `x`, `x->f`, `x[i].g`
        pattern = re.compile(rf"{lval}\s*(?:[-+*/%&|^]|<<|>>)?=(?!=)|{lval}\s*(?:\+\+|--)|(?:\+\+|--)\s*{lval}"
                             rf"|&\s*{lval}|\*\s*\(?\s*{n}\b[^;]*?(?<![=!<>])=(?!=)")
        return any(pattern.search(self.text.get(n, "")) for n in range(first, last))

    def label_before(self, line: int, since: int) -> int:
        """The last `case`, `default` or label line in since..line: a jump target starts a new run of lines."""
        return max((n for n in range(since, line + 1) if LABEL.match(self.text.get(n, ""))
                    and self.open_at.get(n) == self.open_at.get(line)), default=0)

    def loop_end(self, line: int) -> int:
        """Last line of the outermost loop that contains `line` or starts on it (0 if none): later iterations of
        that loop run its later lines before `line` again."""
        loop = re.compile(r"^\s*(?:\}\s*)?(?:for|while|do)\b")
        ends = [b.end for b in self.blocks if b.control and b.line <= b.end
                and (loop.match(b.header) or SIGNATURE.search(b.header) and not CONTROL.match(b.header))
                and (b.line <= line <= b.end or b.line == line or line in self.header_lines(b))]
        return max(ends, default=0)

    def header_lines(self, block: Block) -> range:
        return range(block.line - block.header.count("\n"), block.line + 1)

    def function_of(self, line: int) -> str | None:
        for name, (first, last, _) in self.functions.items():
            if first <= line <= last:
                return name
        return None

    def controls(self, line: int) -> list[Block]:
        """Control blocks open at `line` inside its function, innermost last."""
        return [b for b in self.open_at.get(line, []) if b.control]

    def body(self, name: str) -> str:
        first, last, _ = self.functions[name]
        return "\n".join(self.text[n] for n in range(first, last + 1))

    def exits_before(self, line: int, since: int, in_block: bool) -> list[int]:
        return [n for n in range(since, line) if EXIT[in_block].search(self.text.get(n, ""))]

    @cached_property
    def globals(self) -> set[str]:
        """Variables declared at file scope in the shown code."""
        names, depth, statement = set(), 0, ""
        for n in sorted(self.text):
            for c in self.text[n] + "\n":
                if c == "{":
                    if depth == 0 and "=" in statement and "(" not in statement:
                        statement = statement.split("=", 1)[0] + "=0"  # `int a[] = {...}` declares `a`
                    elif depth == 0:
                        statement = ""
                    depth += 1
                elif c == "}":
                    depth -= 1
                elif depth == 0 and c == ";" and statement.strip():
                    s = statement.strip()
                    if s and not s.startswith(("#", "typedef", "extern")) and "(" not in s:
                        names.update(m.group(1) for m in re.finditer(r"([A-Za-z_]\w*)\s*(?=[\[=,;]|$)", s + ";")
                                     if m.group(1) not in KEYWORDS)
                    statement = ""
                elif depth == 0 and c != "\n":
                    statement += c
                elif depth == 0 and statement.lstrip().startswith("#"):
                    statement = ""  # a preprocessor line ends at the newline
        return names


@dataclass
class Task:
    row: dict

    @cached_property
    def parts(self) -> tuple[Code, str, str]:
        prompt = self.row["prompt"]
        code = prompt.split("```c\n", 1)[1].split("\n```", 1)[0]
        lines = {int(m.group(1)): m.group(2) for m in map(LINE.match, code.splitlines()) if m}
        entry = re.search(r"Executions start at `(\w+)`", prompt)
        question = prompt.split("\n```\n\n", 1)[1].split("\n\nGive your final answer", 1)[0]
        return Code(lines), question, entry.group(1) if entry else "main"


def names(text: str) -> list[str]:
    return [m for m in re.findall(r"(?<![\\\w.>])[A-Za-z_]\w*", text) if m not in KEYWORDS]


def constant_for(header: str, constants: set[str]) -> bool:
    """`for (i = 0; i < 10; i++)`-like loops: the iteration count reads off the header."""
    m = re.match(r"\s*(?:\}\s*)?for\s*\(", header)
    if not m:
        return False
    depth, i = 1, m.end()
    while i < len(header) and depth:
        depth += {"(": 1, ")": -1}.get(header[i], 0)
        i += 1
    inside = header[m.end():i - 1]
    if depth or inside.count(";") != 2:
        return False
    init, cond, step = (p.strip() for p in inside.split(";"))
    named = "|".join(map(re.escape, sorted(constants, key=len, reverse=True)))
    const = rf"(?:{LITERAL}|{named})" if named else rf"(?:{LITERAL})"
    v = re.fullmatch(rf"(?:[A-Za-z_][\w\s]*\s+)?([A-Za-z_]\w*)\s*=\s*{const}", init)
    if not v:
        return False
    i = re.escape(v.group(1))
    return bool(re.fullmatch(rf"{i}\s*(?:<=?|>=?|!=)\s*{const}", cond)
                and re.fullmatch(rf"(?:{i}\s*(?:\+\+|--|[-+]=\s*{const})|(?:\+\+|--)\s*{i})", step))


def parameters(header: str) -> list[str]:
    """Parameter names of a function header `f(int n, uint8_t b[SIZE][SIZE])`."""
    inside = header.split("(", 1)[1].rsplit(")", 1)[0]
    out = []
    for p in inside.split(","):
        found = IDENT.findall(re.sub(r"\[[^\]]*\]", "", p))
        if p.strip() not in ("", "void") and found:
            out.append(found[-1])
    return out


def reason(row: dict) -> tuple[str, tuple | None] | tuple[None, str]:
    """(why the task is worth asking, key of the fact it tests or None) or (None, rule that drops it)."""
    family = row["family"]
    code, question, entry = Task(row).parts
    m = QUESTIONS[family].search(question)
    if not m:
        return None, "unparsed"
    function = row["function"]
    if function not in code.functions:
        return None, "function_not_shown"  # e.g. functions a macro expands into, shown as the macro call
    first, last, header = code.functions[function]
    line = int(m.group(1)) if family != "dependencies" else first
    if family != "dependencies" and not (first <= line <= last and code.text.get(line, "").strip()):
        return None, "line_not_in_function"
    if family in ("reachability", "value_range") and not code.starts_statement(line):
        return None, "mid_statement"  # "before line L" means nothing in the middle of an expression
    whole = not re.search(r"Here is the function `", row["prompt"])
    at = (row["target"], row["file"], function)
    if not whole:  # an upper-case name the shown function neither declares nor receives is a macro defined elsewhere
        arrays, pointers = code.declared
        local = arrays | pointers | set(re.findall(r"\b(?:" + "|".join(TYPES) + r"|\w+_t)\b[\s*]+([A-Za-z_]\w*)",
                                                   code.source)) | set(parameters(header))
        code.constants = code.constants | {n for n in re.findall(r"\b[A-Z_][A-Z0-9_]*\b", code.source) if n not in local}
    if not whole and family in ("value_range", "branch", "runtime_error"):
        params = parameters(header)
        expr = m.group(2) if family != "runtime_error" else m.group(3)
        asked = [n for n in names(expr) if n not in code.constants]

        def changed(n: str) -> bool:
            paths = re.findall(rf"(?<![\w.>]){re.escape(n)}\b(?:\s*(?:\.|->)\s*\w+)*", expr)
            until = max(line, code.loop_end(line) + 1)  # a loop around the line changes it on later iterations
            return any(code.assigned(n, first + 1, until, p if p.strip() != n else None) for p in paths or [n])
        if asked and all(n in params and not changed(n) for n in asked):
            return None, "callers_not_shown"  # only the arguments matter, and the callers are not shown

    if family == "reachability":
        guards = code.controls(line)
        exits = code.exits_before(line, guards[-1].line + 1 if guards else first + 1, bool(guards))
        exit_key = exits[-1] if exits else 0
        label = code.label_before(line, guards[-1].line if guards else first + 1)
        if line in code.braceless:
            return "the body of a control statement: needs whether its condition can let it run", ("reach", *at, line)
        if guards:
            g = guards[-1]
            kw = CONTROL.match(g.header) or SIGNATURE.search(g.header)
            what = f"`{kw.group(1)}`" if kw else "`case`"
            return (f"inside the {what} block opened at line {g.line}: needs whether some execution gets there",
                    ("reach", *at, g.line, exit_key, label))
        if exits or label:
            where = f"a possible exit at line {exits[-1]}" if exits else f"the label at line {label}"
            return (f"after {where}: needs whether some execution gets past it", ("reach", *at, 0, exit_key, label))
        if function != entry and whole:
            return f"in `{function}`, not the entry: needs whether `{function}` is ever called", ("reach", *at, 0, 0, 0)
        return None, "always_runs" if function == entry else "callers_not_shown"

    if family == "value_range":
        lval = m.group(2)
        if lval in code.constants:
            return None, "named_constant"  # its value is its declaration
        if re.search(rf"\bfor\s*\(\s*(?:[A-Za-z_][\w\s]*\s)?{re.escape(lval)}\s*=[^=]", code.text[line]):
            return None, "counter_at_its_for"  # before the initialization, or at each test? ambiguous
        prev = max((n for n in range(first + 1, line) if code.text.get(n, "").strip()), default=None)
        if (prev is not None and not CONTROL.match(code.text[line]) and code.open_at[prev] == code.open_at[line]
                and prev not in code.braceless and line not in code.braceless
                and re.fullmatch(rf"\s*{re.escape(lval)}\s*=\s*{LITERAL}\s*;\s*", code.text[prev])):
            return None, "set_by_constant_just_before"
        return f"needs every value `{lval}` can hold on the executions that reach line {line}", None

    if family == "branch":
        cond = m.group(2)
        if not names(cond):
            return None, "constant_condition"
        if constant_for(code.text[line], code.constants):
            return None, "constant_loop_condition"
        return f"needs the values of {', '.join(f'`{n}`' for n in dict.fromkeys(names(cond)))} at line {line}", None

    if family in ("runtime_error", "local_safety"):
        kind, check = m.group(2), m.group(3)
        if re.fullmatch(r"\\valid(?:_read)?\(&\s*[A-Za-z_]\w*\)", check):
            return None, "plain_variable_access"
        if not names(check):
            return None, "constant_check"
        verb = "holds for every caller of" if family == "local_safety" else "can fail on the executions reaching"
        return f"needs whether the {kind} check `{check}` {verb} `{function}`", None

    if family == "dependencies":
        body = code.body(function)
        returns = re.findall(r"\breturn\b\s*([^;]*);", body)
        if len({r.strip() for r in returns}) <= 1 and all(re.fullmatch(LITERAL, r.strip()) for r in returns):
            return None, "constant_result"
        params = parameters(header)
        used = sorted(code.globals & set(names(body)))
        if not params and not used:
            return None, "no_inputs"
        inputs = [f"{len(params)} parameter{'s' * (len(params) != 1)}"] if params else []
        inputs += [f"global{'s' * (len(used) != 1)} {', '.join(f'`{u}`' for u in used[:4])}"] if used else []
        return f"`{function}` computes its result and reads {' and '.join(inputs)}: needs which flow into it", None

    if family == "loop_bound":
        if row["answer"] >= UNBOUNDED:
            return None, "no_bound"  # nothing but the counter's type bounds the loop: the question has no answer
        if type_bound(row["answer"]):
            return None, "type_bound"  # the bound is the int range over the step: an input Eva knows nothing about
        if constant_for(code.text[line], code.constants):
            return None, "constant_loop"
        return f"the loop at line {line} has no constant bound in its header: needs how its condition evolves", None

    if family == "pointer_targets":
        lval = m.group(2)
        bases = list(dict.fromkeys(names(lval)))
        deref = "*" in lval or "->" in lval
        arrays, _ = code.scoped(function)
        if not deref and "[" not in lval:
            return None, "plain_variable_access"
        if bases and bases[0] in arrays and "->" not in lval:
            return None, "names_its_array"  # `a[i]`, `*(a + i)` on a declared array `a` can only touch `a`
        return f"`{lval}` goes through the pointer `{bases[0] if bases else lval}`: needs what it can point to", None

    return None, "unknown_family"


def select(rows: list[dict]) -> tuple[list[dict], dict]:
    """Keep the tasks with a reason, one per fact they test, with a `reason` field; report the rest by rule."""
    answers: dict[str, set[str]] = {}
    for row in rows:
        answers.setdefault(row["prompt"], set()).add(json.dumps(row["answer"]))
    kept, dropped, prompts, keys = [], Counter(), set(), set()
    for row in rows:
        family = row["family"]
        if len(answers[row["prompt"]]) > 1:
            dropped[(family, "conflicting_answers")] += 1
            continue
        if row["prompt"] in prompts:
            dropped[(family, "repeated_question")] += 1
            continue
        try:
            why, key = reason(row)
        except (AssertionError, IndexError, KeyError, ValueError):  # counted in the report, so a parser bug shows
            why, key = None, "unparsed"
        if why is None:
            dropped[(family, key)] += 1
            continue
        if key is not None and key in keys:
            dropped[(family, "same_fact_as_another")] += 1
            continue
        prompts.add(row["prompt"])
        if key is not None:
            keys.add(key)
        kept.append({**row, "reason": why})
    report: dict[str, dict[str, int]] = {}
    for (family, rule), n in sorted(dropped.items()):
        report.setdefault(family, {})[rule] = n
    return kept, report
