# -*- coding: utf-8 -*-
"""Configuration and profile loading/saving for SkyDbValidator."""
from __future__ import annotations

import json
import os
import pathlib
import tempfile
from dataclasses import dataclass, field
from typing import Any

from core.models import DatabaseTarget, FirebirdEngine, SystemProfile

PROJECT_ROOT = pathlib.Path(__file__).resolve().parent.parent


@dataclass
class AppConfig:
    temp_dir: str
    engines: dict[str, FirebirdEngine] = field(default_factory=dict)
    systems: dict[str, SystemProfile] = field(default_factory=dict)
    databases: list[DatabaseTarget] = field(default_factory=list)
    config_path: str = ""
    is_example: bool = False

    def get_engine(self, fb_version: str) -> FirebirdEngine:
        if fb_version in self.engines:
            return self.engines[fb_version]
        raise KeyError(f"Motor Firebird '{fb_version}' não configurado.")

    def get_database(self, db_id: str) -> DatabaseTarget:
        for db in self.databases:
            if db.id == db_id:
                return db
        raise KeyError(f"Banco '{db_id}' não encontrado na configuração.")

    def get_system(self, system_id: str) -> SystemProfile:
        if system_id in self.systems:
            return self.systems[system_id]
        raise KeyError(f"Perfil de sistema '{system_id}' não encontrado.")

    def to_dict(self) -> dict[str, Any]:
        return {
            "temp_dir": self.temp_dir,
            "engines": {k: v.to_dict() for k, v in self.engines.items()},
            "systems": {k: v.to_dict() for k, v in self.systems.items()},
            "databases": [d.to_dict() for d in self.databases],
        }

    @classmethod
    def from_dict(
        cls,
        data: dict[str, Any],
        config_path: str = "",
        is_example: bool = False,
    ) -> "AppConfig":
        default_tmp = str(pathlib.Path(tempfile.gettempdir()) / "skydbval")
        engines = {
            k: FirebirdEngine.from_dict({**v, "version": v.get("version", k)})
            for k, v in data.get("engines", {}).items()
        }
        systems = {
            k: SystemProfile.from_dict({**v, "id": v.get("id", k)})
            for k, v in data.get("systems", {}).items()
        }
        databases = [DatabaseTarget.from_dict(d) for d in data.get("databases", [])]
        return cls(
            temp_dir=str(data.get("temp_dir") or default_tmp),
            engines=engines,
            systems=systems,
            databases=databases,
            config_path=config_path,
            is_example=is_example,
        )


def resolve_config_path(base_dir: pathlib.Path | None = None) -> tuple[pathlib.Path, bool]:
    root = base_dir or PROJECT_ROOT
    env_cfg = os.environ.get("SKYDBVAL_CONFIG", "").strip()
    if env_cfg:
        p = pathlib.Path(env_cfg)
        if p.exists():
            return p, False

    local_p = root / "config.local.json"
    if local_p.exists():
        return local_p, False

    example_p = root / "config.example.json"
    return example_p, True


def load_config(base_dir: pathlib.Path | None = None) -> AppConfig:
    path, is_example = resolve_config_path(base_dir)
    if not path.exists():
        return AppConfig(
            temp_dir=str(pathlib.Path(tempfile.gettempdir()) / "skydbval"),
            config_path=str((base_dir or PROJECT_ROOT) / "config.local.json"),
            is_example=True,
        )
    raw = json.loads(path.read_text(encoding="utf-8"))
    return AppConfig.from_dict(raw, config_path=str(path), is_example=is_example)


def save_local_config(config: AppConfig, base_dir: pathlib.Path | None = None) -> pathlib.Path:
    root = base_dir or PROJECT_ROOT
    target = root / "config.local.json"
    target.write_text(
        json.dumps(config.to_dict(), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    config.config_path = str(target)
    config.is_example = False
    return target


def validate_engine_paths(engine: FirebirdEngine) -> dict[str, bool]:
    fbclient = pathlib.Path(engine.client_dir) / "fbclient.dll" if engine.client_dir else pathlib.Path("")
    return {
        "isql": bool(engine.isql_path) and pathlib.Path(engine.isql_path).is_file(),
        "gfix": bool(engine.gfix_path) and pathlib.Path(engine.gfix_path).is_file(),
        "fbclient": bool(engine.client_dir) and fbclient.is_file(),
    }


def validate_database_target(db: DatabaseTarget) -> bool:
    return bool(db.source_fdb) and pathlib.Path(db.source_fdb).is_file()
