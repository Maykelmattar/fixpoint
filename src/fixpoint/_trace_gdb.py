"""Loaded by GDB, which supplies the gdb module and its own Python interpreter."""

import json
import math
import os
import subprocess
from collections.abc import Callable
from pathlib import Path

import gdb


def encode(value: gdb.Value) -> tuple[object, str]:
    """TRACED Table 1, using the release's QUANTIZED_VALUE names."""
    typ = value.type.strip_typedefs().unqualified()
    if typ.code == gdb.TYPE_CODE_ARRAY:
        # KNOWN only for at most 64 elements in total, all of them KNOWN.
        total, inner = 1, typ
        while inner.code == gdb.TYPE_CODE_ARRAY:
            lo, hi = inner.range()
            total *= hi - lo + 1
            inner = inner.target().strip_typedefs().unqualified()
        if total <= 64:
            lo, hi = typ.range()
            items = [encode(value[i]) for i in range(lo, hi + 1)]
            if all(category != "UNKNOWN" for _, category in items):
                return [item for item, _ in items], "KNOWN"
        return preview(value, total), "UNKNOWN"
    if typ.code == gdb.TYPE_CODE_PTR:
        return hex(int(value)), "NOT_NULL" if int(value) else "NULL"
    if typ.code == gdb.TYPE_CODE_BOOL:
        return bool(int(value)), "TRUE" if int(value) else "FALSE"
    if str(typ) == "char":
        c = chr(int(value) % 256)
        return c, "NULL" if c == "\0" else "ALPHA" if c.isascii() and c.isalpha() else "NOT_ALPHA"
    if typ.code == gdb.TYPE_CODE_FLT:
        number = float(value)
        if math.isnan(number):
            return "nan", "NAN"
    elif typ.code in (gdb.TYPE_CODE_INT, gdb.TYPE_CODE_ENUM):
        number = int(value)
    else:
        return str(value), "UNKNOWN"
    if number == 0:
        return number, "ZERO"
    sign = "POSITIVE" if number > 0 else "NEGATIVE"
    size = "VL" if abs(number) > 10000 else "REG"
    if typ.code == gdb.TYPE_CODE_FLT and abs(number) <= 1:
        size = "VS"
    return number if math.isfinite(number) else str(number), f"{sign}-{size}"


def preview(value: gdb.Value, total: int) -> str:
    """The first 64 elements in row-major order, so large arrays stay cheap at every step."""
    items: list[str] = []

    def walk(v: gdb.Value) -> None:
        typ = v.type.strip_typedefs().unqualified()
        if typ.code != gdb.TYPE_CODE_ARRAY:
            items.append(str(v))
            return
        lo, hi = typ.range()
        for i in range(lo, hi + 1):
            if len(items) == 64:
                return
            walk(v[i])

    walk(value)
    return "{" + ", ".join(items) + (", ...}" if total > 64 else "}")


def record(pc: int, read: Callable[[gdb.Symbol], gdb.Value], revisit: bool, call: int) -> None:
    line = gdb.find_pc_line(pc).line
    block = gdb.block_for_pc(pc)
    values, categories, declared = {}, {}, {}
    seen = set()
    while block and not block.is_static:
        for symbol in block:
            name = symbol.name
            if name in seen or not (symbol.is_argument or symbol.is_variable):
                continue
            # Declared later, or on this line before its first run in this call: an outer variable
            # of this name is still live. Once the line has run (a for header's counter on later
            # iterations), the snapshot shows what memory holds before the line runs again.
            if not symbol.is_argument and (symbol.line > line or (symbol.line == line and not revisit)):
                continue
            seen.add(name)
            declared[name] = symbol.line
            try:
                values[name], categories[name] = encode(read(symbol))
            except (gdb.error, ValueError, TypeError, OverflowError):
                values[name], categories[name] = None, "UNKNOWN"
        if block.function:
            print(json.dumps([line, block.function.name, values, categories, call, declared]), file=log, flush=True)
            return
        block = block.superblock


def line_entries() -> list[tuple[int, int]]:
    """Every (pc, line) row of program.c's DWARF line table.

    GDB's own line table keeps only the first address of consecutive rows for one line, which
    drops the back-edge targets of a loop written on one line, so read the rows with objdump.
    """
    listing = subprocess.run(
        ["objdump", "--dwarf=decodedline", gdb.current_progspace().filename],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    entries = []
    for row in listing.splitlines():
        fields = row.split()
        if len(fields) >= 3 and fields[0] == "program.c" and fields[1].isdigit() and fields[2].startswith("0x"):
            entries.append((int(fields[2], 16), int(fields[1])))
    return entries


FIRST: dict[str, int] = {}  # function -> its lowest breakpoint, the first stop of every call


def set_breakpoints() -> None:
    # Break only at this translation unit's line entries. This also catches
    # callbacks from libraries without stepping through library implementations.
    arch = gdb.selected_inferior().architecture()
    body: dict[str, int] = {}  # function -> first PC after its prologue, as for "break function"
    for pc, line in line_entries():
        block = gdb.block_for_pc(pc)
        if line <= 0 or not block or block.is_static or block.is_global:
            continue
        function = block
        while not function.function:
            function = function.superblock
        name = function.function.name
        if name not in body:
            probe = gdb.Breakpoint(name, internal=True)
            body[name] = probe.locations[0].address
            probe.delete()
        if pc < body[name]:
            continue  # Registers and stack frame are not set up yet.
        if "%fs:0x28" in arch.disassemble(pc)[0]["asm"]:
            continue  # x86-64 stack-protector setup, which GCC attributes to the opening brace.
        gdb.Breakpoint(f"*{pc}", internal=True)
        FIRST[name] = min(FIRST.get(name, pc), pc)


def live(limit: int) -> None:
    def stop(event: gdb.StopEvent) -> None:
        if isinstance(event, gdb.SignalEvent):
            Path("signal").write_text(event.stop_signal)

    gdb.execute("set print elements 64")
    set_breakpoints()
    gdb.events.stop.connect(stop)
    gdb.execute("run < stdin > stdout 2> stderr")
    last: dict[int, tuple[str, int, int]] = {}  # frame pointer -> (function, line, pc) of its last stop
    seen: dict[int, set[int]] = {}  # frame pointer -> lines already run in this call
    calls: dict[int, int] = {}  # frame pointer -> number of the call it holds, counting calls from 0
    count = numbered = 0
    while gdb.selected_inferior().pid:
        if Path("signal").exists():
            return
        frame = gdb.newest_frame()
        fp, pc = int(frame.read_register("fp")), frame.pc()
        name, line = frame.name(), frame.find_sal().line
        # GCC maps several increasing PCs to one source line. Compared with the last stop in
        # the same frame, a higher PC on the same line continues the step (also after a call
        # returns into the middle of the line), and a backward edge starts another iteration.
        if pc == FIRST.get(name):
            last.pop(fp, None)  # a new call; a returned call at this frame pointer is gone
            seen.pop(fp, None)
            calls.pop(fp, None)
        if fp not in calls:
            calls[fp], numbered = numbered, numbered + 1
        previous = last.get(fp)
        iteration = previous is not None and pc <= previous[2]  # backward edge in this call
        if previous is None or previous[:2] != (name, line) or iteration:
            if count == limit:
                Path("limit").touch()
                return
            lines = seen.setdefault(fp, set())
            record(pc, frame.read_var, line in lines, calls[fp])
            lines.add(line)
            count += 1
        last[fp] = (name, line, pc)
        gdb.execute("continue", to_string=True)
    Path("exit").write_text(str(int(gdb.parse_and_eval("$_exitcode"))))


with open("steps", "w") as log:
    live(int(os.environ["STEP_LIMIT"]))
