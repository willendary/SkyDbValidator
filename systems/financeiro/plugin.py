# -*- coding: utf-8 -*-
"""Financeiro plugin binding Shadow Replay & Origin Simulator."""
from __future__ import annotations

from typing import Any, Optional

from core.firebird import FirebirdManager
from core.models import DatabaseTarget, SystemProfile
from core.updater import UpdateEngine
from systems.base import ProgressCallback, SystemPlugin
from systems.financeiro.origin_simulator import (
    SCENARIO_CATALOG,
    SCENARIO_DETAILS,
    run_financeiro_origin_simulator,
)
from systems.financeiro.shadow_replay import run_financeiro_shadow_replay


class FinanceiroPlugin(SystemPlugin):
    id = "financeiro"
    name = "Sky Financeiro"
    description = "Shadow Replay completo + Simulador de Sistema de Origem (14 cenários tributários/caixa/orçamento)."
    supports_shadow_replay = True
    supports_origin_simulator = True

    def list_scenarios(self, profile: Optional[SystemProfile] = None) -> list[dict[str, str]]:
        return [
            {
                "id": k,
                "label": v["resumo"],
                "objetivo": v["objetivo"],
                "dados": v["dados"],
                "validacoes": v["validacoes"],
            }
            for k, v in SCENARIO_DETAILS.items()
        ]

    def run_shadow_replay(
        self,
        fb_mgr: FirebirdManager,
        updater: UpdateEngine,
        db: DatabaseTarget,
        profile: SystemProfile,
        progress_cb: ProgressCallback = None,
    ) -> dict[str, Any]:
        return run_financeiro_shadow_replay(fb_mgr, updater, db, profile, progress_cb=progress_cb)

    def run_origin_simulator(
        self,
        fb_mgr: FirebirdManager,
        updater: UpdateEngine,
        db: DatabaseTarget,
        profile: SystemProfile,
        selected_scenarios: Optional[list[str]] = None,
        progress_cb: ProgressCallback = None,
    ) -> dict[str, Any]:
        return run_financeiro_origin_simulator(
            fb_mgr,
            updater,
            db,
            profile,
            selected_scenarios=selected_scenarios,
            progress_cb=progress_cb,
        )
