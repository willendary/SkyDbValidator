# -*- coding: utf-8 -*-
"""Streamlit multipage entrypoint for SkyDbValidator."""
from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import streamlit as st

from core.config import PROJECT_ROOT, load_config
from core.storage import RunStorage

st.set_page_config(
    page_title="SkyDbValidator",
    page_icon=":material/database:",
    layout="wide",
)

if "app_config" not in st.session_state:
    st.session_state.app_config = load_config(PROJECT_ROOT)

cfg = st.session_state.app_config
if "selected_db_id" not in st.session_state:
    st.session_state.selected_db_id = cfg.databases[0].id if cfg.databases else ""
if "selected_system_id" not in st.session_state:
    st.session_state.selected_system_id = (
        cfg.databases[0].system_id if cfg.databases else (next(iter(cfg.systems.keys()), ""))
    )
if "last_run_id" not in st.session_state:
    st.session_state.last_run_id = ""
if "inspect_preview" not in st.session_state:
    st.session_state.inspect_preview = None

page = st.navigation(
    {
        "Execução": [
            st.Page("app_pages/dashboard.py", title="Visão geral", icon=":material/dashboard:", default=True),
            st.Page("app_pages/update_runner.py", title="Atualização de versão", icon=":material/system_update_alt:"),
            st.Page("app_pages/shadow_replay.py", title="Comparador Shadow Replay", icon=":material/compare_arrows:"),
            st.Page("app_pages/origin_simulator.py", title="Simulador de origem", icon=":material/science:"),
        ],
        "Gestão": [
            st.Page("app_pages/history.py", title="Histórico e relatórios", icon=":material/history:"),
            st.Page("app_pages/settings.py", title="Configurações e perfis", icon=":material/settings:"),
        ],
    },
    position="sidebar",
)

with st.sidebar:
    st.markdown("**Contexto ativo**")
    if cfg.is_example:
        st.badge("Usando config.example.json", icon=":material/warning:", color="orange")
        st.caption("Configure seus caminhos em *Configurações e perfis* para gravar `config.local.json`.")
    else:
        st.badge("Configuração local ativa", icon=":material/check_circle:", color="green")

    db_ids = [d.id for d in cfg.databases]
    if db_ids:
        cur_db = st.session_state.selected_db_id if st.session_state.selected_db_id in db_ids else db_ids[0]
        chosen_db = st.selectbox(
            "Banco selecionado",
            db_ids,
            index=db_ids.index(cur_db),
            format_func=lambda x: f"{x} — {cfg.get_database(x).label}",
            key="sidebar_db_select",
        )
        if chosen_db != st.session_state.selected_db_id:
            st.session_state.selected_db_id = chosen_db
            st.session_state.selected_system_id = cfg.get_database(chosen_db).system_id

    sys_ids = list(cfg.systems.keys())
    if sys_ids:
        cur_sys = st.session_state.selected_system_id if st.session_state.selected_system_id in sys_ids else sys_ids[0]
        chosen_sys = st.selectbox(
            "Perfil de sistema",
            sys_ids,
            index=sys_ids.index(cur_sys),
            format_func=lambda x: cfg.systems[x].name or x,
            key="sidebar_sys_select",
        )
        st.session_state.selected_system_id = chosen_sys

    storage = RunStorage(PROJECT_ROOT / "runs")
    st.caption(f"Execuções salvas: {len(storage.list_runs())}")

st.title(page.title, icon=page.icon)
page.run()
