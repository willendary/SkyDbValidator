# -*- coding: utf-8 -*-
import json
import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.config import load_config
from core.firebird import FirebirdManager
from core.models import FirebirdEngine, ValidationRunReport
from core.reports import export_html, export_json, export_markdown
from core.storage import RunStorage
from systems.base import PluginRegistry


class ReportsAndSafetyTests(unittest.TestCase):
    def test_safety_guard_blocks_source_and_outside_temp(self):
        with tempfile.TemporaryDirectory() as tmp:
            mgr = FirebirdManager({"2.5": FirebirdEngine("2.5", "isql", "gfix", tmp)}, tmp)
            outside = pathlib.Path(tmp).parent / "real_client_db.fdb"
            with self.assertRaises(PermissionError):
                mgr.assert_is_disposable_copy(outside, outside)
            inside = pathlib.Path(tmp) / "copy.fdb"
            resolved = mgr.assert_is_disposable_copy(inside, outside)
            self.assertEqual(resolved, inside.resolve())

    def test_storage_and_report_exports(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = RunStorage(tmp)
            rep = ValidationRunReport(
                run_id="20261202_100000_full_TEST",
                created_at="2026-12-02 10:00:00",
                run_type="full",
                system_id="financeiro",
                db_id="TEST_DB",
                db_label="Base Teste",
                fb_version="5.0",
                verdict="APROVADO",
                elapsed_s=12.4,
                update_report={
                    "verdict": "APROVADO",
                    "version_before": {"label": "2026.11.19 #1"},
                    "version_after": {"label": "2026.11.20 #2"},
                    "pending_count": 1,
                    "ok_count": 1,
                    "ignored_count": 0,
                    "error_count": 0,
                    "steps": [
                        {
                            "execorder": "2026011020001",
                            "version_label": "2026.11.20 #1",
                            "status": "OK",
                            "duration_ms": 25.0,
                            "sql": "SELECT 1 FROM RDB$DATABASE;",
                            "message": "OK",
                        }
                    ],
                    "schema_diff": {"total_changes": 1},
                    "pending_scripts_after": [],
                },
            )
            store.save_run(rep)
            listed = store.list_runs()
            self.assertEqual(len(listed), 1)
            loaded = store.load_run(rep.run_id)
            self.assertIsNotNone(loaded)
            self.assertEqual(loaded.verdict, "APROVADO")

            md = export_markdown(loaded)
            ht = export_html(loaded)
            js = json.loads(export_json(loaded))
            self.assertIn("2026.11.20", md)
            self.assertIn("<html", ht)
            self.assertEqual(js["run_id"], rep.run_id)
            self.assertTrue(store.delete_run(rep.run_id))

    def test_plugins_and_example_config_load(self):
        cfg = load_config(ROOT)
        self.assertGreaterEqual(len(cfg.engines), 1)
        fin = PluginRegistry.get("financeiro")
        gen = PluginRegistry.get("generic")
        self.assertEqual(fin.id, "financeiro")
        self.assertEqual(gen.id, "generic")
        self.assertEqual(len(fin.list_scenarios()), 14)


if __name__ == "__main__":
    unittest.main()
