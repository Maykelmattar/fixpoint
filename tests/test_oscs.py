from fixpoint.oscs import read_project

MAKEFILE = """\
MACHDEP = x86_32

CPPFLAGS    += \\
  -I../include \\
  -DFOO

FCFLAGS     += \\
  -add-symbolic-path=..:. \\
  -kernel-warn-key annot:missing-spec=abort \\

EVAFLAGS    += \\
  -eva-warn-key builtins:missing-spec=abort \\
  -eva-no-alloc-returns-null \\
  -main eva_main \\

TARGETS = demo.eva

demo.parse: \\
  ../src/demo.c \\
  stubs.c \\

demo.parse: CPPFLAGS += -DDEMO

# per-run settings of a previous benchmark: must not leak into the spec
demo.eva: EVAFLAGS += -eva-slevel 100 -report-csv /somewhere/else.csv
"""


def test_reads_parse_setup_and_ignores_eva_rules(tmp_path):
    project = tmp_path / "demo"
    (project / ".frama-c").mkdir(parents=True)
    (project / ".frama-c" / "GNUmakefile").write_text(MAKEFILE)

    [spec] = read_project(project)

    assert spec["name"] == "demo/demo"
    assert spec["machdep"] == "x86_32"
    assert spec["main"] == "eva_main"
    assert spec["sources"] == [str(project / "src" / "demo.c"), str(project / ".frama-c" / "stubs.c")]
    assert spec["cpp_args"] == [f"-I{project / 'include'}", "-DFOO", "-DDEMO"]
    assert spec["eva_args"] == ["-eva-precision", "1", "-eva-no-alloc-returns-null"]


def test_expands_wildcards_and_keeps_include_path_headers(tmp_path):
    project = tmp_path / "lib"
    (project / ".frama-c").mkdir(parents=True)
    for name in ("b.c", "a.c"):
        (project / name).write_text("")
    (project / ".frama-c" / "GNUmakefile").write_text(
        "CPPFLAGS += -include__fc_builtin.h -I../inc -I ..\n"
        "lib.parse: \\\n  $(sort $(wildcard ../*.c)) \\\n  $(FRAMAC_SHARE)/libc/string.c \\\n\n"
    )

    [spec] = read_project(project)

    assert spec["sources"] == [str(project / "a.c"), str(project / "b.c"), "$(FRAMAC_SHARE)/libc/string.c"]
    assert spec["cpp_args"] == ["-include__fc_builtin.h", f"-I{project / 'inc'}", f"-I{project}"]


def test_expands_makefile_variables_in_sources(tmp_path):
    project = tmp_path / "lib"
    (project / ".frama-c").mkdir(parents=True)
    (project / "a.c").write_text("")
    (project / ".frama-c" / "GNUmakefile").write_text(
        "SRCS := \\\n  ../a.c \\\n  stubs.c \\\n\n"
        "mkfile_path := $(abspath $(firstword $(MAKEFILE_LIST))/../..)\n"
        "CPPFLAGS += -ffile-prefix-map=$(mkfile_path)=.\n"
        "lib-tcp.parse: CPPFLAGS += -DTCP\n"
        "lib-tcp.parse: $(SRCS)\n"
    )

    [spec] = read_project(project)

    assert spec["name"] == "lib/lib-tcp"
    assert spec["sources"] == [str(project / "a.c"), str(project / ".frama-c" / "stubs.c")]
    assert spec["cpp_args"] == ["-ffile-prefix-map=$(mkfile_path)=.", "-DTCP"]


def test_imports_only_listed_targets(tmp_path):
    project = tmp_path / "lib"
    (project / ".frama-c").mkdir(parents=True)
    (project / ".frama-c" / "GNUmakefile").write_text(
        "TARGETS = lib-format.eva \\\n  # lib-misc.eva\n\n"
        "lib-format.parse: stubs.c\n"
        "lib-misc.parse: stubs.c\n"
        "lib-tcp.parse: stubs.c\n"
    )

    assert [spec["name"] for spec in read_project(project)] == ["lib/lib-format"]
