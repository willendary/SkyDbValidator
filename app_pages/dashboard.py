# -*- coding: utf-8 -*-
"""Dashboard overview + One-click Full Validation Suite."""
from __future__ import annotations

import altair as alt
import pandas as pd
import streamlit as st

from core.config import PROJECT_ROOT
from core.runner import execute_validation_pipeline
from core.storage import RunStorage
from systems.base import PluginRegistry
from ui_components import (
    render_download_bar,
    render_shadow_report,
    render_simulator_report,
    render_update_report,
    verdict_badge,
)

cfg = st.session_state.app_config
storage = RunStorage(PROJECT_ROOT / "runs")
runs = storage.list_runs()

total_runs = len(runs)
ok_runs = sum(1 for r in runs if r.get("verdict") == "APROVADO")
warn_runs = sum(1 for r in runs if "ALERTA" in str(r.get("verdict", "")))
err_runs = sum(1 for r in runs if r.get("verdict") == "FALHOU")

with st.container(horizontal=True):
    st.metric("Execuções salvas", str(total_runs), border=True)
    st.metric("Aprovadas", str(ok_runs), border=True)
    st.metric("Com alertas", str(warn_runs), border=True)
    st.metric("Falhas", str(err_runs), border=True)

with st.container(border=True):
    st.subheader("Suite completa de validação em cópia descartável", icon=":material/play_arrow:")
    st.caption(
        "Executa em uma única ação: atualização real de versão (XML + diff estrutural + hook), "
        "comparação Shadow Replay em dados reais e simulador de sistema de origem."
    )

    if not cfg.databases or not cfg.systems:
        st.warning("Configure pelo menos um banco de dados e um perfil de sistema em Configurações e perfis.")
    else:
        db = cfg.get_database(st.session_state.selected_db_id)
        profile = cfg.get_system(st.session_state.selected_system_id)
        plugin = PluginRegistry.get(profile.plugin)

        col1, col2 = st.columns(2)
        with col1:
            run_up = st.checkbox("1. Atualização de versão + diff estrutural", value=True, key="dash_run_up")
            run_sh = st.checkbox("2. Comparador Shadow Replay (dados reais)", value=True, key="dash_run_sh")
            run_sim = st.checkbox("3. Simulador de sistema de origem", value=True, key="dash_run_sim")
        with col2:
            target_ver = st.text_input(
                "Versão alvo opcional (ex: 2026.11.20)",
                value=profile.target_version,
                key="dash_target_ver",
            )
            scenarios = plugin.list_scenarios(profile)
            sel_scn = []
            if scenarios and run_sim:
                sel_scn = st.multiselect(
                    "Cenários do simulador (vazio = todos)",
                    [s["id"] for s in scenarios],
                    format_func=lambda x: next((s["label"] for s in scenarios if s["id"] == x), x),
                    key="dash_scenarios",
                )

        if st.button("Executar suite completa", type="primary", icon=":material/play_arrow:", key="dash_btn_run"):
            if not (run_up or run_sh or run_sim):
                st.error("Selecione pelo menos uma etapa para executar.")
            else:
                with st.status("Executando pipeline de validação...", expanded=True) as status:
                    prog = st.progress(0.0)

                    def _on_prog(msg: str, pct: float) -> None:
                        prog.progress(max(0.0, min(1.0, pct)), text=msg)
                        status.write(msg)

                    try:
                        report = execute_validation_pipeline(
                            cfg=cfg,
                            db=db,
                            profile=profile,
                            run_update=run_up,
                            run_shadow=run_sh,
                            run_simulator=run_sim,
                            target_version=target_ver,
                            selected_scenarios=sel_scn or None,
                            progress_cb=_on_prog,
                        )
                        st.session_state.last_run_id = report.run_id
                        status.update(label=f"Concluído: {report.verdict} ({report.elapsed_s}s)", state="complete")
                    except Exception as exc:
                        status.update(label="Erro durante execução", state="error")
                        st.exception(exc)

if st.session_state.last_run_id:
    last_rep = storage.load_run(st.session_state.last_run_id)
    if last_rep:
        with st.container(border=True):
            st.subheader(f"Último resultado — {last_rep.db_label or last_rep.db_id}")
            verdict_badge(last_rep.verdict)
            render_download_bar(last_rep, key_prefix="dash_last")
            t_up, t_sh, t_sim = st.tabs(["Atualização", "Shadow Replay", "Simulador de Origem"])
            with t_up:
                render_update_report(last_rep.update_report or {}, key_prefix="dash_up")
            with t_sh:
                render_shadow_report(last_rep.shadow_report or {}, key_prefix="dash_sh")
            with t_sim:
                render_simulator_report(last_rep.simulator_report or {}, key_prefix="dash_sim")

if runs:
    col_chart, col_tbl = st.columns([1, 2])
    df_runs = pd.DataFrame(
        [
            {
                "Run ID": r["run_id"],
                "Data": r["created_at"],
                "Tipo": r["run_type"],
                "Banco": r["db_id"],
                "FB": r["fb_version"],
                "Veredito": r["verdict"],
                "Tempo (s)": r["elapsed_s"],
            }
            for r in runs[:50]
        ]
    )
    with col_chart:
        with st.container(border=True):
            st.markdown("**Execuções por veredito**")
            agg = df_runs.groupby("Veredito", as_index=False).size()
            chart = (
                alt.Chart(agg)
                .mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4)
                .encode(
                    x=alt.X("Veredito:N", title="Veredito"),
                    y=alt.Y("size:Q", title="Execuções"),
                    color=alt.Color("Veredito:N", legend=None),
                )
            )
            st.altair_chart(chart, alt="Distribuição de execuções salvas por veredito")
    with col_tbl:
        with st.container(border=True):
            st.markdown("**Histórico recente**")
            st.dataframe(
                df_runs,
                hide_index=True,
                width="stretch",
                alt="Lista das execuções mais recentes",
            )
else:
    st.info("Nenhuma execução registrada ainda. Execute uma validação acima ou use a CLI (`python cli.py full --db ...`).")
