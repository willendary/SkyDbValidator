# -*- coding: utf-8 -*-
"""Settings page for editing config.local.json (Firebird engines, databases, system profiles)."""
from __future__ import annotations

import json
import pandas as pd
import streamlit as st

from core.config import (
    PROJECT_ROOT,
    save_local_config,
    validate_database_target,
    validate_engine_paths,
)
from core.models import DatabaseTarget, FirebirdEngine, SystemProfile

cfg = st.session_state.app_config

st.info(
    "As alterações salvas aqui vão exclusivamente para `config.local.json` (ignorado pelo `.gitignore`), "
    "mantendo caminhos locais, bancos de dados e credenciais fora do repositório Git."
)

tab_fb, tab_db, tab_sys, tab_tmp = st.tabs(
    ["Motores Firebird", "Bancos de Dados", "Perfis de Sistema", "Diretório Temporário"]
)

with tab_fb:
    st.markdown("Configure os binários `isql.exe`, `gfix.exe` e pasta `client_dir` (`fbclient.dll` 32 bits).")
    for ver in sorted(cfg.engines.keys()):
        eng = cfg.engines[ver]
        checks = validate_engine_paths(eng)
        all_ok = all(checks.values())
        with st.container(border=True):
            st.markdown(f"**Firebird {ver}**")
            if all_ok:
                st.badge("Binários OK", icon=":material/check_circle:", color="green")
            else:
                missing = [k for k, ok in checks.items() if not ok]
                st.badge(f"Ausentes: {', '.join(missing)}", icon=":material/warning:", color="orange")
            c1, c2 = st.columns(2)
            with c1:
                eng.isql_path = st.text_input("isql.exe", value=eng.isql_path, key=f"cfg_isql_{ver}")
                eng.gfix_path = st.text_input("gfix.exe", value=eng.gfix_path, key=f"cfg_gfix_{ver}")
                eng.client_dir = st.text_input("Pasta client_dir (fbclient.dll)", value=eng.client_dir, key=f"cfg_cdir_{ver}")
            with c2:
                eng.default_port = st.text_input("Porta padrão", value=eng.default_port, key=f"cfg_port_{ver}")
                eng.user = st.text_input("Usuário padrão", value=eng.user, key=f"cfg_user_{ver}")
                eng.password = st.text_input("Senha padrão", value=eng.password, type="password", key=f"cfg_pwd_{ver}")

with tab_db:
    db_rows = [
        {
            "ID": d.id,
            "Descrição": d.label,
            "FB": d.fb_version,
            "Porta": d.port,
            "Sistema": d.system_id,
            "Arquivo existe?": "SIM" if validate_database_target(d) else "NÃO",
            "Caminho (.fdb)": d.source_fdb,
        }
        for d in cfg.databases
    ]
    st.dataframe(
        pd.DataFrame(db_rows),
        hide_index=True,
        width="stretch",
        alt="Bancos de dados configurados localmente",
    )

    with st.expander("Adicionar ou editar banco de dados", expanded=True):
        existing_ids = ["(Novo banco)"] + [d.id for d in cfg.databases]
        pick = st.selectbox("Selecionar banco para editar", existing_ids, key="cfg_db_pick")
        cur_db = (
            cfg.get_database(pick)
            if pick != "(Novo banco)"
            else DatabaseTarget(id="", label="", source_fdb="", fb_version="2.5", port="3050", system_id=next(iter(cfg.systems.keys()), "financeiro"))
        )
        c1, c2 = st.columns(2)
        with c1:
            n_id = st.text_input("ID único (sem espaços)", value=cur_db.id, key="cfg_db_id")
            n_lbl = st.text_input("Nome amigável", value=cur_db.label, key="cfg_db_lbl")
            n_src = st.text_input("Caminho completo do .FDB (nunca alterado diretamente)", value=cur_db.source_fdb, key="cfg_db_src")
        with c2:
            fb_opts = list(cfg.engines.keys()) or ["2.5", "4.0", "5.0"]
            n_fb = st.selectbox("Versão Firebird", fb_opts, index=fb_opts.index(cur_db.fb_version) if cur_db.fb_version in fb_opts else 0, key="cfg_db_fb")
            n_port = st.text_input("Porta Firebird", value=cur_db.port, key="cfg_db_port")
            sys_opts = list(cfg.systems.keys()) or ["financeiro", "generic"]
            n_sys = st.selectbox("Perfil de Sistema", sys_opts, index=sys_opts.index(cur_db.system_id) if cur_db.system_id in sys_opts else 0, key="cfg_db_sys")

        with st.container(horizontal=True):
            if st.button("Aplicar alteração no banco", icon=":material/add:", key="cfg_db_apply"):
                if not n_id.strip():
                    st.error("Informe um ID válido.")
                else:
                    new_target = DatabaseTarget(
                        id=n_id.strip(),
                        label=n_lbl.strip() or n_id.strip(),
                        source_fdb=n_src.strip(),
                        fb_version=n_fb,
                        port=n_port.strip() or "3050",
                        system_id=n_sys,
                    )
                    cfg.databases = [d for d in cfg.databases if d.id != new_target.id] + [new_target]
                    save_local_config(cfg, PROJECT_ROOT)
                    st.session_state.selected_db_id = new_target.id
                    st.success(f"Banco '{new_target.id}' salvo em config.local.json.")
                    st.rerun()
            if pick != "(Novo banco)" and st.button("Remover banco selecionado", icon=":material/delete:", key="cfg_db_del"):
                cfg.databases = [d for d in cfg.databases if d.id != pick]
                save_local_config(cfg, PROJECT_ROOT)
                st.rerun()

with tab_sys:
    sys_keys = ["(Novo perfil)"] + list(cfg.systems.keys())
    pick_sys = st.selectbox("Selecionar perfil de sistema", sys_keys, key="cfg_sys_pick")
    cur_sys = (
        cfg.systems[pick_sys]
        if pick_sys != "(Novo perfil)"
        else SystemProfile(id="", name="", plugin="generic")
    )
    s_id = st.text_input("ID do perfil", value=cur_sys.id, key="cfg_sys_id")
    s_name = st.text_input("Nome do sistema", value=cur_sys.name, key="cfg_sys_name")
    s_plug = st.selectbox("Plugin comparador", ["financeiro", "generic"], index=0 if cur_sys.plugin == "financeiro" else 1, key="cfg_sys_plug")
    s_xml = st.text_input("Caminho do XML de atualização", value=cur_sys.xml_path, key="cfg_sys_xml")
    s_hook = st.text_input(
        "Comando pós-update opcional (placeholders: {port}, {fdb}, {fbclient}, {client_dir})",
        value=cur_sys.post_update_command,
        key="cfg_sys_hook",
    )
    s_target = st.text_input("Versão alvo padrão (opcional)", value=cur_sys.target_version, key="cfg_sys_tver")
    s_checks_json = st.text_area(
        "Checks SQL Genéricos (JSON — usado quando plugin='generic')",
        value=json.dumps(cur_sys.generic_checks, indent=2, ensure_ascii=False),
        height=140,
        key="cfg_sys_checks",
    )
    s_scn_json = st.text_area(
        "Cenários Genéricos (JSON — usado quando plugin='generic')",
        value=json.dumps(cur_sys.generic_scenarios, indent=2, ensure_ascii=False),
        height=140,
        key="cfg_sys_scns",
    )
    if st.button("Salvar perfil de sistema", icon=":material/save:", key="cfg_sys_save"):
        try:
            checks_parsed = json.loads(s_checks_json or "[]")
            scns_parsed = json.loads(s_scn_json or "[]")
            if not s_id.strip():
                st.error("Informe um ID para o perfil.")
            else:
                prof = SystemProfile(
                    id=s_id.strip(),
                    name=s_name.strip() or s_id.strip(),
                    plugin=s_plug,
                    xml_path=s_xml.strip(),
                    post_update_command=s_hook.strip(),
                    post_update_sql=cur_sys.post_update_sql,
                    target_version=s_target.strip(),
                    generic_checks=checks_parsed,
                    generic_scenarios=scns_parsed,
                )
                cfg.systems[prof.id] = prof
                save_local_config(cfg, PROJECT_ROOT)
                st.success(f"Perfil '{prof.id}' salvo em config.local.json.")
                st.rerun()
        except Exception as exc:
            st.error(f"JSON inválido nos campos genéricos: {exc}")

with tab_tmp:
    cfg.temp_dir = st.text_input("Diretório para cópias temporárias descartáveis (.fdb)", value=cfg.temp_dir, key="cfg_temp_dir")

if st.button("Salvar toda configuração em config.local.json", type="primary", icon=":material/save:", key="cfg_save_all"):
    saved = save_local_config(cfg, PROJECT_ROOT)
    st.success(f"Configuração salva com segurança em `{saved}`.")
