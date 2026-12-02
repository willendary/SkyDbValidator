# -*- coding: utf-8 -*-
"""Origin System Simulator page (synthetic insertions into BASE ANTIGA vs BASE NOVA)."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from core.config import PROJECT_ROOT
from core.runner import execute_validation_pipeline
from core.storage import RunStorage
from systems.base import PluginRegistry
from ui_components import render_download_bar, render_simulator_report, verdict_badge

cfg = st.session_state.app_config
if not cfg.databases or not cfg.systems:
    st.warning("Configure um banco de dados e perfil em Configurações e perfis.")
else:
    db = cfg.get_database(st.session_state.selected_db_id)
    profile = cfg.get_system(st.session_state.selected_system_id)
    plugin = PluginRegistry.get(profile.plugin)
    storage = RunStorage(PROJECT_ROOT / "runs")

    with st.container(border=True):
        st.caption(f"Banco: **{db.id}** (`{db.fb_version}`) | Plugin: **{plugin.name}**")
        st.markdown(
            "Cria duas cópias descartáveis (**Base Antiga** vs **Base Nova** atualizada), "
            "simula inserções idênticas como um sistema de origem (encaminhamentos, recibos, orçamentos, "
            "depósitos, comprovantes de custas e tributos) e compara o que foi gravado e retornado."
        )
        scenarios = plugin.list_scenarios(profile)
        sel_scn = []
        if scenarios:
            sel_scn = st.multiselect(
                "Cenários para executar (vazio = todos)",
                [s["id"] for s in scenarios],
                format_func=lambda x: f"{x} — {next((s['label'] for s in scenarios if s['id'] == x), x)}",
                key="sim_scenarios",
            )
            shown_scenarios = [s for s in scenarios if not sel_scn or s["id"] in sel_scn]
            with st.expander("Entenda o que cada cenário faz", icon=":material/info:", expanded=False):
                st.dataframe(
                    pd.DataFrame(
                        [
                            {
                                "Cenário": s["id"],
                                "Resumo": s.get("label", s["id"]),
                                "O que faz": s.get("objetivo", s.get("label", "")),
                                "Massa inserida": s.get("dados", "-"),
                                "O que compara": s.get("validacoes", "-"),
                            }
                            for s in shown_scenarios
                        ]
                    ),
                    hide_index=True,
                    width="stretch",
                    alt="Explicação detalhada do que cada cenário do simulador executa",
                )
        run_hook = st.checkbox("Executar hook pós-atualização na cópia NOVA", value=bool(profile.post_update_command), key="sim_run_hook")
        btn_run = st.button("Executar Simulador de Origem", type="primary", icon=":material/science:", key="sim_btn_run")

    if btn_run:
        with st.status("Executando Simulador de Sistema de Origem...", expanded=True) as status:
            prog = st.progress(0.0)

            def _cb(msg: str, pct: float) -> None:
                prog.progress(max(0.0, min(1.0, pct)), text=msg)
                status.write(msg)

            try:
                report = execute_validation_pipeline(
                    cfg=cfg,
                    db=db,
                    profile=profile,
                    run_update=False,
                    run_shadow=False,
                    run_simulator=True,
                    run_post_hook=run_hook,
                    selected_scenarios=sel_scn or None,
                    progress_cb=_cb,
                )
                st.session_state.last_run_id = report.run_id
                status.update(label=f"Concluído: {report.verdict} ({report.elapsed_s}s)", state="complete")
            except Exception as exc:
                status.update(label="Erro durante simulação", state="error")
                st.exception(exc)

    last_rep = storage.load_run(st.session_state.last_run_id) if st.session_state.last_run_id else None
    if last_rep and last_rep.simulator_report:
        with st.container(border=True):
            st.subheader(f"Resultado Simulador de Origem — {last_rep.run_id}")
            verdict_badge(last_rep.verdict)
            render_download_bar(last_rep, key_prefix="sim_dl")
            render_simulator_report(last_rep.simulator_report, key_prefix="sim_res")
