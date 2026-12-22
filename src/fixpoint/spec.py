"""Analysis targets: which sources to analyse and how, read from a YAML file.

    name: 2048
    sources: [examples/2048/2048.c]   # relative to the YAML file
    machdep: x86_32
    cpp_args: [-CC]
    main: main                        # entry point; Eva analyses from here
    lib_entry: false                  # true: analyse `main` with unknown globals (library code)
    eva_args: [-eva-precision, "1"]
    wp_timeout: 5
    library: [$(FIXPOINT_LIBC)/fixpoint_qsort.c]   # analysed with the target, not mined for facts
"""

import os
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import yaml

FIXPOINT_LIBC = Path(__file__).resolve().parents[2] / "frama_c" / "libc"


def expand_env(value: str, spec: Path) -> str:
    """Expand ${VAR} (e.g. ${OSCS}, the open-source-case-studies checkout) in a spec entry."""
    expanded = os.path.expandvars(value)
    if missing := re.search(r"\$\{?(\w+)", expanded):
        raise ValueError(f"{spec}: environment variable {missing.group(1)} is not set (in {value!r})")
    return expanded


def framac_share() -> str:
    from fixpoint.frama_c import frama_c

    result = subprocess.run([frama_c(), "-print-share-path"], capture_output=True, text=True, check=True)
    return result.stdout.strip()


@dataclass
class Target:
    name: str
    sources: list[Path]
    machdep: str = "x86_64"
    cpp_args: list[str] = field(default_factory=list)
    main: str = "main"
    lib_entry: bool = False
    eva_args: list[str] = field(default_factory=lambda: ["-eva-precision", "1"])
    wp_timeout: int = 5
    library_sources: list[Path] = field(default_factory=list)
    """Frama-C's own libc sources ($(FRAMAC_SHARE)/libc/...): analysed, but not mined for facts."""

    @classmethod
    def load(cls, path: Path) -> "Target":
        raw = yaml.safe_load(path.read_text())
        sources, library = [], []
        for source in raw["sources"]:
            if source.startswith("$(FRAMAC_SHARE)"):
                library.append(Path(source.replace("$(FRAMAC_SHARE)", framac_share())))
            else:
                sources.append((path.parent / expand_env(source, path)).resolve())
        for source in raw.pop("library", []):  # analysed like Frama-C's libc sources, not mined for facts
            if source.startswith("$(FIXPOINT_LIBC)"):
                library.append(Path(source.replace("$(FIXPOINT_LIBC)", str(FIXPOINT_LIBC))).resolve())
            elif source.startswith("$(FRAMAC_SHARE)"):
                library.append(Path(source.replace("$(FRAMAC_SHARE)", framac_share())))
            else:
                library.append((path.parent / expand_env(source, path)).resolve())
        raw["sources"], raw["library_sources"] = sources, library
        raw["cpp_args"] = [expand_env(arg, path) for arg in raw.get("cpp_args", [])]
        return cls(**raw)

    def frama_c_args(self) -> list[str]:
        """Parsing and entry-point options shared by every Frama-C run on this target."""
        files = [*self.sources, *self.library_sources]
        args = [*map(str, files), "-machdep", self.machdep, "-main", self.main]
        if self.cpp_args:
            args.append("-cpp-extra-args=" + " ".join(self.cpp_args))
        if self.lib_entry:
            args.append("-lib-entry")
        return args
