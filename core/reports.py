# -*- coding: utf-8 -*-
"""Markdown (Redmine-ready), standalone HTML, and JSON report exporters."""
from __future__ import annotations

import html
import json

from core.models import ValidationRunReport
from systems.financeiro.origin_simulator import SCENARIO_DETAILS, classify_scenario_diff


def export_json(report: ValidationRunReport) -> str:
    return json.dumps(report.to_dict(), indent=2, ensure_ascii=False)


def export_markdown(report: ValidationRunReport) -> str:
    lines: list[str] = [
        f"# Relatório SkyDbValidator — {report.db_label or report.db_id}",
        "",
        f"- **Run ID:** `{report.run_id}`",
        f"- **Data/Hora:** {report.created_at}",
        f"- **Tipo:** `{report.run_type}` | **Sistema:** `{report.system_id}` | **Firebird:** `{report.fb_version}`",
        f"- **Veredito Geral:** **{report.verdict}**",
        f"- **Tempo Total:** {report.elapsed_s}s",
        "",
    ]

    if report.update_report:
        up = report.update_report
        vb = up.get("version_before", {}).get("label", "?")
        va = up.get("version_after", {}).get("label", "?")
        lines.extend(
            [
                "## 1. Atualização de Versão & Diff Estrutural",
                "",
                f"- **Veredito Update:** `{up.get('verdict', '')}`",
                f"- **Versão CTRLDB:** `{vb}` -> `{va}`",
                f"- **Itens XML Pendentes:** {up.get('pending_count', 0)} | **OK:** {up.get('ok_count', 0)} | **Ignorados:** {up.get('ignored_count', 0)} | **Erros:** {up.get('error_count', 0)}",
                f"- **Scripts Pendentes em CTRLDB pós-update:** {len(up.get('pending_scripts_after', []))}",
            ]
        )
        if up.get("pending_scripts_after"):
            lines.append(f"  - Pendentes: `{', '.join(up['pending_scripts_after'])}`")
        hook = up.get("post_hook") or {}
        if hook.get("executed"):
            lines.append(
                f"- **Hook Pós-Update:** `rc={hook.get('returncode')}` em {hook.get('duration_s')}s"
            )
        diff = up.get("schema_diff") or {}
        if diff:
            lines.append(f"- **Alterações Estruturais Totais:** {diff.get('total_changes', 0)}")
            lines.extend(["", "| Categoria | Adicionados | Removidos | Modificados |", "|---|---:|---:|---:|"])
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
                c = diff.get(cat, {})
                lines.append(
                    f"| {label} | {len(c.get('added', []))} | {len(c.get('removed', []))} | {len(c.get('modified', []))} |"
                )

        err_steps = [s for s in up.get("steps", []) if s.get("status") == "ERROR"]
        if err_steps:
            lines.extend(["", "### Erros no Update XML", ""])
            for st in err_steps[:25]:
                lines.append(f"- `{st.get('version_label')}` (`{st.get('execorder')}`): {st.get('message')}")
        lines.append("")

    if report.shadow_report:
        sh = report.shadow_report
        lines.extend(["## 2. Comparador Shadow Replay (Base Antiga vs Base Nova)", ""])
        if sh.get("mode") == "generic":
            checks = sh.get("checks", [])
            lines.append(f"- **Checks executados:** {len(checks)} | **Divergências:** {sh.get('divergent_count', 0)}")
            lines.extend(["", "| Check | Status | Linhas Antes | Linhas Depois |", "|---|---|---:|---:|"])
            for c in checks:
                lines.append(
                    f"| `{c.get('id')}` — {c.get('label')} | {c.get('status')} | {c.get('rows_before')} | {c.get('rows_after')} |"
                )
        else:
            diffs = sh.get("diffs", {})
            lines.extend(
                [
                    f"- **UF / LC807:** `{sh.get('estado', '')}` / `{sh.get('lc807', '')}`",
                    "| Área | Amostra | Divergências Reais | Somente Novos Tributos | Observação |",
                    "|---|---:|---:|---:|---|",
                    f"| Recibos (Cache vs Recalc) | {diffs.get('rec_total', 0)} | {diffs.get('rec_real_diff', 0)} | {diffs.get('rec_2027_new_tax', 0)} | `RECIBOS` + `OBTERTOTAISRECIBO` |",
                    f"| Encaminhamentos | {diffs.get('enc_total', 0)} | {diffs.get('enc_real_diff', 0)} | 0 | `ENCAMINHARECIBOS` + `OBTERTOTENCAMINHA` |",
                    f"| Multi-encaminhamento | {diffs.get('multi_total', 0)} | {diffs.get('multi_real_diff', 0)} | 0 | Soma consolidada |",
                    f"| Movimentações de Caixa | {diffs.get('mov_total', 0)} | {diffs.get('mov_real_diff', 0)} | 0 | `CAIXAMOVIMENTO` / `RECIBOLANCAMENTOS` |",
                    f"| Orçamentos | {diffs.get('orc_total', 0)} | {diffs.get('orc_real_diff', 0)} | 0 | `ORCAMENTO` |",
                ]
            )
            extra = sh.get("extra", {})
            if extra:
                lines.append("")
                lines.append(
                    f"- **Validações Extras:** Delegadoras divergentes=`{len(extra.get('delegadoras_diff', []))}`, "
                    f"Custas=`{extra.get('custas_match', 0)}/{extra.get('custas_checked', 0)}`, "
                    f"Depósitos=`{extra.get('depositos_match', 0)}/{extra.get('depositos_checked', 0)}`, "
                    f"Cancelados=`{extra.get('cancelados_match', 0)}/{extra.get('cancelados_checked', 0)}`"
                )
        lines.append("")

    if report.simulator_report:
        sim = report.simulator_report
        lines.extend(["## 3. Simulador de Sistema de Origem (Inserção Antiga vs Nova)", ""])
        if sim.get("mode") == "generic":
            scns = sim.get("scenarios", [])
            lines.append(f"- **Cenários:** {len(scns)} | **Diferenças:** {sim.get('diff_count', 0)}")
            lines.extend(["", "| Cenário | Status | Linhas Antiga | Linhas Nova |", "|---|---|---:|---:|"])
            for s in scns:
                lines.append(
                    f"| `{s.get('id')}` — {s.get('label')} | {s.get('status')} | {s.get('rows_old')} | {s.get('rows_new')} |"
                )
        else:
            comp = sim.get("comparison", {})
            catalog = sim.get("catalog", {})
            details_map = sim.get("scenario_details") or SCENARIO_DETAILS
            counts = {"IDÊNTICO": 0, "CORREÇÃO": 0, "PADRONIZAÇÃO": 0, "NOVOS_TRIBUTOS_2027": 0, "ATENÇÃO": 0}
            rows_md: list[str] = []
            guide_md: list[str] = []
            for cid, cdata in comp.items():
                d_areas = list((cdata.get("diffs") or {}).keys())
                cls_info = cdata.get("classification") or classify_scenario_diff(cid, cdata)
                st_lbl = cls_info.get("status", "ATENÇÃO")
                reason = cls_info.get("reason", "")
                counts[st_lbl] = counts.get(st_lbl, 0) + 1
                rows_md.append(
                    f"| `{cid}` | {catalog.get(cid, cid)} | **{st_lbl}** | {', '.join(d_areas) if d_areas else '-'} | {reason} |"
                )
                det = details_map.get(cid)
                if det:
                    guide_md.append(
                        f"- **`{cid}` ({det.get('resumo', catalog.get(cid, cid))})**: {det.get('objetivo', '')} "
                        f"*Massa:* {det.get('dados', '')} *Comparação:* {det.get('validacoes', '')}"
                    )
            lines.append(
                f"- **Resumo:** Idênticos=`{counts['IDÊNTICO']}` | Correções=`{counts['CORREÇÃO']}` | "
                f"Padronizações=`{counts['PADRONIZAÇÃO']}` | 2027=`{counts['NOVOS_TRIBUTOS_2027']}` | "
                f"Atenção/Regressão=`{counts['ATENÇÃO']}`"
            )
            lines.extend(["", "| Cenário | Descrição | Classificação | Áreas com Diferença | Diagnóstico |", "|---|---|---|---|---|"])
            lines.extend(rows_md)
            if guide_md:
                lines.extend(["", "### Explicação dos cenários simulados", ""])
                lines.extend(guide_md)
        lines.append("")

    return "\n".join(lines)


def export_html(report: ValidationRunReport) -> str:
    md_text = export_markdown(report)
    verdict = report.verdict.upper()
    badge_cls = "ok" if verdict == "APROVADO" else ("warn" if "ALERTA" in verdict else "err")

    sections: list[str] = []
    if report.update_report:
        up = report.update_report
        steps_rows = "".join(
            f"<tr><td><code>{html.escape(str(s.get('execorder', '')))}</code></td>"
            f"<td>{html.escape(str(s.get('version_label', '')))}</td>"
            f"<td><span class='pill {s.get('status', '').lower()}'>{html.escape(str(s.get('status', '')))}</span></td>"
            f"<td>{s.get('duration_ms', 0)} ms</td>"
            f"<td>{html.escape(str(s.get('message', '')))}</td></tr>"
            for s in up.get("steps", [])
        )
        sections.append(
            f"""
            <section class="card">
              <h2>1. Atualização de Versão</h2>
              <p><strong>Versão:</strong> <code>{html.escape(str(up.get('version_before', {}).get('label', '?')))}</code>
              &rarr; <code>{html.escape(str(up.get('version_after', {}).get('label', '?')))}</code> |
              <strong>OK:</strong> {up.get('ok_count', 0)} |
              <strong>Ignorados:</strong> {up.get('ignored_count', 0)} |
              <strong>Erros:</strong> {up.get('error_count', 0)} |
              <strong>Alterações no Schema:</strong> {(up.get('schema_diff') or {}).get('total_changes', 0)}</p>
              <details {'open' if up.get('error_count', 0) > 0 else ''}>
                <summary>Itens XML executados ({len(up.get('steps', []))})</summary>
                <table><thead><tr><th>ExecOrder</th><th>Versão</th><th>Status</th><th>Tempo</th><th>Mensagem</th></tr></thead>
                <tbody>{steps_rows or '<tr><td colspan="5">Nenhum item XML pendente.</td></tr>'}</tbody></table>
              </details>
            </section>
            """
        )

    if report.shadow_report:
        sh = report.shadow_report
        if sh.get("mode") == "generic":
            rows = "".join(
                f"<tr><td><code>{html.escape(c.get('id', ''))}</code></td><td>{html.escape(c.get('label', ''))}</td>"
                f"<td>{html.escape(c.get('status', ''))}</td><td>{c.get('rows_before', 0)}</td><td>{c.get('rows_after', 0)}</td></tr>"
                for c in sh.get("checks", [])
            )
            sections.append(
                f"""<section class="card"><h2>2. Shadow Replay (Genérico)</h2>
                <table><thead><tr><th>ID</th><th>Check</th><th>Status</th><th>Antes</th><th>Depois</th></tr></thead>
                <tbody>{rows}</tbody></table></section>"""
            )
        else:
            d = sh.get("diffs", {})
            sections.append(
                f"""
                <section class="card">
                  <h2>2. Shadow Replay — Base Antiga vs Base Nova ({html.escape(str(sh.get('estado', '')))})</h2>
                  <table>
                    <thead><tr><th>Área</th><th>Amostra</th><th>Divergências Reais</th><th>Novos Tributos 2027</th></tr></thead>
                    <tbody>
                      <tr><td>Recibos</td><td>{d.get('rec_total', 0)}</td><td>{d.get('rec_real_diff', 0)}</td><td>{d.get('rec_2027_new_tax', 0)}</td></tr>
                      <tr><td>Encaminhamentos</td><td>{d.get('enc_total', 0)}</td><td>{d.get('enc_real_diff', 0)}</td><td>0</td></tr>
                      <tr><td>Multi-encaminhamento</td><td>{d.get('multi_total', 0)}</td><td>{d.get('multi_real_diff', 0)}</td><td>0</td></tr>
                      <tr><td>Movimentações</td><td>{d.get('mov_total', 0)}</td><td>{d.get('mov_real_diff', 0)}</td><td>0</td></tr>
                      <tr><td>Orçamentos</td><td>{d.get('orc_total', 0)}</td><td>{d.get('orc_real_diff', 0)}</td><td>0</td></tr>
                    </tbody>
                  </table>
                </section>
                """
            )

    if report.simulator_report:
        sim = report.simulator_report
        if sim.get("mode") == "generic":
            rows = "".join(
                f"<tr><td><code>{html.escape(s.get('id', ''))}</code></td><td>{html.escape(s.get('label', ''))}</td>"
                f"<td>{html.escape(s.get('status', ''))}</td><td>{s.get('rows_old', 0)}</td><td>{s.get('rows_new', 0)}</td></tr>"
                for s in sim.get("scenarios", [])
            )
            sections.append(
                f"""<section class="card"><h2>3. Simulador de Origem (Genérico)</h2>
                <table><thead><tr><th>ID</th><th>Cenário</th><th>Status</th><th>Antiga</th><th>Nova</th></tr></thead>
                <tbody>{rows}</tbody></table></section>"""
            )
        else:
            comp = sim.get("comparison", {})
            cat = sim.get("catalog", {})
            details_map = sim.get("scenario_details") or SCENARIO_DETAILS
            counts = {"IDÊNTICO": 0, "CORREÇÃO": 0, "PADRONIZAÇÃO": 0, "NOVOS_TRIBUTOS_2027": 0, "ATENÇÃO": 0}
            rows = []
            for cid, cdata in comp.items():
                areas = list((cdata.get("diffs") or {}).keys())
                cls_info = cdata.get("classification") or classify_scenario_diff(cid, cdata)
                lbl = cls_info.get("status", "ATENÇÃO")
                reason = cls_info.get("reason", "")
                counts[lbl] = counts.get(lbl, 0) + 1
                pill_cls = (
                    "ok"
                    if lbl in ("IDÊNTICO", "CORREÇÃO")
                    else ("info" if lbl in ("PADRONIZAÇÃO", "NOVOS_TRIBUTOS_2027") else "error")
                )
                det = details_map.get(cid) or {}
                obj_html = f"<div class='sub'><strong>O que faz:</strong> {html.escape(det['objetivo'])}</div>" if det.get("objetivo") else ""
                dat_html = f"<div class='sub'><strong>Massa:</strong> {html.escape(det['dados'])}</div>" if det.get("dados") else ""
                rows.append(
                    f"<tr><td><code>{html.escape(cid)}</code></td>"
                    f"<td><strong>{html.escape(cat.get(cid, cid))}</strong>{obj_html}{dat_html}</td>"
                    f"<td><span class='pill {pill_cls}'>{html.escape(lbl)}</span></td>"
                    f"<td>{html.escape(', '.join(areas) if areas else '-')}</td>"
                    f"<td>{html.escape(reason)}</td></tr>"
                )
            sections.append(
                f"""<section class="card"><h2>3. Simulador de Sistema de Origem</h2>
                <p><strong>Idênticos:</strong> {counts['IDÊNTICO']} &bull; <strong>Correções:</strong> {counts['CORREÇÃO']} &bull;
                <strong>Padronizações:</strong> {counts['PADRONIZAÇÃO']} &bull; <strong>2027 (CBS/IBS):</strong> {counts['NOVOS_TRIBUTOS_2027']} &bull;
                <strong>Atenção/Regressão:</strong> {counts['ATENÇÃO']}</p>
                <table><thead><tr><th>Cenário</th><th>Descrição &amp; Explicação</th><th>Classificação</th><th>Áreas com Diferença</th><th>Diagnóstico</th></tr></thead>
                <tbody>{''.join(rows)}</tbody></table></section>"""
            )

    return f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>SkyDbValidator — {html.escape(report.run_id)}</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: #f6f8fa; color: #1f2328; margin: 0; padding: 24px; }}
    .wrap {{ max-width: 1120px; margin: 0 auto; }}
    .header {{ background: #fff; border: 1px solid #d0d7de; border-radius: 10px; padding: 20px 24px; margin-bottom: 18px; display: flex; justify-content: space-between; align-items: center; }}
    .card {{ background: #fff; border: 1px solid #d0d7de; border-radius: 10px; padding: 18px 22px; margin-bottom: 16px; }}
    .badge {{ padding: 6px 14px; border-radius: 999px; font-weight: 600; font-size: 13px; }}
    .badge.ok {{ background: #dafbe1; color: #116329; }}
    .badge.warn {{ background: #fff8c5; color: #7d4e00; }}
    .badge.err {{ background: #ffebe9; color: #82071e; }}
    .pill {{ padding: 2px 8px; border-radius: 999px; font-size: 12px; font-weight: 600; }}
    .pill.ok {{ background: #dafbe1; color: #116329; }}
    .pill.info {{ background: #ddf4ff; color: #0969da; }}
    .pill.ignored {{ background: #fff8c5; color: #7d4e00; }}
    .pill.error {{ background: #ffebe9; color: #82071e; }}
    table {{ width: 100%; border-collapse: collapse; margin-top: 10px; font-size: 13px; }}
    th, td {{ border-bottom: 1px solid #d8dee4; padding: 8px 10px; text-align: left; vertical-align: top; }}
    th {{ background: #f6f8fa; font-weight: 600; }}
    .sub {{ color: #57606a; font-size: 12px; margin-top: 3px; }}
    pre {{ background: #f6f8fa; border: 1px solid #d0d7de; border-radius: 8px; padding: 12px; overflow-x: auto; font-size: 12px; }}
  </style>
</head>
<body>
  <div class="wrap">
    <div class="header">
      <div>
        <h1 style="margin:0 0 6px 0;font-size:22px;">SkyDbValidator — {html.escape(report.db_label or report.db_id)}</h1>
        <div style="color:#57606a;font-size:13px;">
          Run: <code>{html.escape(report.run_id)}</code> &bull;
          Tipo: <code>{html.escape(report.run_type)}</code> &bull;
          Sistema: <code>{html.escape(report.system_id)}</code> &bull;
          Firebird: <code>{html.escape(report.fb_version)}</code> &bull;
          Duração: {report.elapsed_s}s &bull; {html.escape(report.created_at)}
        </div>
      </div>
      <span class="badge {badge_cls}">{html.escape(verdict)}</span>
    </div>
    {''.join(sections)}
    <details class="card">
      <summary>Versão Markdown para Redmine</summary>
      <pre>{html.escape(md_text)}</pre>
    </details>
  </div>
</body>
</html>
"""
