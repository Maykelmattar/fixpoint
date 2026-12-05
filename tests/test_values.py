import pytest

from fixpoint.values import parse_value


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("{0}", {"shape": "int_set", "values": [0], "min": 0, "max": 0}),
        ("{0; 1; -3}", {"shape": "int_set", "values": [-3, 0, 1], "min": -3, "max": 1}),
        ("[0..15]", {"shape": "int_interval", "min": 0, "max": 15}),
        ("[0..120],0%8", {"shape": "int_interval", "min": 0, "max": 120, "remainder": 0, "modulus": 8}),
        ("[--..--]", {"shape": "top"}),
        ("[-2147483648..2147483647]", {"shape": "int_interval", "min": -2147483648, "max": 2147483647}),
        ("{3.5}", {"shape": "float", "min": 3.5, "max": 3.5}),
        ("[-1. .. 2.5]", {"shape": "float", "min": -1.0, "max": 2.5}),
        ("{{ NULL ; &x }}", {"shape": "pointer", "targets": ["NULL", "&x"], "may_be_null": True}),
        ("{{ &t + {0; 4} }}", {"shape": "pointer", "targets": ["&t + {0; 4}"], "may_be_null": False}),
        ("{{ NULL ; &a + [0..12],0%4 ; &b }}", {"shape": "pointer", "targets": ["NULL", "&a + [0..12],0%4", "&b"]}),
        ("UNINITIALIZED", {"shape": "uninitialized", "may_be_uninitialized": True}),
        ("ESCAPINGADDR", {"shape": "escaping", "may_be_escaping": True}),
    ],
)
def test_shapes(text, expected):
    value = parse_value(text)
    assert value["raw"] == text
    for key, item in expected.items():
        assert value[key] == item


def test_or_uninitialized_keeps_the_inner_shape():
    value = parse_value("[0..3] or UNINITIALIZED")
    assert value["shape"] == "int_interval"
    assert (value["min"], value["max"]) == (0, 3)
    assert value["may_be_uninitialized"] is True


def test_unknown_text_is_kept_raw():
    value = parse_value("{{ garbled mix of &{x; y} (origin: Misaligned) }}")
    assert value["shape"] == "pointer"
    assert parse_value("something new")["shape"] == "other"
