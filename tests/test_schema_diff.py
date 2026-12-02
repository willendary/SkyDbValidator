# -*- coding: utf-8 -*-
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.models import DbVersionInfo, SchemaSnapshot
from core.schema_diff import compute_schema_diff, resolve_column_type


class SchemaDiffTests(unittest.TestCase):
    def test_column_type_resolution(self):
        self.assertEqual(resolve_column_type(16, 1, 8, 0, 18, -4, 0), "NUMERIC(18,4)")
        self.assertEqual(resolve_column_type(37, 0, 100, 100, 0, 0, 1), "VARCHAR(100) NOT NULL")
        self.assertEqual(resolve_column_type(261, 1, 8, 0, 0, 0, 0), "BLOB TEXT")

    def test_compute_schema_diff_detects_all_changes(self):
        before = SchemaSnapshot(
            tables=["RECIBOS", "TRIBUTOSESTADUAIS"],
            views=["VW_A"],
            columns={
                "TRIBUTOSESTADUAIS.ALIQUOTA": "NUMERIC(15,2)",
                "RECIBOS.TOTALISSQN": "NUMERIC(15,2)",
            },
            indices={"IDX_1": "RECIBOS|uniq=0|inact=0|cols=(NUMERORECIBO)"},
            procedures={"OBTERTOTENCAMINHA": "io=5:16|src=100:abc"},
            triggers={"TRG_1": "rel=RECIBOS|type=1|inact=0|src=50:111"},
            generators=["CODIGOTRIBUTOSESTADUAIS"],
            ctrldb_version=DbVersionInfo(
                has_ctrldb=True,
                major=2026,
                minor=11,
                release=19,
                item_id=1,
                execorder="2026011019001",
                pending_scripts=[],
                executed_scripts=["CriarContasCbsIbs"],
            ),
        )
        after = SchemaSnapshot(
            tables=["RECIBOS", "TRIBUTOSESTADUAIS", "NOVA_TABELA"],
            views=["VW_A"],
            columns={
                "TRIBUTOSESTADUAIS.ALIQUOTA": "NUMERIC(18,4)",
                "RECIBOS.TOTALISSQN": "NUMERIC(15,2)",
                "NOVA_TABELA.CODIGO": "INTEGER NOT NULL",
            },
            indices={"IDX_1": "RECIBOS|uniq=0|inact=0|cols=(NUMERORECIBO)"},
            procedures={"OBTERTOTENCAMINHA": "io=5:21|src=150:def"},
            triggers={"TRG_1": "rel=RECIBOS|type=1|inact=0|src=50:111"},
            generators=["CODIGOTRIBUTOSESTADUAIS", "CODIGONOVA_TABELA"],
            ctrldb_version=DbVersionInfo(
                has_ctrldb=True,
                major=2026,
                minor=11,
                release=20,
                item_id=2,
                execorder="2026011020002",
                pending_scripts=["CriarTributoIssEstadual"],
                executed_scripts=["CriarContasCbsIbs"],
            ),
        )
        diff = compute_schema_diff(before, after)
        self.assertEqual(diff.tables.added, ["NOVA_TABELA"])
        self.assertEqual(diff.columns.added, ["NOVA_TABELA.CODIGO"])
        self.assertEqual(len(diff.columns.modified), 1)
        self.assertEqual(diff.columns.modified[0]["name"], "TRIBUTOSESTADUAIS.ALIQUOTA")
        self.assertEqual(diff.columns.modified[0]["after"], "NUMERIC(18,4)")
        self.assertEqual(diff.procedures.modified[0]["name"], "OBTERTOTENCAMINHA")
        self.assertEqual(diff.generators.added, ["CODIGONOVA_TABELA"])
        self.assertEqual(diff.scripts.added, ["CriarTributoIssEstadual"])
        self.assertGreaterEqual(diff.total_changes, 6)


if __name__ == "__main__":
    unittest.main()
