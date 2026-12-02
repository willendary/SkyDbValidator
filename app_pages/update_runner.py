# -*- coding: utf-8 -*-
"""Version Update Runner page (preview pending XML items + apply update + schema diff)."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from core.config import PROJECT_ROOT
from core.firebird import FirebirdManager
from core.runner import execute_validation_pipeline
from core.storage import RunStorage
from core.updater import UpdateEngine
from ui_components import render_download_bar, render_update_report

cfg = st.session_state.app_config
if not cfg.databases or not cfg.systems:
    st.warning("Configure um banco de dados e perfil em Configurações e perfis.")
else:
    db = cfg.get_database(st.session_state.selected_db_id)
    profile = cfg.get_system(st.session_state.selected_system_id)
    storage = RunStorage(PROJECT_ROOT / "runs")

    with st.container(border=True):
        st.caption(f"Banco alvo: **{db.id}** (`{db.fb_version}` porta `{db.port}`) | Perfil: **{profile.name}**")
        col1, col2 = st.columns(2)
        with col1:
            xml_override = st.text_input("Arquivo XML de atualização", value=profile.xml_path, key="upd_xml_path")
            target_ver = st.text_input("Versão alvo opcional (ex: 2026.11.20)", value=profile.target_version, key="upd_target_ver")
        with col2:
            cont_err = st.checkbox("Continuar executando após erro de SQL", value=True, key="upd_cont_err")
            ign_exist = st.checkbox("Classificar objetos já existentes como IGNORED", value=True, key="upd_ign_exist")
            sync_gen = st.checkbox("Sincronizar generators CODIGO* defasados", value=True, key="upd_sync_gen")
            run_hook = st.checkbox("Executar hook pós-atualização configurado no perfil", value=bool(profile.post_update_command), key="upd_run_hook")

        with st.container(horizontal=True):
            btn_inspect = st.button("Inspecionar pendentes (dry-run)", icon=":material/search:", key="upd_btn_inspect")
            btn_exec = st.button("Executar atualização em cópia", type="primary", icon=":material/system_update_alt:", key="upd_btn_exec")

    if btn_inspect:
        with st.status("Copiando banco e inspecionando CTRLDB + XML...", expanded=True) as status:
            try:
                fb_mgr = FirebirdManager(cfg.engines, cfg.temp_dir)
                updater = UpdateEngine(fb_mgr)
                ver, pending = updater.preview_pending(db, xml_override, target_version=target_ver)
                st.session_state.inspect_preview = {
                    "db_id": db.id,
                    "version": ver.to_dict(),
                    "pending": [p.to_dict() for p in pending],
                }
                status.update(label=f"Versão atual: {ver.label} | {len(pending)} itens pendentes", state="complete")
            except Exception as exc:
                status.update(label="Erro ao inspecionar pendentes", state="error")
                st.exception(exc)

    if st.session_state.inspect_preview and st.session_state.inspect_preview.get("db_id") == db.id:
        prev = st.session_state.inspect_preview
        with st.container(border=True):
            st.subheader("Prévia de itens pendentes (somente leitura)")
            ver_d = prev["version"]
            st.markdown(f"**Versão CTRLDB:** `{ver_d.get('label')}` (`execorder={ver_d.get('execorder')}`)")
            if ver_d.get("pending_scripts"):
                st.warning(f"Scripts com flag pendente (`0`): {', '.join(ver_d['pending_scripts'])}")
            pend_list = prev["pending"]
            if pend_list:
                st.dataframe(
                    pd.DataFrame(
                        [
                            {
                                "ExecOrder": p["execorder"],
                                "Versão": p["version_label"],
                                "Prévia SQL": p["sql"].replace("\n", " ")[:140],
                            }
                            for p in pend_list
                        ]
                    ),
                    hide_index=True,
                    width="stretch",
                    alt="Itens XML pendentes para aplicação nesta base",
                )
            else:
                st.success("Nenhum item XML pendente para este banco.")

    if btn_exec:
        with st.status("Executando atualização real em cópia descartável...", expanded=True) as status:
            prog = st.progress(0.0)

            def _cb(msg: str, pct: float) -> None:
                prog.progress(max(0.0, min(1.0, pct)), text=msg)
                status.write(msg)

            try:
                report = execute_validation_pipeline(
                    cfg=cfg,
                    db=db,
                    profile=profile,
                    run_update=True,
                    run_shadow=False,
                    run_simulator=False,
                    target_version=target_ver,
                    xml_override=xml_override,
                    continue_on_error=cont_err,
                    ignore_already_exists=ign_exist,
                    sync_generators=sync_gen,
                    run_post_hook=run_hook,
                    progress_cb=_cb,
                )
                st.session_state.last_run_id = report.run_id
                status.update(label=f"Atualização finalizada: {report.verdict} ({report.elapsed_s}s)", state="complete")
            except Exception as exc:
                status.update(label="Erro durante atualização", state="error")
                st.exception(exc)

    last_rep = storage.load_run(st.session_state.last_run_id) if st.session_state.last_run_id else None
    if last_rep and last_rep.update_report:
        with st.container(border=True):
            st.subheader(f"Resultado — {last_rep.run_id}")
            render_download_bar(last_rep, key_prefix="upd_dl")
            render_update_report(last_rep.update_report, key_prefix="upd_res")
