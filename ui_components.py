# -*- coding: utf-8 -*-
"""Reusable Streamlit view helpers for rendering run reports."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from core.models import ValidationRunReport
from core.reports import export_html, export_json, export_markdown
from systems.financeiro.origin_simulator import SCENARIO_DETAILS, classify_scenario_diff


def verdict_badge(verdict: str) -> None:
    v = (verdict or "").upper()
    if v == "APROVADO":
        st.badge("Aprovado", icon=":material/check_circle:", color="green")
    elif "ALERTA" in v:
        st.badge("Aprovado com alertas", icon=":material/warning:", color="orange")
    elif v == "FALHOU":
        st.badge("Falhou", icon=":material/error:", color="red")
    else:
        st.badge(verdict or "Desconhecido", icon=":material/info:", color="gray")


def render_download_bar(report: ValidationRunReport, key_prefix: str) -> None:
    with st.container(horizontal=True):
        st.download_button(
            "Baixar Markdown (Redmine)",
            data=export_markdown(report),
            file_name=f"{report.run_id}.md",
            mime="text/markdown",
            icon=":material/description:",
            key=f"{key_prefix}_dl_md",
        )
        st.download_button(
            "Baixar HTML completo",
            data=export_html(report),
            file_name=f"{report.run_id}.html",
            mime="text/html",
            icon=":material/code:",
            key=f"{key_prefix}_dl_html",
        )
        st.download_button(
            "Baixar JSON bruto",
            data=export_json(report),
            file_name=f"{report.run_id}.json",
            mime="application/json",
            icon=":material/download:",
            key=f"{key_prefix}_dl_json",
        )


def render_update_report(up: dict, key_prefix: str = "up") -> None:
    if not up:
        st.info("Nenhum resultado de atualização disponível neste relatório.")
        return

    vb = (up.get("version_before") or {}).get("label", "?")
    va = (up.get("version_after") or {}).get("label", "?")
    diff = up.get("schema_diff") or {}

    with st.container(horizontal=True):
        st.metric("Versão antes", vb, border=True)
        st.metric("Versão depois", va, border=True)
        st.metric("Itens OK", str(up.get("ok_count", 0)), border=True)
        st.metric("Ignorados", str(up.get("ignored_count", 0)), border=True)
        st.metric("Erros", str(up.get("error_count", 0)), border=True)
        st.metric("Mudanças no schema", str(diff.get("total_changes", 0)), border=True)

    verdict_badge(up.get("verdict", ""))
    if up.get("notes"):
        for n in up["notes"]:
            st.caption(n)

    tab_steps, tab_diff, tab_hook = st.tabs(
        ["Itens XML executados", "Diff estrutural do schema", "Hook pós-update e CTRLDB"]
    )

    with tab_steps:
        steps = up.get("steps") or []
        if not steps:
            st.info("Nenhum item XML pendente para executar.")
        else:
            status_filter = st.pills(
                "Filtrar status",
                ["OK", "IGNORED", "ERROR"],
                selection_mode="multi",
                default=["OK", "IGNORED", "ERROR"],
                key=f"{key_prefix}_step_filter",
            )
            filtered = [s for s in steps if not status_filter or s.get("status") in status_filter]
            df = pd.DataFrame(
                [
                    {
                        "ExecOrder": s.get("execorder", ""),
                        "Versão": s.get("version_label", ""),
                        "Status": s.get("status", ""),
                        "Duração (ms)": s.get("duration_ms", 0.0),
                        "Mensagem": s.get("message", ""),
                    }
                    for s in filtered
                ]
            )
            st.dataframe(
                df,
                hide_index=True,
                width="stretch",
                alt="Tabela de itens XML executados durante a atualização",
            )
            if filtered:
                sel_labels = [f"{s.get('execorder')} — {s.get('version_label')} [{s.get('status')}]" for s in filtered]
                chosen = st.selectbox(
                    "Inspecionar SQL do item",
                    range(len(filtered)),
                    format_func=lambda i: sel_labels[i],
                    key=f"{key_prefix}_inspect_step",
                )
                st.code(filtered[chosen].get("sql", ""), language="sql")
                if filtered[chosen].get("stderr"):
                    st.code(filtered[chosen]["stderr"], language="text")

    with tab_diff:
        if not diff:
            st.info("Diff estrutural não capturado nesta execução.")
        else:
            rows = []
            for cat, label in [
                ("tables", "Tabelas"),
                ("views", "Views"),
                ("columns", "Colunas"),
                ("indices", "Índices"),
                ("procedures", "Procedures"),
                ("triggers", "Triggers"),
                ("generators", "Generators"),
                ("scripts", "CTRLDB Scripts"),
            ]:
                c = diff.get(cat) or {}
                rows.append(
                    {
                        "Categoria": label,
                        "Adicionados": len(c.get("added", [])),
                        "Removidos": len(c.get("removed", [])),
                        "Modificados": len(c.get("modified", [])),
                        "Total": c.get("total", 0),
                    }
                )
            st.dataframe(
                pd.DataFrame(rows),
                hide_index=True,
                width="stretch",
                alt="Resumo de alterações estruturais por categoria de objeto Firebird",
            )
            for cat, label in [
                ("tables", "Tabelas"),
                ("views", "Views"),
                ("columns", "Colunas"),
                ("indices", "Índices"),
                ("procedures", "Procedures"),
                ("triggers", "Triggers"),
                ("generators", "Generators"),
                ("scripts", "CTRLDB Scripts"),
            ]:
                c = diff.get(cat) or {}
                if c.get("total", 0) > 0:
                    with st.expander(f"{label} ({c['total']} alterações)"):
                        if c.get("added"):
                            st.markdown("**Adicionados:**")
                            st.code("\n".join(c["added"][:200]), language="text")
                        if c.get("removed"):
                            st.markdown("**Removidos:**")
                            st.code("\n".join(c["removed"][:200]), language="text")
                        if c.get("modified"):
                            st.markdown("**Modificados:**")
                            st.dataframe(
                                pd.DataFrame(c["modified"]),
                                hide_index=True,
                                width="stretch",
                                alt=f"Itens modificados na categoria {label}",
                            )

    with tab_hook:
        pend = up.get("pending_scripts_after") or []
        if pend:
            st.warning(f"Scripts ainda pendentes (VALOR='0') em CTRLDB: {', '.join(pend)}")
        else:
            st.success("Nenhum script pendente em CTRLDB após a atualização.")

        hook = up.get("post_hook") or {}
        if hook.get("executed"):
            st.markdown(f"**Comando executado:** `{hook.get('command', '')}` (rc={hook.get('returncode')}, {hook.get('duration_s')}s)")
            if hook.get("stdout"):
                st.code(hook["stdout"][:6000], language="text")
            if hook.get("stderr"):
                st.code(hook["stderr"][:4000], language="text")
        else:
            st.info("Nenhum hook externo pós-atualização foi executado.")

        post_sql = up.get("post_sql_results") or []
        if post_sql:
            st.dataframe(
                pd.DataFrame(post_sql),
                hide_index=True,
                width="stretch",
                alt="Resultados de scripts SQL pós-atualização",
            )


def render_shadow_report(sh: dict, key_prefix: str = "sh") -> None:
    if not sh:
        st.info("Nenhum resultado de Shadow Replay disponível.")
        return

    if sh.get("mode") == "generic":
        checks = sh.get("checks") or []
        with st.container(horizontal=True):
            st.metric("Checks", str(len(checks)), border=True)
            st.metric("Divergentes", str(sh.get("divergent_count", 0)), border=True)
            st.metric("Update", str(sh.get("update_verdict", "")), border=True)
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "ID": c.get("id"),
                        "Descrição": c.get("label"),
                        "Modo": c.get("mode"),
                        "Status": c.get("status"),
                        "Linhas Antes": c.get("rows_before"),
                        "Linhas Depois": c.get("rows_after"),
                    }
                    for c in checks
                ]
            ),
            hide_index=True,
            width="stretch",
            alt="Checks SQL executados pelo Shadow Replay genérico",
        )
        return

    diffs = sh.get("diffs") or {}
    with st.container(horizontal=True):
        st.metric("UF", sh.get("estado", "-"), border=True)
        st.metric("Recibos", str(diffs.get("rec_total", 0)), border=True)
        st.metric("Encaminhamentos", str(diffs.get("enc_total", 0)), border=True)
        st.metric("Multi-Enc", str(diffs.get("multi_total", 0)), border=True)
        st.metric("Divergências reais", str(diffs.get("total_real_diffs", 0)), border=True)

    summary_rows = [
        {"Área": "Recibos (Cache vs Recalc)", "Amostra": diffs.get("rec_total", 0), "Divergências Reais": diffs.get("rec_real_diff", 0)},
        {"Área": "Encaminhamentos", "Amostra": diffs.get("enc_total", 0), "Divergências Reais": diffs.get("enc_real_diff", 0)},
        {"Área": "Multi-encaminhamento", "Amostra": diffs.get("multi_total", 0), "Divergências Reais": diffs.get("multi_real_diff", 0)},
        {"Área": "Movimentações", "Amostra": diffs.get("mov_total", 0), "Divergências Reais": diffs.get("mov_real_diff", 0)},
        {"Área": "Orçamentos", "Amostra": diffs.get("orc_total", 0), "Divergências Reais": diffs.get("orc_real_diff", 0)},
    ]
    st.dataframe(
        pd.DataFrame(summary_rows),
        hide_index=True,
        width="stretch",
        alt="Resumo de Shadow Replay por módulo Financeiro",
    )

    tab_rec, tab_enc, tab_extra = st.tabs(["Recibos (divergências)", "Encaminhamentos (divergências)", "Validações extras & 2027"])
    with tab_rec:
        rec_recalc = diffs.get("rec_recalc") or {}
        non_iss = rec_recalc.get("non_issqn_diffs") or []
        iss_only = rec_recalc.get("issqn_diff_samples") or []
        st.markdown(f"**Diferenças não-ISSQN:** {len(non_iss)} | **Amostras delta ISSQN:** {len(iss_only)}")
        if non_iss:
            st.dataframe(pd.DataFrame(non_iss), hide_index=True, width="stretch", alt="Divergências não-ISSQN em recibos")
        if iss_only:
            st.dataframe(pd.DataFrame(iss_only), hide_index=True, width="stretch", alt="Amostras com variação de ISSQN em recibos")

    with tab_enc:
        enc_recalc = diffs.get("enc_recalc") or {}
        non_iss_e = enc_recalc.get("non_issqn_diffs") or []
        iss_e = enc_recalc.get("issqn_diff_samples") or []
        st.markdown(f"**Diferenças não-ISSQN:** {len(non_iss_e)} | **Amostras delta ISSQN:** {len(iss_e)}")
        if non_iss_e:
            st.dataframe(pd.DataFrame(non_iss_e), hide_index=True, width="stretch", alt="Divergências não-ISSQN em encaminhamentos")
        if iss_e:
            st.dataframe(pd.DataFrame(iss_e), hide_index=True, width="stretch", alt="Amostras com variação de ISSQN em encaminhamentos")

    with tab_extra:
        extra = sh.get("extra") or {}
        kv_rows = [
            {"Validação": "Delegadoras vs OBTERTOTENCAMINHA", "Resultado": " | ".join(extra.get("delegadoras", [])) or "N/A"},
            {"Validação": "Modos TIPO (E/L/R/S/I/D)", "Resultado": " | ".join(extra.get("modos_tipo", [])) or "N/A"},
            {"Validação": "Paridade Multi-Enc vs Recibo", "Resultado": " | ".join(extra.get("parity_multi_rec", [])) or "N/A"},
            {"Validação": "Sanidade 2026 (CBS=0 / IBS=0)", "Resultado": " | ".join(extra.get("sanity_2026", [])) or "N/A"},
            {"Validação": "Movimentação Caixa vs TOTALAPAGAR", "Resultado": " | ".join(extra.get("movimentacao", [])) or "N/A"},
        ]
        st.table(pd.DataFrame(kv_rows), alt="Validações cruzadas extras do Financeiro")
        sim2027 = extra.get("sim_2027_rows") or []
        if sim2027:
            st.markdown("**Simulação CBS/IBS 2027 em encaminhamentos reais (com ROLLBACK):**")
            st.dataframe(
                pd.DataFrame(sim2027, columns=["Encaminhamento", "OK", "Emol", "CBS Calc", "CBS Esp", "IBS Calc", "IBS Esp"][: len(sim2027[0])]),
                hide_index=True,
                width="stretch",
                alt="Simulação de CBS e IBS 2027 em encaminhamentos reais",
            )


def render_simulator_report(sim: dict, key_prefix: str = "sim") -> None:
    if not sim:
        st.info("Nenhum resultado do Simulador de Origem disponível.")
        return

    if sim.get("mode") == "generic":
        scns = sim.get("scenarios") or []
        with st.container(horizontal=True):
            st.metric("Cenários", str(len(scns)), border=True)
            st.metric("Com diferença", str(sim.get("diff_count", 0)), border=True)
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "ID": s.get("id"),
                        "Cenário": s.get("label"),
                        "Status": s.get("status"),
                        "Antiga (linhas)": s.get("rows_old"),
                        "Nova (linhas)": s.get("rows_new"),
                    }
                    for s in scns
                ]
            ),
            hide_index=True,
            width="stretch",
            alt="Matriz de cenários do simulador genérico",
        )
        return

    comp = sim.get("comparison") or {}
    cat = sim.get("catalog") or {}
    details_map = sim.get("scenario_details") or SCENARIO_DETAILS

    classified: dict[str, dict[str, str]] = {}
    counts = {"IDÊNTICO": 0, "CORREÇÃO": 0, "PADRONIZAÇÃO": 0, "NOVOS_TRIBUTOS_2027": 0, "ATENÇÃO": 0}
    for cid, cdata in comp.items():
        cls_info = cdata.get("classification") or classify_scenario_diff(cid, cdata)
        classified[cid] = cls_info
        st_name = cls_info.get("status", "ATENÇÃO")
        counts[st_name] = counts.get(st_name, 0) + 1

    with st.container(horizontal=True):
        st.metric("UF", sim.get("estado", "-"), border=True)
        st.metric("Cenários", str(len(comp)), border=True)
        st.metric("Idênticos", str(counts["IDÊNTICO"]), border=True)
        st.metric("Correções / Padronizações", str(counts["CORREÇÃO"] + counts["PADRONIZAÇÃO"]), border=True)
        st.metric("2027 (CBS/IBS)", str(counts["NOVOS_TRIBUTOS_2027"]), border=True)
        st.metric("Atenção / Regressão", str(counts["ATENÇÃO"]), border=True)

    all_statuses = ["ATENÇÃO", "CORREÇÃO", "PADRONIZAÇÃO", "NOVOS_TRIBUTOS_2027", "IDÊNTICO"]
    status_filter = st.pills(
        "Filtrar por classificação",
        all_statuses,
        selection_mode="multi",
        default=all_statuses,
        key=f"{key_prefix}_cls_filter",
    )

    matrix_rows = []
    for cid, cdata in comp.items():
        cls_info = classified[cid]
        st_lbl = cls_info.get("status", "ATENÇÃO")
        if status_filter and st_lbl not in status_filter:
            continue
        d_areas = list((cdata.get("diffs") or {}).keys())
        det = details_map.get(cid, {})
        matrix_rows.append(
            {
                "Cenário": cid,
                "Descrição": cat.get(cid, cid),
                "Classificação": st_lbl,
                "Áreas com diferença": ", ".join(d_areas) if d_areas else "-",
                "Diagnóstico": cls_info.get("reason", ""),
                "O que o cenário testa": det.get("objetivo", ""),
            }
        )
    st.dataframe(
        pd.DataFrame(matrix_rows),
        hide_index=True,
        width="stretch",
        alt="Comparação lado a lado dos cenários de sistema de origem com classificação diagnóstica",
    )

    if comp:
        with st.expander("Guia rápido dos cenários executados", icon=":material/info:", expanded=False):
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "Cenário": cid,
                            "O que faz": (details_map.get(cid) or {}).get("objetivo", cat.get(cid, cid)),
                            "Massa inserida": (details_map.get(cid) or {}).get("dados", "-"),
                            "O que compara": (details_map.get(cid) or {}).get("validacoes", "-"),
                        }
                        for cid in comp.keys()
                    ]
                ),
                hide_index=True,
                width="stretch",
                alt="Guia rápido explicando cada cenário desta execução",
            )

        chosen = st.selectbox(
            "Detalhar cenário (Base Antiga vs Base Nova)",
            list(comp.keys()),
            format_func=lambda x: f"[{classified[x]['status']}] {x} — {cat.get(x, x)}",
            key=f"{key_prefix}_scenario_detail",
        )
        detail = comp[chosen]
        cls_info = classified[chosen]
        st_name = cls_info.get("status", "ATENÇÃO")
        if st_name in ("IDÊNTICO", "CORREÇÃO"):
            st.badge(st_name, icon=":material/check_circle:", color="green")
        elif st_name in ("PADRONIZAÇÃO", "NOVOS_TRIBUTOS_2027"):
            st.badge(st_name, icon=":material/info:", color="blue")
        else:
            st.badge(st_name, icon=":material/warning:", color="red")
        st.caption(cls_info.get("reason", ""))

        scn_meta = details_map.get(chosen)
        if scn_meta:
            with st.container(border=True):
                st.markdown(f"**O que este cenário faz:** {scn_meta.get('objetivo', '')}")
                st.markdown(f"**Massa inserida:** {scn_meta.get('dados', '')}")
                st.markdown(f"**O que é comparado:** {scn_meta.get('validacoes', '')}")

        c_old, c_new = st.columns(2)
        with c_old:
            with st.container(border=True):
                st.markdown("**Base Antiga (Antes do Update)**")
                st.json(detail.get("old", {}))
        with c_new:
            with st.container(border=True):
                st.markdown("**Base Nova (Após Update)**")
                st.json(detail.get("new", {}))
        if detail.get("diffs"):
            st.markdown("**Diferenças detectadas:**")
            st.json(detail["diffs"])
