# -*- coding: utf-8 -*-
"""Shadow Replay Comparator page (BASE ANTIGA vs BASE NOVA on real client data)."""
from __future__ import annotations

import streamlit as st

from core.config import PROJECT_ROOT
from core.runner import execute_validation_pipeline
from core.storage import RunStorage
from systems.base import PluginRegistry
from ui_components import render_download_bar, render_shadow_report, verdict_badge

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
            "Compara uma amostra inteligente de dados reais na **Base Antiga** contra a mesma base após a "
            "atualização (**Base Nova**), isolando desvios reais e validando triggers/procedures."
        )
        run_hook = st.checkbox("Executar hook pós-atualização antes da captura NOVA", value=bool(profile.post_update_command), key="sh_run_hook")
        btn_run = st.button("Executar Shadow Replay", type="primary", icon=":material/compare_arrows:", key="sh_btn_run")

    if btn_run:
        with st.status("Executando Shadow Replay em cópia descartável...", expanded=True) as status:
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
                    run_shadow=True,
                    run_simulator=False,
                    run_post_hook=run_hook,
                    progress_cb=_cb,
                )
                st.session_state.last_run_id = report.run_id
                status.update(label=f"Concluído: {report.verdict} ({report.elapsed_s}s)", state="complete")
            except Exception as exc:
                status.update(label="Erro durante Shadow Replay", state="error")
                st.exception(exc)

    last_rep = storage.load_run(st.session_state.last_run_id) if st.session_state.last_run_id else None
    if last_rep and last_rep.shadow_report:
        with st.container(border=True):
            st.subheader(f"Resultado Shadow Replay — {last_rep.run_id}")
            verdict_badge(last_rep.verdict)
            render_download_bar(last_rep, key_prefix="sh_dl")
            render_shadow_report(last_rep.shadow_report, key_prefix="sh_res")
