"""Runs a tool in a background thread, so the window never freezes.

The tool talks to the window only through RunContext; this file turns those
calls into Qt signals that the window listens to.
"""
import traceback

from PySide6.QtCore import QThread, Signal

from core.base_tool import RunContext


class _ThreadContext(RunContext):
    def __init__(self, worker: "ToolWorker", dry_run: bool):
        self._worker = worker
        self.dry_run = dry_run

    def log(self, message: str):
        self._worker.log_line.emit(str(message))

    def progress(self, done: int, total: int):
        self._worker.progress.emit(int(done), int(total))

    @property
    def cancelled(self) -> bool:
        return self._worker.isInterruptionRequested()


class ToolWorker(QThread):
    log_line = Signal(str)
    progress = Signal(int, int)
    finished_with = Signal(str)  # "ok", "cancelled" or "error"

    def __init__(self, tool, values: dict, dry_run: bool):
        super().__init__()
        self.tool = tool
        self.values = values
        self.dry_run = dry_run

    def run(self):
        ctx = _ThreadContext(self, self.dry_run)
        try:
            self.tool.run(self.values, ctx)
            status = "cancelled" if ctx.cancelled else "ok"
        except Exception:
            self.log_line.emit(traceback.format_exc())
            status = "error"
        self.finished_with.emit(status)
