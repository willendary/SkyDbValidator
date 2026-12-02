# -*- coding: utf-8 -*-
"""Data models for SkyDbValidator."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Optional


@dataclass
class FirebirdEngine:
    version: str
    isql_path: str
    gfix_path: str
    client_dir: str
    default_port: str = "3050"
    user: str = "SYSDBA"
    password: str = "masterkey"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "FirebirdEngine":
        return cls(
            version=str(data.get("version", "2.5")),
            isql_path=str(data.get("isql_path", "")),
            gfix_path=str(data.get("gfix_path", "")),
            client_dir=str(data.get("client_dir", "")),
            default_port=str(data.get("default_port", "3050")),
            user=str(data.get("user", "SYSDBA")),
            password=str(data.get("password", "masterkey")),
        )


@dataclass
class DatabaseTarget:
    id: str
    label: str
    source_fdb: str
    fb_version: str = "2.5"
    port: str = "3050"
    system_id: str = "financeiro"
    user: str = ""
    password: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "DatabaseTarget":
        return cls(
            id=str(data.get("id", "")),
            label=str(data.get("label", "")),
            source_fdb=str(data.get("source_fdb", "")),
            fb_version=str(data.get("fb_version", "2.5")),
            port=str(data.get("port", "3050")),
            system_id=str(data.get("system_id", "financeiro")),
            user=str(data.get("user", "")),
            password=str(data.get("password", "")),
        )


@dataclass
class SystemProfile:
    id: str
    name: str
    plugin: str = "generic"
    xml_path: str = ""
    post_update_command: str = ""
    post_update_sql: list[str] = field(default_factory=list)
    target_version: str = ""
    generic_checks: list[dict[str, Any]] = field(default_factory=list)
    generic_scenarios: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SystemProfile":
        return cls(
            id=str(data.get("id", "")),
            name=str(data.get("name", "")),
            plugin=str(data.get("plugin", "generic")),
            xml_path=str(data.get("xml_path", "")),
            post_update_command=str(data.get("post_update_command", "")),
            post_update_sql=list(data.get("post_update_sql", [])),
            target_version=str(data.get("target_version", "")),
            generic_checks=list(data.get("generic_checks", [])),
            generic_scenarios=list(data.get("generic_scenarios", [])),
        )


@dataclass
class XmlUpdateItem:
    major: int
    minor: int
    release: int
    item_id: int
    execorder: str
    sql: str

    @property
    def version_label(self) -> str:
        return f"{self.major}.{self.minor}.{self.release} #{self.item_id}"

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["version_label"] = self.version_label
        return d


@dataclass
class DbVersionInfo:
    has_ctrldb: bool = False
    major: int = 0
    minor: int = 0
    release: int = 0
    item_id: int = 0
    execorder: str = "0000000000000"
    pending_scripts: list[str] = field(default_factory=list)
    executed_scripts: list[str] = field(default_factory=list)

    @property
    def label(self) -> str:
        if not self.has_ctrldb:
            return "Sem CTRLDB (0.0.0 #0)"
        return f"{self.major}.{self.minor}.{self.release} #{self.item_id}"

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["label"] = self.label
        return d


@dataclass
class UpdateStepResult:
    execorder: str
    version_label: str
    status: str  # "OK" | "IGNORED" | "ERROR"
    duration_ms: float
    sql: str
    message: str = ""
    stdout: str = ""
    stderr: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class SchemaSnapshot:
    tables: list[str] = field(default_factory=list)
    views: list[str] = field(default_factory=list)
    columns: dict[str, str] = field(default_factory=dict)  # "TABLE.COL" -> type signature
    indices: dict[str, str] = field(default_factory=dict)  # index_name -> "TABLE|UNIQUE|..."
    procedures: dict[str, str] = field(default_factory=dict)  # proc_name -> "in:out|hash"
    triggers: dict[str, str] = field(default_factory=dict)  # trg_name -> "rel|type|inactive|hash"
    generators: list[str] = field(default_factory=list)
    ctrldb_version: Optional[DbVersionInfo] = None

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        if self.ctrldb_version is not None:
            d["ctrldb_version"] = self.ctrldb_version.to_dict()
        return d


@dataclass
class SchemaCategoryDiff:
    added: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    modified: list[dict[str, str]] = field(default_factory=list)

    @property
    def total(self) -> int:
        return len(self.added) + len(self.removed) + len(self.modified)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["total"] = self.total
        return d


@dataclass
class SchemaDiffReport:
    tables: SchemaCategoryDiff = field(default_factory=SchemaCategoryDiff)
    views: SchemaCategoryDiff = field(default_factory=SchemaCategoryDiff)
    columns: SchemaCategoryDiff = field(default_factory=SchemaCategoryDiff)
    indices: SchemaCategoryDiff = field(default_factory=SchemaCategoryDiff)
    procedures: SchemaCategoryDiff = field(default_factory=SchemaCategoryDiff)
    triggers: SchemaCategoryDiff = field(default_factory=SchemaCategoryDiff)
    generators: SchemaCategoryDiff = field(default_factory=SchemaCategoryDiff)
    scripts: SchemaCategoryDiff = field(default_factory=SchemaCategoryDiff)

    @property
    def total_changes(self) -> int:
        return (
            self.tables.total
            + self.views.total
            + self.columns.total
            + self.indices.total
            + self.procedures.total
            + self.triggers.total
            + self.generators.total
            + self.scripts.total
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "tables": self.tables.to_dict(),
            "views": self.views.to_dict(),
            "columns": self.columns.to_dict(),
            "indices": self.indices.to_dict(),
            "procedures": self.procedures.to_dict(),
            "triggers": self.triggers.to_dict(),
            "generators": self.generators.to_dict(),
            "scripts": self.scripts.to_dict(),
            "total_changes": self.total_changes,
        }


@dataclass
class PostHookResult:
    command: str = ""
    executed: bool = False
    returncode: int = 0
    duration_s: float = 0.0
    stdout: str = ""
    stderr: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class UpdateReport:
    db_id: str
    db_label: str
    fb_version: str
    xml_path: str
    version_before: dict[str, Any]
    version_after: dict[str, Any]
    pending_count: int
    ok_count: int
    ignored_count: int
    error_count: int
    steps: list[dict[str, Any]] = field(default_factory=list)
    post_hook: dict[str, Any] = field(default_factory=dict)
    post_sql_results: list[dict[str, Any]] = field(default_factory=list)
    schema_diff: dict[str, Any] = field(default_factory=dict)
    pending_scripts_after: list[str] = field(default_factory=list)
    verdict: str = "APROVADO"
    elapsed_s: float = 0.0
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ValidationRunReport:
    run_id: str
    created_at: str
    run_type: str  # "update" | "shadow_replay" | "origin_simulator" | "full"
    system_id: str
    db_id: str
    db_label: str
    fb_version: str
    verdict: str
    elapsed_s: float
    summary: dict[str, Any] = field(default_factory=dict)
    update_report: Optional[dict[str, Any]] = None
    shadow_report: Optional[dict[str, Any]] = None
    simulator_report: Optional[dict[str, Any]] = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ValidationRunReport":
        return cls(
            run_id=str(data.get("run_id", "")),
            created_at=str(data.get("created_at", "")),
            run_type=str(data.get("run_type", "full")),
            system_id=str(data.get("system_id", "financeiro")),
            db_id=str(data.get("db_id", "")),
            db_label=str(data.get("db_label", "")),
            fb_version=str(data.get("fb_version", "")),
            verdict=str(data.get("verdict", "DESCONHECIDO")),
            elapsed_s=float(data.get("elapsed_s", 0.0)),
            summary=dict(data.get("summary", {})),
            update_report=data.get("update_report"),
            shadow_report=data.get("shadow_report"),
            simulator_report=data.get("simulator_report"),
        )
