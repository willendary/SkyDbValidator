# -*- coding: utf-8 -*-
"""Run History & Report Export page."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from core.config import PROJECT_ROOT
from core.storage import RunStorage
from ui_components import (
    render_download_bar,
    render_shadow_report,
    render_simulator_report,
    render_update_report,
    verdict_badge,
)

storage = RunStorage(PROJECT_ROOT / "runs")
runs = storage.list_runs()

if not runs:
    st.info("Nenhuma execução salva em `runs/` até o momento.")
else:
    col_f1, col_f2, col_f3 = st.columns(3)
    with col_f1:
        types = sorted({r["run_type"] for r in runs if r.get("run_type")})
        f_type = st.multiselect("Filtrar por tipo", types, key="hist_f_type")
    with col_f2:
        dbs = sorted({r["db_id"] for r in runs if r.get("db_id")})
        f_db = st.multiselect("Filtrar por banco", dbs, key="hist_f_db")
    with col_f3:
        verdicts = sorted({r["verdict"] for r in runs if r.get("verdict")})
        f_ver = st.multiselect("Filtrar por veredito", verdicts, key="hist_f_ver")

    filtered = [
        r
        for r in runs
        if (not f_type or r["run_type"] in f_type)
        and (not f_db or r["db_id"] in f_db)
        and (not f_ver or r["verdict"] in f_ver)
    ]

    df = pd.DataFrame(
        [
            {
                "Run ID": r["run_id"],
                "Data": r["created_at"],
                "Tipo": r["run_type"],
                "Sistema": r["system_id"],
                "Banco": r["db_id"],
                "FB": r["fb_version"],
                "Veredito": r["verdict"],
                "Tempo (s)": r["elapsed_s"],
            }
            for r in filtered
        ]
    )
    st.dataframe(
        df,
        hide_index=True,
        width="stretch",
        alt="Histórico de execuções salvas filtrado",
    )

    if filtered:
        sel_id = st.selectbox(
            "Selecionar execução para visualizar / exportar",
            [r["run_id"] for r in filtered],
            key="hist_sel_run",
        )
        rep = storage.load_run(sel_id)
        if rep:
            with st.container(border=True):
                c1, c2 = st.columns([4, 1])
                with c1:
                    st.subheader(f"{rep.run_id} — {rep.db_label or rep.db_id}")
                    verdict_badge(rep.verdict)
                with c2:
                    if st.button("Excluir execução", icon=":material/delete:", key="hist_del_btn"):
                        storage.delete_run(rep.run_id)
                        st.rerun()

                render_download_bar(rep, key_prefix="hist_dl")
                t_up, t_sh, t_sim = st.tabs(["Atualização de versão", "Shadow Replay", "Simulador de origem"])
                with t_up:
                    render_update_report(rep.update_report or {}, key_prefix="hist_up")
                with t_sh:
                    render_shadow_report(rep.shadow_report or {}, key_prefix="hist_sh")
                with t_sim:
                    render_simulator_report(rep.simulator_report or {}, key_prefix="hist_sim")
