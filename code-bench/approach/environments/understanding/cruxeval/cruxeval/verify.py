# /// script
# dependencies = []
# ///
"""Run one CRUXEval check program, as upstream's evaluation/utils_execute.py does.

Takes a JSON payload path (`argv[1]`, holding `{"program": ...}`) and a timeout in
seconds (`argv[2]`), and prints `{"passed": bool}`. The program runs in a child
process with human-eval's reliability guard, its IO swallowed, under the timeout.
"""

import contextlib
import faulthandler
import io
import json
import multiprocessing
import os
import signal
import sys
import tempfile
from pathlib import Path


class TimeoutException(Exception):
    pass


class WriteOnlyStringIO(io.StringIO):
    def read(self, *args, **kwargs):
        raise OSError

    def readline(self, *args, **kwargs):
        raise OSError

    def readlines(self, *args, **kwargs):
        raise OSError

    def readable(self, *args, **kwargs):
        return False


class redirect_stdin(contextlib._RedirectStream):  # type: ignore[type-arg]
    _stream = "stdin"


@contextlib.contextmanager
def time_limit(seconds: float):
    def signal_handler(signum, frame):
        raise TimeoutException("Timed out!")

    signal.setitimer(signal.ITIMER_REAL, seconds)
    signal.signal(signal.SIGALRM, signal_handler)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)


@contextlib.contextmanager
def swallow_io():
    stream = WriteOnlyStringIO()
    with contextlib.redirect_stdout(stream), contextlib.redirect_stderr(stream), redirect_stdin(stream):
        yield


def reliability_guard() -> None:
    """human-eval's guard: disable destructive functions in the check process."""
    faulthandler.disable()

    import builtins
    import shutil
    import subprocess

    builtins.exit = None
    builtins.quit = None
    os.environ["OMP_NUM_THREADS"] = "1"
    for name in (
        "kill", "system", "putenv", "remove", "removedirs", "rmdir", "fchdir", "setuid", "fork",
        "forkpty", "killpg", "rename", "renames", "truncate", "replace", "unlink", "fchmod",
        "fchown", "chmod", "chown", "chroot", "lchflags", "lchmod", "lchown", "getcwd", "chdir",
    ):
        setattr(os, name, None)
    shutil.rmtree = None
    shutil.move = None
    shutil.chown = None
    subprocess.Popen = None
    builtins.help = None
    for module in ("ipdb", "joblib", "resource", "psutil", "tkinter"):
        sys.modules[module] = None


def unsafe_execute(program: str, result, timeout: float) -> None:
    import shutil

    with tempfile.TemporaryDirectory() as workdir:
        rmtree, rmdir, chdir = shutil.rmtree, os.rmdir, os.chdir
        os.chdir(workdir)
        reliability_guard()
        try:
            with swallow_io(), time_limit(timeout):
                exec(program, {})
            result.append("passed")
        except TimeoutException:
            result.append("timed out")
        except BaseException as error:
            result.append(f"failed: {error}")
        # Restored so the temporary directory can be cleaned up.
        shutil.rmtree, os.rmdir, os.chdir = rmtree, rmdir, chdir


def main() -> None:
    payload_path = Path(sys.argv[1])
    timeout = float(sys.argv[2])
    program = json.loads(payload_path.read_text())["program"]
    payload_path.unlink()

    manager = multiprocessing.Manager()
    result = manager.list()
    process = multiprocessing.Process(target=unsafe_execute, args=(program, result, timeout))
    process.start()
    process.join(timeout=timeout + 1)
    if process.is_alive():
        process.kill()
    outcome = result[0] if result else "timed out"
    print(json.dumps({"passed": outcome == "passed", "outcome": outcome[:200]}))


if __name__ == "__main__":
    main()
