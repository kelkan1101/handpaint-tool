"""Process exit when bpy (Blender as a Python module) is loaded in the same process.

bpy's own exit handlers can end the process with a non-zero code (5 has been seen on Windows) or print
"Error: Not freed memory blocks ..." after all the work is written. HandPaint leaves without them:

- the `hp` command does it itself;
- a script that imports HandPaint and uses bpy in-process gets the same automatically: once bpy is
  loaded, an exit handler ends the process with the script's own exit code (0 when it ran to the end,
  1 after an uncaught exception, the number given to sys.exit) before bpy's handlers run;
- `handpaint.shutdown(code)` does it on demand, for example at the end of a script.

Set HP_KEEP_BPY_EXIT=1 to keep bpy's normal exit (for debugging Blender itself).
"""
from __future__ import annotations

import atexit
import os
import sys

_state = {"installed": False, "code": 0}


def shutdown(code: int = 0):
    """Flush, close stdout/stderr and end the process now with `code`, skipping bpy's exit handlers."""
    try:
        sys.stdout.flush()
        sys.stderr.flush()
    except Exception:  # noqa: BLE001
        pass
    try:
        null = os.open(os.devnull, os.O_WRONLY)
        os.dup2(null, 1)
        os.dup2(null, 2)
    except OSError:
        pass
    os._exit(int(code) if isinstance(code, int) else (0 if code is None else 1))


def _code_of(arg) -> int:
    if arg is None:
        return 0
    if isinstance(arg, int):
        return arg
    try:
        sys.stderr.write(f"{arg}\n")   # sys.exit("message") prints the message and exits with 1
    except Exception:  # noqa: BLE001
        pass
    return 1


def install_clean_exit():
    """Called when bpy is imported through HandPaint. Idempotent."""
    if _state["installed"] or os.environ.get("HP_KEEP_BPY_EXIT") == "1":
        return
    _state["installed"] = True

    real_exit = sys.exit

    def _exit(arg=None):
        _state["code"] = _code_of(arg) if not isinstance(arg, str) else 1
        real_exit(arg)

    sys.exit = _exit

    real_hook = sys.excepthook

    def _hook(tp, val, tb):
        if not issubclass(tp, SystemExit):
            _state["code"] = 130 if issubclass(tp, KeyboardInterrupt) else 1
        real_hook(tp, val, tb)

    sys.excepthook = _hook
    # registered after `import bpy`, so it runs before bpy's own handlers (atexit is last-in, first-out)
    atexit.register(lambda: shutdown(_state["code"]))
