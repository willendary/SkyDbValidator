# -*- coding: utf-8 -*-
"""Headless CLI entrypoint for SkyDbValidator."""
from __future__ import annotations

import argparse
import pathlib
import sys

from core.config import PROJECT_ROOT, load_config
from core.firebird import FirebirdManager
from core.reports import export_html, export_json, export_markdown
from core.runner import execute_validation_pipeline
from core.updater import UpdateEngine


def _print_banner(msg: str) -> None:
    print(f"[SkyDbValidator] {msg}", flush=True)


def _export_outputs(report, export_dir: str | None) -> None:
    if not export_dir:
        return
    out_dir = pathlib.Path(export_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / f"{report.run_id}.md").write_text(export_markdown(report), encoding="utf-8")
    (out_dir / f"{report.run_id}.html").write_text(export_html(report), encoding="utf-8")
    (out_dir / f"{report.run_id}.json").write_text(export_json(report), encoding="utf-8")
    _print_banner(f"Relatórios exportados em: {out_dir}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="skydbval",
        description="SkyDbValidator — Atualização de versão Firebird, Schema Diff, Shadow Replay & Simulador de Origem",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    for name in ("inspect", "update", "shadow", "simulate", "full"):
        sp = sub.add_parser(name)
        sp.add_argument("--db", required=True, help="ID do banco configurado em config.local.json")
        sp.add_argument("--system", default="", help="ID do perfil de sistema (padrão: sistema do banco)")
        sp.add_argument("--xml", default="", help="Caminho alternativo para o XML de atualização")
        sp.add_argument("--target-version", default="", help="Versão alvo opcional (ex: 2026.11.20)")
        if name in ("update", "full"):
            sp.add_argument("--stop-on-error", action="store_true", help="Interrompe no primeiro erro fatal")
            sp.add_argument("--no-hook", action="store_true", help="Não executa post_update_command")
        if name in ("simulate", "full"):
            sp.add_argument("--scenarios", default="", help="IDs separados por vírgula (ex: C01_ENC_SIMPLES_2026)")
        if name != "inspect":
            sp.add_argument("--export-dir", default="", help="Diretório opcional para exportar MD/HTML/JSON")

    args = parser.parse_args(argv)
    cfg = load_config(PROJECT_ROOT)
    db = cfg.get_database(args.db)
    profile = cfg.get_system(args.system or db.system_id)

    if args.command == "inspect":
        xml_path = args.xml or profile.xml_path
        fb_mgr = FirebirdManager(cfg.engines, cfg.temp_dir)
        updater = UpdateEngine(fb_mgr)
        ver, pending = updater.preview_pending(db, xml_path, target_version=args.target_version)
        _print_banner(f"Banco: {db.id} ({db.fb_version}) | Versão CTRLDB atual: {ver.label}")
        _print_banner(f"Scripts pendentes CTRLDB ({len(ver.pending_scripts)}): {', '.join(ver.pending_scripts) or 'nenhum'}")
        _print_banner(f"Itens XML pendentes ({len(pending)}):")
        for it in pending[:30]:
            print(f"  - {it.execorder} ({it.version_label}): {it.sql.splitlines()[0][:90]}")
        if len(pending) > 30:
            print(f"  ... (+{len(pending) - 30} itens)")
        return 0

    scenarios = [s.strip() for s in getattr(args, "scenarios", "").split(",") if s.strip()] or None
    report = execute_validation_pipeline(
        cfg=cfg,
        db=db,
        profile=profile,
        run_update=args.command in ("update", "full"),
        run_shadow=args.command in ("shadow", "full"),
        run_simulator=args.command in ("simulate", "full"),
        target_version=args.target_version,
        xml_override=args.xml,
        continue_on_error=not getattr(args, "stop_on_error", False),
        run_post_hook=not getattr(args, "no_hook", False),
        selected_scenarios=scenarios,
        progress_cb=lambda msg, pct: _print_banner(f"[{int(pct * 100):3d}%] {msg}"),
    )
    _export_outputs(report, getattr(args, "export_dir", ""))
    _print_banner(f"CONCLUÍDO | Run={report.run_id} | Veredito={report.verdict} | Tempo={report.elapsed_s}s")
    return 1 if report.verdict == "FALHOU" else 0


if __name__ == "__main__":
    sys.exit(main())
