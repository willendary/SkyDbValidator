# -*- coding: utf-8 -*-
"""Generic configurable plugin supporting Shadow Replay & Simulation via profile JSON."""
from __future__ import annotations

import time
from typing import Any, Optional

from core.firebird import FirebirdManager
from core.models import DatabaseTarget, SystemProfile
from core.updater import UpdateEngine
from core.xml_parser import prepare_isql_script_for_item
from systems.base import ProgressCallback, SystemPlugin


class GenericPlugin(SystemPlugin):
    id = "generic"
    name = "Genérico (SQL Configurável)"
    description = "Executa checks SQL e cenários configurados no perfil JSON do sistema."
    supports_shadow_replay = True
    supports_origin_simulator = True

    def list_scenarios(self, profile: Optional[SystemProfile] = None) -> list[dict[str, str]]:
        if not profile:
            return []
        return [
            {
                "id": str(s.get("id", f"SCN_{i}")),
                "label": str(s.get("label", s.get("id", f"Cenário {i}"))),
            }
            for i, s in enumerate(profile.generic_scenarios, 1)
        ]

    def run_shadow_replay(
        self,
        fb_mgr: FirebirdManager,
        updater: UpdateEngine,
        db: DatabaseTarget,
        profile: SystemProfile,
        progress_cb: ProgressCallback = None,
    ) -> dict[str, Any]:
        t0 = time.time()
        checks = list(profile.generic_checks or [])
        if not checks:
            checks = [
                {
                    "id": "CHK_OBJETOS_SCHEMA",
                    "label": "Contagem de tabelas e procedures de usuário",
                    "sql_before": "SELECT COUNT(*) || '|' || (SELECT COUNT(*) FROM RDB$PROCEDURES WHERE COALESCE(RDB$SYSTEM_FLAG,0)=0) FROM RDB$RELATIONS WHERE COALESCE(RDB$SYSTEM_FLAG,0)=0;",
                    "sql_after": "",
                    "mode": "exact_match",
                }
            ]

        results: list[dict[str, Any]] = []
        divergent_count = 0

        with fb_mgr.disposable_copy(db, role="gen_shadow") as copy_path:
            if progress_cb:
                progress_cb("Executando checks na BASE ANTIGA...", 0.15)
            before_outputs: dict[str, list[str]] = {}
            for chk in checks:
                cid = str(chk.get("id", "CHK"))
                sql_b = str(chk.get("sql_before", "")).strip()
                before_outputs[cid] = fb_mgr.query_pipe(db, copy_path, sql_b) if sql_b else []

            if progress_cb:
                progress_cb("Aplicando atualização na cópia...", 0.45)
            up_rep = updater.apply_to_existing_copy(
                db=db,
                copy_path=copy_path,
                xml_path=profile.xml_path,
                target_version=profile.target_version,
                post_update_command=profile.post_update_command,
                post_update_sql=profile.post_update_sql,
                continue_on_error=True,
                ignore_already_exists=True,
                sync_generators=True,
                capture_diff=False,
            )

            if progress_cb:
                progress_cb("Executando checks na BASE NOVA...", 0.8)
            for chk in checks:
                cid = str(chk.get("id", "CHK"))
                label = str(chk.get("label", cid))
                sql_b = str(chk.get("sql_before", "")).strip()
                sql_a = str(chk.get("sql_after", "")).strip() or sql_b
                mode = str(chk.get("mode", "exact_match"))

                rows_b = before_outputs.get(cid, [])
                rows_a = fb_mgr.query_pipe(db, copy_path, sql_a) if sql_a else []

                if mode == "report_only":
                    status = "INFORMATIVO"
                elif rows_b == rows_a:
                    status = "IDÊNTICO"
                else:
                    status = "DIVERGENTE"
                    divergent_count += 1

                results.append(
                    {
                        "id": cid,
                        "label": label,
                        "mode": mode,
                        "status": status,
                        "rows_before": len(rows_b),
                        "rows_after": len(rows_a),
                        "sample_before": rows_b[:25],
                        "sample_after": rows_a[:25],
                    }
                )

        if progress_cb:
            progress_cb("Shadow Replay genérico concluído.", 1.0)

        return {
            "mode": "generic",
            "db_id": db.id,
            "db_label": db.label,
            "fb_version": db.fb_version,
            "update_verdict": up_rep.verdict,
            "checks": results,
            "divergent_count": divergent_count,
            "elapsed_s": round(time.time() - t0, 2),
        }

    def run_origin_simulator(
        self,
        fb_mgr: FirebirdManager,
        updater: UpdateEngine,
        db: DatabaseTarget,
        profile: SystemProfile,
        selected_scenarios: Optional[list[str]] = None,
        progress_cb: ProgressCallback = None,
    ) -> dict[str, Any]:
        t0 = time.time()
        all_scenarios = list(profile.generic_scenarios or [])
        if selected_scenarios:
            allowed = set(selected_scenarios)
            all_scenarios = [s for s in all_scenarios if str(s.get("id")) in allowed]

        if not all_scenarios:
            return {
                "mode": "generic",
                "db_id": db.id,
                "db_label": db.label,
                "fb_version": db.fb_version,
                "scenarios": [],
                "diff_count": 0,
                "elapsed_s": round(time.time() - t0, 2),
                "note": "Nenhum cenário genérico configurado neste perfil.",
            }

        old_outputs: dict[str, list[str]] = {}
        new_outputs: dict[str, list[str]] = {}

        with fb_mgr.disposable_copy(db, role="gen_sim_old") as old_copy:
            if progress_cb:
                progress_cb("Executando cenários na BASE ANTIGA...", 0.25)
            for s in all_scenarios:
                sid = str(s.get("id", "SCN"))
                setup_sql = str(s.get("setup_sql", "")).strip()
                if setup_sql:
                    rc, out, err = fb_mgr.run_isql(
                        db, old_copy, prepare_isql_script_for_item(setup_sql), bail=True
                    )
                    if fb_mgr.has_isql_error(rc, out, err):
                        raise RuntimeError(f"Erro setup BASE ANTIGA ({sid}):\n{out}\n{err}")
                measure_sql = str(s.get("measure_sql", "")).strip()
                old_outputs[sid] = fb_mgr.query_pipe(db, old_copy, measure_sql) if measure_sql else []

        with fb_mgr.disposable_copy(db, role="gen_sim_new") as new_copy:
            if progress_cb:
                progress_cb("Atualizando cópia para BASE NOVA...", 0.55)
            updater.apply_to_existing_copy(
                db=db,
                copy_path=new_copy,
                xml_path=profile.xml_path,
                target_version=profile.target_version,
                post_update_command=profile.post_update_command,
                post_update_sql=profile.post_update_sql,
                continue_on_error=True,
                ignore_already_exists=True,
                sync_generators=True,
                capture_diff=False,
            )
            if progress_cb:
                progress_cb("Executando cenários na BASE NOVA...", 0.85)
            for s in all_scenarios:
                sid = str(s.get("id", "SCN"))
                setup_sql = str(s.get("setup_sql", "")).strip()
                if setup_sql:
                    rc, out, err = fb_mgr.run_isql(
                        db, new_copy, prepare_isql_script_for_item(setup_sql), bail=True
                    )
                    if fb_mgr.has_isql_error(rc, out, err):
                        raise RuntimeError(f"Erro setup BASE NOVA ({sid}):\n{out}\n{err}")
                measure_sql = str(s.get("measure_sql", "")).strip()
                new_outputs[sid] = fb_mgr.query_pipe(db, new_copy, measure_sql) if measure_sql else []

        rows: list[dict[str, Any]] = []
        diff_count = 0
        for s in all_scenarios:
            sid = str(s.get("id", "SCN"))
            ro = old_outputs.get(sid, [])
            rn = new_outputs.get(sid, [])
            same = ro == rn
            if not same:
                diff_count += 1
            rows.append(
                {
                    "id": sid,
                    "label": str(s.get("label", sid)),
                    "status": "IDÊNTICO" if same else "DIFERENÇA",
                    "rows_old": len(ro),
                    "rows_new": len(rn),
                    "sample_old": ro[:25],
                    "sample_new": rn[:25],
                }
            )

        if progress_cb:
            progress_cb("Simulação genérica concluída.", 1.0)

        return {
            "mode": "generic",
            "db_id": db.id,
            "db_label": db.label,
            "fb_version": db.fb_version,
            "scenarios": rows,
            "diff_count": diff_count,
            "elapsed_s": round(time.time() - t0, 2),
        }
