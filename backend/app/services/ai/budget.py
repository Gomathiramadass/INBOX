"""Daily request budget for online AI providers.

Counts Gemini HTTP attempts in a tiny JSON file so a runaway loop cannot burn
through the free tier. The file lives under `instance/` by default and the
limit comes from `GEMINI_DAILY_BUDGET` (default 80).

This module never reads or logs the API key.
"""
from __future__ import annotations

import json
import os
import tempfile
from datetime import date

DEFAULT_BUDGET = 80


def _budget_file() -> str:
    override = os.environ.get("GEMINI_USAGE_FILE")
    if override:
        return override

    try:
        from flask import current_app

        if current_app:
            return os.path.join(current_app.instance_path, "gemini_usage.json")
    except Exception:
        pass

    backend_dir = os.path.dirname(
        os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    )
    return os.path.join(backend_dir, "instance", "gemini_usage.json")


def daily_budget() -> int:
    raw = os.environ.get("GEMINI_DAILY_BUDGET", str(DEFAULT_BUDGET))
    try:
        return max(1, int(raw))
    except (TypeError, ValueError):
        return DEFAULT_BUDGET


def _read(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(path: str, data: dict) -> None:
    directory = os.path.dirname(path) or "."
    os.makedirs(directory, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=directory, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            try:
                os.unlink(tmp)
            except OSError:
                pass


def used_today() -> int:
    data = _read(_budget_file())
    if data.get("date") != date.today().isoformat():
        return 0
    try:
        return int(data.get("calls", 0) or 0)
    except (TypeError, ValueError):
        return 0


def reserve_call() -> bool:
    """Reserve one call for today. False means the budget is exhausted."""
    path = _budget_file()
    today = date.today().isoformat()
    data = _read(path)
    calls = 0
    if data.get("date") == today:
        try:
            calls = int(data.get("calls", 0) or 0)
        except (TypeError, ValueError):
            calls = 0

    if calls >= daily_budget():
        return False

    _write(path, {"date": today, "calls": calls + 1})
    return True
