"""Coordinate the engine, shared state, and backend lifetime."""

from __future__ import annotations

from app_state import AppState
from download_engine import DownloadEngine
from startup_metrics import mark as mark_startup


class AppController:
    def __init__(self):
        mark_startup("app_state_init_begin")
        self.state = AppState()
        mark_startup("app_state_init_complete")
        self.engine = DownloadEngine(self.state)
        mark_startup("download_engine_init_complete")

    def run(self):
        self.engine.run()

    def close(self):
        self.engine.on_closing()

    def __getattr__(self, name):
        return getattr(self.engine, name)
