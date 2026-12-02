# -*- coding: utf-8 -*-
"""Database version update engine with step-by-step auditing and structural diff."""
from __future__ import annotations

import pathlib
import re
import shlex
import subprocess
import time
from typing import Callable, Optional

from core.firebird import FirebirdManager
from core.models import (
    DatabaseTarget,
    DbVersionInfo,
    PostHookResult,
    SchemaSnapshot,
    UpdateReport,
    UpdateStepResult,
    XmlUpdateItem,
)
from core.schema_diff import capture_schema_snapshot, compute_schema_diff
from core.xml_parser import (
    filter_pending_items,
    parse_sky_xml,
    prepare_isql_script_for_item,
)

ProgressCallback = Optional[Callable[[str, float], None]]

_BENIGN_ERROR_PATTERNS = [
    re.compile(r"already exists", re.IGNORECASE),
    re.compile(r"attempt to store duplicate value", re.IGNORECASE),
    re.compile(r"violation of PRIMARY or UNIQUE KEY constraint", re.IGNORECASE),
    re.compile(r"Column .* already exists", re.IGNORECASE),
    re.compile(r"Table .* already exists", re.IGNORECASE),
    re.compile(r"Procedure .* already exists", re.IGNORECASE),
    re.compile(r"Trigger .* already exists", re.IGNORECASE),
    re.compile(r"Index .* already exists", re.IGNORECASE),
    re.compile(r"Generator .* already exists", re.IGNORECASE),
]


def classify_isql_failure(stdout: str, stderr: str, ignore_already_exists: bool) -> tuple[bool, str]:
    combined = f"{stderr}\n{stdout}".strip()
    lines = [ln.strip() for ln in combined.splitlines() if ln.strip()]
    summary = " | ".join(lines[:4]) if lines else "Erro desconhecido no isql."
    if ignore_already_exists:
        for pat in _BENIGN_ERROR_PATTERNS:
            if pat.search(combined):
                return True, f"Ignorado (já existente/duplicado): {summary}"
    return False, summary


def sync_codigo_generators(fb_mgr: FirebirdManager, db: DatabaseTarget, copy_path: pathlib.Path) -> list[str]:
    """Advance any `CODIGO<TABLE>` generator that lags behind MAX(CODIGO) on its matching table."""
    rows = fb_mgr.query_pipe(
        db,
        copy_path,
        """
        SELECT TRIM(G.RDB$GENERATOR_NAME) || '|' || TRIM(RF.RDB$RELATION_NAME)
        FROM RDB$GENERATORS G
        JOIN RDB$RELATION_FIELDS RF
          ON 'CODIGO' || TRIM(RF.RDB$RELATION_NAME) = TRIM(G.RDB$GENERATOR_NAME)
         AND TRIM(RF.RDB$FIELD_NAME) = 'CODIGO'
        WHERE COALESCE(G.RDB$SYSTEM_FLAG, 0) = 0
          AND G.RDB$GENERATOR_NAME STARTING WITH 'CODIGO'
        ORDER BY 1;
        """,
    )
    adjusted: list[str] = []
    if not rows:
        return adjusted

    blocks = ["SET TERM ^ ;", "EXECUTE BLOCK RETURNS (INFO VARCHAR(120)) AS", "  DECLARE VARIABLE V_MAX BIGINT;", "  DECLARE VARIABLE V_GEN BIGINT;", "BEGIN"]
    for row in rows:
        parts = row.split("|", 1)
        if len(parts) != 2:
            continue
        gen_name, rel_name = parts[0], parts[1]
        blocks.append(
            f"  SELECT COALESCE(MAX(CODIGO), 0) FROM {rel_name} INTO :V_MAX;\n"
            f"  V_GEN = GEN_ID({gen_name}, 0);\n"
            f"  IF (:V_GEN < :V_MAX) THEN BEGIN\n"
            f"    EXECUTE STATEMENT 'SET GENERATOR {gen_name} TO ' || :V_MAX;\n"
            f"    INFO = '{gen_name}:' || :V_GEN || '->' || :V_MAX;\n"
            f"    SUSPEND;\n"
            f"  END"
        )
    blocks.extend(["END^", "SET TERM ; ^", "COMMIT;", "EXIT;"])
    rc, out, err = fb_mgr.run_isql(db, copy_path, "\n".join(blocks) + "\n", bail=True)
    if not fb_mgr.has_isql_error(rc, out, err):
        for ln in out.splitlines():
            s = ln.strip()
            if s and not s.startswith("INFO") and not s.startswith("==="):
                adjusted.append(s)
    return adjusted


class UpdateEngine:
    """Executes Sky XML updates, optional post-SQL and post-update commands, and computes schema diffs."""

    def __init__(self, fb_mgr: FirebirdManager):
        self.fb_mgr = fb_mgr

    def preview_pending(
        self,
        db: DatabaseTarget,
        xml_path: str | pathlib.Path,
        target_version: str | None = None,
    ) -> tuple[DbVersionInfo, list[XmlUpdateItem]]:
        all_items = parse_sky_xml(xml_path)
        with self.fb_mgr.disposable_copy(db, role="inspect") as copy_path:
            ver = self.fb_mgr.read_ctrldb_info(db, copy_path)
        pending = filter_pending_items(all_items, ver.execorder, target_version=target_version)
        return ver, pending

    def _run_post_hook(
        self,
        db: DatabaseTarget,
        copy_path: pathlib.Path,
        command_template: str,
    ) -> PostHookResult:
        if not command_template.strip():
            return PostHookResult(executed=False)

        engine, port, _, _ = self.fb_mgr.get_engine_and_creds(db)
        fbclient = str(pathlib.Path(engine.client_dir) / "fbclient.dll")
        rendered = (
            command_template.replace("{port}", str(port))
            .replace("{fdb}", str(copy_path))
            .replace("{fbclient}", fbclient)
            .replace("{client_dir}", engine.client_dir)
        )
        args = [a.strip('"') for a in shlex.split(rendered, posix=False)]

        import os

        env = os.environ.copy()
        if engine.client_dir:
            env["PATH"] = f"{engine.client_dir};{env.get('PATH', '')}"

        t0 = time.time()
        proc = subprocess.run(
            args,
            env=env,
            encoding="cp1252",
            errors="replace",
            capture_output=True,
            timeout=600,
        )
        return PostHookResult(
            command=rendered,
            executed=True,
            returncode=proc.returncode,
            duration_s=round(time.time() - t0, 2),
            stdout=(proc.stdout or "").strip(),
            stderr=(proc.stderr or "").strip(),
        )

    def apply_to_existing_copy(
        self,
        db: DatabaseTarget,
        copy_path: str | pathlib.Path,
        xml_path: str | pathlib.Path | None = None,
        target_version: str | None = None,
        post_update_command: str = "",
        post_update_sql: list[str] | None = None,
        continue_on_error: bool = True,
        ignore_already_exists: bool = True,
        sync_generators: bool = True,
        update_ctrldb: bool = True,
        capture_diff: bool = True,
        progress_cb: ProgressCallback = None,
    ) -> UpdateReport:
        t0 = time.time()
        target_copy = self.fb_mgr.assert_is_disposable_copy(copy_path, db.source_fdb)
        notes: list[str] = []

        if progress_cb:
            progress_cb("Capturando snapshot estrutural BEFORE...", 0.08)

        if capture_diff:
            before_snap = capture_schema_snapshot(self.fb_mgr, db, target_copy)
            ver_before = before_snap.ctrldb_version or DbVersionInfo()
        else:
            ver_before = self.fb_mgr.read_ctrldb_info(db, target_copy)
            before_snap = SchemaSnapshot(ctrldb_version=ver_before)

        if sync_generators:
            adjusted = sync_codigo_generators(self.fb_mgr, db, target_copy)
            if adjusted:
                notes.append(f"Generators sincronizados: {', '.join(adjusted)}")

        pending: list[XmlUpdateItem] = []
        xml_str = str(xml_path).strip() if xml_path else ""
        if xml_str:
            xml_file = pathlib.Path(xml_str)
            if not xml_file.is_file():
                raise FileNotFoundError(f"Arquivo XML não encontrado: {xml_file}")
            all_items = parse_sky_xml(xml_file)
            pending = filter_pending_items(all_items, ver_before.execorder, target_version=target_version)

        steps: list[UpdateStepResult] = []
        ok_count = 0
        ignored_count = 0
        error_count = 0
        last_good_item: XmlUpdateItem | None = None

        total_items = max(len(pending), 1)
        for idx, item in enumerate(pending, 1):
            if progress_cb:
                pct = 0.12 + 0.58 * (idx / total_items)
                progress_cb(f"Executando XML {idx}/{len(pending)} ({item.version_label})...", pct)

            t_item = time.time()
            script = prepare_isql_script_for_item(item.sql)
            rc, out, err = self.fb_mgr.run_isql(db, target_copy, script, bail=True, timeout=300)
            dur_ms = round((time.time() - t_item) * 1000.0, 1)

            if self.fb_mgr.has_isql_error(rc, out, err):
                benign, msg = classify_isql_failure(out, err, ignore_already_exists)
                if benign:
                    status = "IGNORED"
                    ignored_count += 1
                    last_good_item = item
                else:
                    status = "ERROR"
                    error_count += 1
            else:
                status = "OK"
                msg = "Aplicado com sucesso."
                ok_count += 1
                last_good_item = item

            steps.append(
                UpdateStepResult(
                    execorder=item.execorder,
                    version_label=item.version_label,
                    status=status,
                    duration_ms=dur_ms,
                    sql=item.sql,
                    message=msg,
                    stdout=out.strip()[:2000],
                    stderr=err.strip()[:2000],
                )
            )

            if update_ctrldb and ver_before.has_ctrldb and last_good_item is item:
                self.fb_mgr.write_ctrldb_version(
                    db, target_copy, item.major, item.minor, item.release, item.item_id
                )

            if status == "ERROR" and not continue_on_error:
                notes.append(f"Execução interrompida em {item.version_label} devido a erro fatal.")
                break

        # Optional post-update SQL snippets
        post_sql_results: list[dict] = []
        for idx, raw_sql in enumerate(post_update_sql or [], 1):
            sql_txt = (raw_sql or "").strip()
            if not sql_txt:
                continue
            script = prepare_isql_script_for_item(sql_txt)
            rc, out, err = self.fb_mgr.run_isql(db, target_copy, script, bail=True, timeout=300)
            failed = self.fb_mgr.has_isql_error(rc, out, err)
            if failed:
                error_count += 1
            post_sql_results.append(
                {
                    "index": idx,
                    "sql": sql_txt,
                    "status": "ERROR" if failed else "OK",
                    "stderr": err.strip()[:1500],
                    "stdout": out.strip()[:1500],
                }
            )

        # Optional post-update command (e.g., Delphi proc/script updater executable)
        if progress_cb and post_update_command.strip():
            progress_cb("Executando hook pós-atualização...", 0.78)
        post_hook = self._run_post_hook(db, target_copy, post_update_command)

        if progress_cb:
            progress_cb("Capturando snapshot estrutural AFTER e calculando diff...", 0.9)

        if capture_diff:
            after_snap = capture_schema_snapshot(self.fb_mgr, db, target_copy)
            ver_after = after_snap.ctrldb_version or DbVersionInfo()
            schema_diff = compute_schema_diff(before_snap, after_snap).to_dict()
        else:
            ver_after = self.fb_mgr.read_ctrldb_info(db, target_copy)
            schema_diff = {}

        if error_count > 0 or (post_hook.executed and post_hook.returncode != 0):
            verdict = "FALHOU"
        elif ignored_count > 0 or len(ver_after.pending_scripts) > 0:
            verdict = "APROVADO_COM_ALERTAS"
        else:
            verdict = "APROVADO"

        if progress_cb:
            progress_cb("Atualização concluída.", 1.0)

        return UpdateReport(
            db_id=db.id,
            db_label=db.label,
            fb_version=db.fb_version,
            xml_path=xml_str,
            version_before=ver_before.to_dict(),
            version_after=ver_after.to_dict(),
            pending_count=len(pending),
            ok_count=ok_count,
            ignored_count=ignored_count,
            error_count=error_count,
            steps=[s.to_dict() for s in steps],
            post_hook=post_hook.to_dict(),
            post_sql_results=post_sql_results,
            schema_diff=schema_diff,
            pending_scripts_after=list(ver_after.pending_scripts),
            verdict=verdict,
            elapsed_s=round(time.time() - t0, 2),
            notes=notes,
        )

    def run_standalone_update(
        self,
        db: DatabaseTarget,
        xml_path: str | pathlib.Path | None = None,
        target_version: str | None = None,
        post_update_command: str = "",
        post_update_sql: list[str] | None = None,
        continue_on_error: bool = True,
        ignore_already_exists: bool = True,
        sync_generators: bool = True,
        update_ctrldb: bool = True,
        capture_diff: bool = True,
        progress_cb: ProgressCallback = None,
    ) -> UpdateReport:
        with self.fb_mgr.disposable_copy(db, role="update") as copy_path:
            return self.apply_to_existing_copy(
                db=db,
                copy_path=copy_path,
                xml_path=xml_path,
                target_version=target_version,
                post_update_command=post_update_command,
                post_update_sql=post_update_sql,
                continue_on_error=continue_on_error,
                ignore_already_exists=ignore_already_exists,
                sync_generators=sync_generators,
                update_ctrldb=update_ctrldb,
                capture_diff=capture_diff,
                progress_cb=progress_cb,
            )
