# -*- coding: utf-8 -*-
"""High-level validation orchestrator shared by Streamlit UI and CLI."""
from __future__ import annotations

import pathlib
import time
from typing import Any, Callable, Optional

from core.config import AppConfig, PROJECT_ROOT
from core.firebird import FirebirdManager
from core.models import DatabaseTarget, SystemProfile, ValidationRunReport
from core.storage import RunStorage
from core.updater import UpdateEngine
from systems.base import PluginRegistry

ProgressCallback = Optional[Callable[[str, float], None]]


def compute_overall_verdict(
    update_dict: Optional[dict[str, Any]] = None,
    shadow_dict: Optional[dict[str, Any]] = None,
    sim_dict: Optional[dict[str, Any]] = None,
) -> str:
    verdicts: list[str] = []
    if update_dict:
        verdicts.append(str(update_dict.get("verdict", "APROVADO")))
    if shadow_dict:
        if shadow_dict.get("mode") == "generic":
            divs = int(shadow_dict.get("divergent_count", 0))
            if shadow_dict.get("update_verdict") == "FALHOU":
                verdicts.append("FALHOU")
            elif divs > 0:
                verdicts.append("APROVADO_COM_ALERTAS")
            else:
                verdicts.append("APROVADO")
        else:
            diffs = shadow_dict.get("diffs") or {}
            total_real = int(diffs.get("total_real_diffs", 0))
            if shadow_dict.get("update_verdict") == "FALHOU" or total_real > 0:
                verdicts.append("APROVADO_COM_ALERTAS" if shadow_dict.get("update_verdict") != "FALHOU" else "FALHOU")
            else:
                verdicts.append("APROVADO")
    if sim_dict:
        if sim_dict.get("mode") == "generic":
            diffs = int(sim_dict.get("diff_count", 0))
            verdicts.append("APROVADO_COM_ALERTAS" if diffs > 0 else "APROVADO")
        else:
            attention = sim_dict.get("attention_count")
            if attention is None:
                attention = int(sim_dict.get("diff_non_2027_count", 0))
            verdicts.append("APROVADO_COM_ALERTAS" if int(attention) > 0 else "APROVADO")

    if "FALHOU" in verdicts:
        return "FALHOU"
    if "APROVADO_COM_ALERTAS" in verdicts:
        return "APROVADO_COM_ALERTAS"
    return "APROVADO"


def execute_validation_pipeline(
    cfg: AppConfig,
    db: DatabaseTarget,
    profile: SystemProfile,
    run_update: bool = True,
    run_shadow: bool = True,
    run_simulator: bool = True,
    target_version: str = "",
    xml_override: str = "",
    continue_on_error: bool = True,
    ignore_already_exists: bool = True,
    sync_generators: bool = True,
    run_post_hook: bool = True,
    selected_scenarios: Optional[list[str]] = None,
    runs_dir: Optional[pathlib.Path] = None,
    progress_cb: ProgressCallback = None,
) -> ValidationRunReport:
    t0 = time.time()
    fb_mgr = FirebirdManager(cfg.engines, cfg.temp_dir)
    updater = UpdateEngine(fb_mgr)
    plugin = PluginRegistry.get(profile.plugin)

    effective_xml = (xml_override or profile.xml_path or "").strip()
    effective_target = (target_version or profile.target_version or "").strip()
    effective_hook = profile.post_update_command if run_post_hook else ""

    eff_profile = SystemProfile(
        id=profile.id,
        name=profile.name,
        plugin=profile.plugin,
        xml_path=effective_xml,
        post_update_command=effective_hook,
        post_update_sql=profile.post_update_sql,
        target_version=effective_target,
        generic_checks=profile.generic_checks,
        generic_scenarios=profile.generic_scenarios,
    )

    update_dict: Optional[dict[str, Any]] = None
    shadow_dict: Optional[dict[str, Any]] = None
    sim_dict: Optional[dict[str, Any]] = None

    active_stages = sum([1 if run_update else 0, 1 if run_shadow else 0, 1 if run_simulator else 0])
    stage_idx = 0

    def _stage_cb(base_idx: int) -> Callable[[str, float], None]:
        def _cb(msg: str, frac: float) -> None:
            if progress_cb and active_stages > 0:
                overall = min(1.0, (base_idx + frac) / active_stages)
                progress_cb(msg, overall)
        return _cb

    if run_update:
        up_rep = updater.run_standalone_update(
            db=db,
            xml_path=effective_xml,
            target_version=effective_target,
            post_update_command=effective_hook,
            post_update_sql=profile.post_update_sql,
            continue_on_error=continue_on_error,
            ignore_already_exists=ignore_already_exists,
            sync_generators=sync_generators,
            update_ctrldb=True,
            capture_diff=True,
            progress_cb=_stage_cb(stage_idx),
        )
        update_dict = up_rep.to_dict()
        stage_idx += 1

    if run_shadow:
        shadow_dict = plugin.run_shadow_replay(
            fb_mgr, updater, db, eff_profile, progress_cb=_stage_cb(stage_idx)
        )
        stage_idx += 1

    if run_simulator:
        sim_dict = plugin.run_origin_simulator(
            fb_mgr,
            updater,
            db,
            eff_profile,
            selected_scenarios=selected_scenarios,
            progress_cb=_stage_cb(stage_idx),
        )
        stage_idx += 1

    if run_update and run_shadow and run_simulator:
        run_type = "full"
    elif run_update and not run_shadow and not run_simulator:
        run_type = "update"
    elif run_shadow and not run_update and not run_simulator:
        run_type = "shadow_replay"
    elif run_simulator and not run_update and not run_shadow:
        run_type = "origin_simulator"
    else:
        run_type = "custom"

    verdict = compute_overall_verdict(update_dict, shadow_dict, sim_dict)
    storage = RunStorage(runs_dir or (PROJECT_ROOT / "runs"))
    run_id = storage.new_run_id(run_type, db.id)

    summary = {
        "xml_pending": (update_dict or {}).get("pending_count", 0),
        "xml_errors": (update_dict or {}).get("error_count", 0),
        "schema_changes": ((update_dict or {}).get("schema_diff") or {}).get("total_changes", 0),
        "shadow_real_diffs": (
            (shadow_dict or {}).get("divergent_count", 0)
            if (shadow_dict or {}).get("mode") == "generic"
            else ((shadow_dict or {}).get("diffs") or {}).get("total_real_diffs", 0)
        ),
        "sim_non_expected_diffs": (
            (sim_dict or {}).get("diff_count", 0)
            if (sim_dict or {}).get("mode") == "generic"
            else (sim_dict or {}).get("diff_non_2027_count", 0)
        ),
        "sim_attention_count": (
            (sim_dict or {}).get("diff_count", 0)
            if (sim_dict or {}).get("mode") == "generic"
            else (sim_dict or {}).get("attention_count", (sim_dict or {}).get("diff_non_2027_count", 0))
        ),
    }

    report = ValidationRunReport(
        run_id=run_id,
        created_at=storage.now_iso(),
        run_type=run_type,
        system_id=profile.id,
        db_id=db.id,
        db_label=db.label,
        fb_version=db.fb_version,
        verdict=verdict,
        elapsed_s=round(time.time() - t0, 2),
        summary=summary,
        update_report=update_dict,
        shadow_report=shadow_dict,
        simulator_report=sim_dict,
    )
    storage.save_run(report)
    if progress_cb:
        progress_cb("Pipeline finalizado e salvo no histórico.", 1.0)
    return report
