"""Loaded by GDB, which supplies the gdb module and its own Python interpreter."""

import json
import math
import os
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


def record(pc: int, read: Callable[[gdb.Symbol], gdb.Value]) -> None:
    line = gdb.find_pc_line(pc).line
    block = gdb.block_for_pc(pc)
    values, categories = {}, {}
    seen = set()
    while block and not block.is_static:
        for symbol in block:
            name = symbol.name
            if name in seen or not (symbol.is_argument or symbol.is_variable):
                continue
            if not symbol.is_argument and symbol.line >= line:
                continue  # not declared yet: an outer variable of this name is still live
            seen.add(name)
            try:
                values[name], categories[name] = encode(read(symbol))
            except (gdb.error, ValueError, TypeError, OverflowError):
                values[name], categories[name] = None, "UNKNOWN"
        if block.function:
            print(json.dumps([line, block.function.name, values, categories]), file=log, flush=True)
            return
        block = block.superblock


def set_breakpoints() -> None:
    # Break only at this translation unit's line entries. This also catches
    # callbacks from libraries without stepping through library implementations.
    arch = gdb.selected_inferior().architecture()
    body: dict[str, int] = {}  # function -> first PC after its prologue, as for "break function"
    for entry in gdb.lookup_global_symbol("main").symtab.linetable():
        block = gdb.block_for_pc(entry.pc)
        if entry.line <= 0 or not block or block.is_static or block.is_global:
            continue
        function = block
        while not function.function:
            function = function.superblock
        name = function.function.name
        if name not in body:
            probe = gdb.Breakpoint(name, internal=True)
            body[name] = probe.locations[0].address
            probe.delete()
        if entry.pc < body[name]:
            continue  # Registers and stack frame are not set up yet.
        if "%fs:0x28" in arch.disassemble(entry.pc)[0]["asm"]:
            continue  # x86-64 stack-protector setup, which GCC attributes to the opening brace.
        gdb.Breakpoint(f"*{entry.pc}", internal=True)


def live(limit: int) -> None:
    def stop(event: gdb.StopEvent) -> None:
        if isinstance(event, gdb.SignalEvent):
            Path("signal").write_text(event.stop_signal)

    gdb.execute("set print elements 64")
    set_breakpoints()
    gdb.events.stop.connect(stop)
    gdb.execute("run < stdin > stdout 2> stderr")
    previous = None
    last_pc = 0
    count = 0
    while gdb.selected_inferior().pid:
        if Path("signal").exists():
            return
        frame = gdb.newest_frame()
        location = frame.find_sal()
        # GCC may map several increasing PCs to one source line. A backward
        # edge to the same line starts another loop iteration. The frame pointer
        # separates a recursive callee from its caller on the same line.
        key = (frame.name(), location.line, int(frame.read_register("fp")))
        if previous != key or frame.pc() <= last_pc:
            if count == limit:
                Path("limit").touch()
                return
            record(frame.pc(), frame.read_var)
            count += 1
        previous, last_pc = key, frame.pc()
        gdb.execute("continue", to_string=True)
    Path("exit").write_text(str(int(gdb.parse_and_eval("$_exitcode"))))


with open("steps", "w") as log:
    live(int(os.environ["STEP_LIMIT"]))
