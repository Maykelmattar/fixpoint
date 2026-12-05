"""Parse Eva's printed abstract values (Cvalue.V_Or_Uninitialized) into structured data.

Shapes, from the printer:
    {0; 1; 7}                 int_set      finite set of integers
    [0..15]  [0..120],0%8     int_interval bounds, optionally a congruence r%m
    [--..--]                  top          any value of the type
    {3.5}  [-1. .. 2.5]       float        set or interval of floating-point values
    {{ NULL ; &x + {0; 4} }}  pointer      bases (with offsets) the pointer may target
    UNINITIALIZED             uninitialized
    <v> or UNINITIALIZED      <shape of v>, with may_be_uninitialized
    ESCAPINGADDR              escaping     address of a variable whose scope ended
Anything else (garbled mixes, …) is kept as shape "other" with the raw text.
"""

import re

INT = r"-?\d+"
INTERVAL = re.compile(rf"^\[({INT}|--)\.\.({INT}|--)\](?:,({INT})%(\d+))?$")
INT_SET = re.compile(rf"^\{{\s*({INT}(?:\s*;\s*{INT})*)\s*\}}$")
FLOAT = r"-?(?:\d+\.?\d*(?:[eE][-+]?\d+)?|inf|nan)"
FLOAT_SET = re.compile(rf"^\{{\s*({FLOAT}(?:\s*;\s*{FLOAT})*)\s*\}}$")
FLOAT_INTERVAL = re.compile(rf"^\[\s*({FLOAT})\s*\.\.\s*({FLOAT})\s*\]$")
UNINIT_SUFFIX = " or UNINITIALIZED"
ESCAPING_SUFFIX = " or ESCAPINGADDR"


def _pointer_bases(body: str) -> list[str]:
    """Split `NULL ; &x + {0; 4}` on the semicolons outside braces."""
    parts, depth, current = [], 0, ""
    for char in body:
        depth += {"{": 1, "}": -1}.get(char, 0)
        if char == ";" and depth == 0:
            parts.append(current)
            current = ""
        else:
            current += char
    parts.append(current)
    return [part.strip() for part in parts if part.strip()]


def parse_value(text: str) -> dict:
    raw = text.strip()
    value: dict = {"raw": raw, "may_be_uninitialized": False, "may_be_escaping": False}
    for suffix, flag in ((UNINIT_SUFFIX, "may_be_uninitialized"), (ESCAPING_SUFFIX, "may_be_escaping")):
        if raw.endswith(suffix):
            raw = raw[: -len(suffix)].strip()
            value[flag] = True
    if raw == "UNINITIALIZED":
        return {**value, "shape": "uninitialized", "may_be_uninitialized": True}
    if raw == "ESCAPINGADDR":
        return {**value, "shape": "escaping", "may_be_escaping": True}
    if raw == "[--..--]":
        return {**value, "shape": "top"}
    if match := INT_SET.match(raw):
        values = sorted(int(v) for v in match.group(1).split(";"))
        return {**value, "shape": "int_set", "values": values, "min": values[0], "max": values[-1]}
    if match := INTERVAL.match(raw):
        low, high, rem, mod = match.groups()
        interval = {
            **value,
            "shape": "int_interval",
            "min": None if low == "--" else int(low),
            "max": None if high == "--" else int(high),
        }
        if mod is not None:
            interval.update(remainder=int(rem), modulus=int(mod))
        return interval
    if raw.startswith("{{") and raw.endswith("}}"):
        bases = _pointer_bases(raw[2:-2])
        return {**value, "shape": "pointer", "targets": bases, "may_be_null": any(b.startswith("NULL") for b in bases)}
    if match := FLOAT_SET.match(raw):
        values = sorted(float(v) for v in match.group(1).split(";"))
        return {**value, "shape": "float", "min": values[0], "max": values[-1]}
    if match := FLOAT_INTERVAL.match(raw):
        return {**value, "shape": "float", "min": float(match.group(1)), "max": float(match.group(2))}
    return {**value, "shape": "other"}
