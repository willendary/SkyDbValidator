# -*- coding: utf-8 -*-
"""Persistent JSON storage for validation runs."""
from __future__ import annotations

import json
import pathlib
import re
from datetime import datetime, timezone
from typing import Optional

from core.models import ValidationRunReport


class RunStorage:
    def __init__(self, runs_dir: str | pathlib.Path):
        self.runs_dir = pathlib.Path(runs_dir)
        self.runs_dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def new_run_id(run_type: str, db_id: str) -> str:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        safe_type = re.sub(r"[^A-Za-z0-9_-]", "_", run_type)
        safe_db = re.sub(r"[^A-Za-z0-9_-]", "_", db_id)
        return f"{ts}_{safe_type}_{safe_db}"

    @staticmethod
    def now_iso() -> str:
        return datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M:%S")

    def save_run(self, report: ValidationRunReport) -> pathlib.Path:
        self.runs_dir.mkdir(parents=True, exist_ok=True)
        path = self.runs_dir / f"{report.run_id}.json"
        path.write_text(
            json.dumps(report.to_dict(), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        return path

    def list_runs(self) -> list[dict]:
        if not self.runs_dir.exists():
            return []
        entries: list[dict] = []
        for p in sorted(self.runs_dir.glob("*.json"), reverse=True):
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                entries.append(
                    {
                        "run_id": data.get("run_id", p.stem),
                        "created_at": data.get("created_at", ""),
                        "run_type": data.get("run_type", ""),
                        "system_id": data.get("system_id", ""),
                        "db_id": data.get("db_id", ""),
                        "db_label": data.get("db_label", ""),
                        "fb_version": data.get("fb_version", ""),
                        "verdict": data.get("verdict", ""),
                        "elapsed_s": data.get("elapsed_s", 0.0),
                        "summary": data.get("summary", {}),
                    }
                )
            except Exception:
                continue
        return entries

    def load_run(self, run_id: str) -> Optional[ValidationRunReport]:
        safe = pathlib.Path(run_id).name
        path = self.runs_dir / f"{safe}.json"
        if not path.is_file():
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        return ValidationRunReport.from_dict(data)

    def delete_run(self, run_id: str) -> bool:
        safe = pathlib.Path(run_id).name
        path = self.runs_dir / f"{safe}.json"
        if path.is_file():
            path.unlink()
            return True
        return False
