"""HandPaint: a small hand-painted texturing tool driven by CLI and MCP."""
__version__ = "0.1.11"


def shutdown(code: int = 0):
    """End a script that used HandPaint and bpy in-process: flush and exit with `code`, skipping bpy's
    exit handlers (they can turn a finished run into exit code 5). Scripts get this automatically at a
    normal exit; call it to end early."""
    from .runtime import shutdown as _s
    _s(code)
