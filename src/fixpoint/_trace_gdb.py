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
        lo, hi = typ.range()
        if hi - lo >= 64:
            return str(value), "UNKNOWN"
        return [encode(value[i])[0] for i in range(lo, hi + 1)], "KNOWN"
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
            seen.add(name)
            if not symbol.is_argument and symbol.line >= line:
                continue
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
    for entry in gdb.lookup_global_symbol("main").symtab.linetable():
        block = gdb.block_for_pc(entry.pc)
        if not block or block.is_static or block.is_global:
            continue
        if block.function:
            if entry.pc == block.start:
                continue  # Registers and stack frame are not set up yet.
            # Stack protector initialization can repeat the opening brace.
            if entry.line == gdb.find_pc_line(block.start).line != gdb.find_pc_line(block.end - 1).line:
                continue
        gdb.Breakpoint(f"*{entry.pc}", internal=True)


def live(limit: int) -> None:
    def stop(event: gdb.StopEvent) -> None:
        if isinstance(event, gdb.SignalEvent):
            Path("signal").write_text(event.stop_signal)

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
        # edge to the same line starts another loop iteration.
        key = (frame.name(), location.line)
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
