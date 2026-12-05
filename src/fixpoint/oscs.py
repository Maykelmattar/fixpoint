"""Import analysis targets from Frama-C open-source-case-studies (OSCS) style projects.

Reads <project>/.frama-c/GNUmakefile: MACHDEP, CPPFLAGS, the entry point (-main /
-lib-entry, from FCFLAGS or EVAFLAGS), the project-wide EVAFLAGS (the case study's own
modelling choices, minus warning keys), and the sources of each `<t>.parse` rule with
its target-specific flags. When the makefile lists TARGETS, only those are imported: some
case studies keep `.parse` rules for setups they never analyse (hiredis' tcp/unix tests,
which Eva does not finish within hours). `<t>.eva:` rules are ignored on purpose: they hold per-run
settings, possibly with paths of a previous benchmark run. Paths become absolute, so the generated specs are
tied to where the projects live; rerun the import on another machine.
"""

import re
from pathlib import Path

import yaml

ASSIGN = re.compile(r"^(?:(?P<target>[\w.+-]+)\.parse\s*:\s*)?(?P<var>MACHDEP|CPPFLAGS|FCFLAGS|EVAFLAGS)\s*\+?=\s*(?P<value>.*)$")
PARSE_RULE = re.compile(r"^(?P<target>[\w.+-]+)\.parse\s*:(?P<sources>[^=]*)$")
VARIABLE = re.compile(r"^(?P<name>[A-Za-z_]\w*)\s*(?::=|\+=|\?=|=)\s*(?P<value>.*)$")
MAKE_VARIABLE = re.compile(r"\$\((\w+)\)")
# Ways case studies name Frama-C's share directory (libc sources), unified as $(FRAMAC_SHARE).
SHARE_PATH = re.compile(r"\$\(shell \$\(FRAMAC\)(?:-config)? -print-share-path\)")


def logical_lines(text: str) -> list[str]:
    text = SHARE_PATH.sub("$(FRAMAC_SHARE)", text)
    lines, current = [], ""
    for line in text.splitlines():
        line = line.split("#", 1)[0].rstrip()
        if line.endswith("\\"):
            current += line[:-1] + " "
            continue
        lines.append((current + line).strip())
        current = ""
    return [line for line in lines if line]


def attach_flag_arguments(words: list[str]) -> list[str]:
    """`-I ..` -> `-I..`, so absolute_flag sees each include flag as one word."""
    joined: list[str] = []
    for word in words:
        if joined and joined[-1] in ("-I", "-include", "-iquote"):
            joined[-1] += word
        else:
            joined.append(word)
    return joined


def absolute_flag(flag: str, base: Path) -> str:
    # Order matters: -include and -iquote also start with -I. -include names a file found
    # through the include path (e.g. Frama-C's __fc_builtin.h) unless it exists next to us.
    for prefix in ("-include", "-iquote", "-I"):
        if flag.startswith(prefix) and len(flag) > len(prefix):
            path = flag[len(prefix):]
            if path.startswith("/") or (prefix == "-include" and not (base / path).exists()):
                return flag
            return prefix + str((base / path).resolve())
    return flag


def expand_wildcards(sources: str, base: Path) -> str:
    """Expand make's $(wildcard pattern) and $(sort $(wildcard pattern)) relative to `base`."""

    def expand(match: re.Match) -> str:
        files = sorted(path.relative_to(base, walk_up=True) for path in base.glob(match["pattern"]))
        return " ".join(map(str, files))

    sources = re.sub(r"\$\(sort \$\(wildcard (?P<pattern>[^)]+)\)\)", expand, sources)
    return re.sub(r"\$\(wildcard (?P<pattern>[^)]+)\)", expand, sources)


def split_flags(words: list[str]) -> tuple[dict, list[str]]:
    """Entry-point settings, and the remaining flags without warning keys."""
    entry: dict = {}
    rest: list[str] = []
    skip = False
    for i, word in enumerate(words):
        if skip:
            skip = False
        elif word == "-main" and i + 1 < len(words):
            entry["main"], skip = words[i + 1], True
        elif word == "-lib-entry":
            entry["lib_entry"] = True
        elif word in ("-kernel-warn-key", "-eva-warn-key"):
            skip = True
        else:
            rest.append(word)
    return entry, rest


def read_project(project: Path) -> list[dict]:
    frama_c_dir = project / ".frama-c"
    makefile = frama_c_dir / "GNUmakefile"
    machdep = "x86_64"
    flags: dict[tuple[str | None, str], list[str]] = {}  # (target or None, variable) -> words
    sources: dict[str, list[str]] = {}
    lines = logical_lines(makefile.read_text())
    # Other variables (e.g. TEST_SRCS := ...), expanded where a .parse rule uses them.
    variables = {
        match["name"]: match["value"]
        for line in lines
        if not ASSIGN.match(line) and (match := VARIABLE.match(line))
    }
    # Only plain ones: values with make functions ($(abspath ...)) would split into bogus words.
    plain = {name: value for name, value in variables.items() if "$(" not in value}
    for line in lines:
        line = MAKE_VARIABLE.sub(lambda m: plain.get(m[1], m[0]), line)
        if match := ASSIGN.match(line):
            words = match["value"].split()
            if match["var"] == "MACHDEP":
                machdep = words[0] if words else machdep
            else:
                flags.setdefault((match["target"], match["var"]), []).extend(words)
        elif match := PARSE_RULE.match(line):
            files = expand_wildcards(match["sources"], frama_c_dir)
            sources.setdefault(match["target"], []).extend(files.split())
    # TARGETS = a.eva b.eva: the analyses the case study actually runs.
    listed = {word.removesuffix(".eva") for word in variables.get("TARGETS", "").split()}
    targets = []
    for name, files in sources.items():
        if listed and name not in listed:
            continue
        def get(var: str) -> list[str]:
            return flags.get((None, var), []) + flags.get((name, var), [])

        entry, _ = split_flags(get("FCFLAGS"))
        eva_entry, eva_args = split_flags(get("EVAFLAGS"))
        spec = {
            "name": f"{project.name}/{name}",
            # $(FRAMAC_SHARE)/libc/... stays symbolic; Target.load resolves it with frama-c.
            "sources": [f if f.startswith("$(FRAMAC_SHARE)") else str((frama_c_dir / f).resolve())
                        for f in files if f.endswith((".c", ".i"))],
            "machdep": machdep,
            "cpp_args": [absolute_flag(flag, frama_c_dir) for flag in attach_flag_arguments(get("CPPFLAGS"))],
            **entry,
            **eva_entry,
            "eva_args": ["-eva-precision", "1", *eva_args],
        }
        targets.append(spec)
    return targets


def import_projects(projects: list[Path], out: Path) -> list[Path]:
    out.mkdir(parents=True, exist_ok=True)
    written = []
    for project in projects:
        if not (project / ".frama-c" / "GNUmakefile").exists():
            continue
        for spec in read_project(project):
            path = out / (spec["name"].replace("/", "__") + ".yaml")
            path.write_text(yaml.safe_dump(spec, sort_keys=False))
            written.append(path)
    return written
