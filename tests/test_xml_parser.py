# -*- coding: utf-8 -*-
import sys
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.xml_parser import (
    filter_pending_items,
    format_execorder,
    parse_sky_xml_text,
    parse_target_version,
    prepare_isql_script_for_item,
    split_sql_statements,
)


class XmlParserTests(unittest.TestCase):
    def test_parses_multiline_and_unescaped_sql(self):
        xml = """<?xml version="1.0" encoding="iso-8859-1"?>
<DATAPACKET Version="1.0">
   <item MAJORVERSION="" MINORVERSION="" RELEASE="" ID="" SQL="" EXECORDER="000000000" />
   <item MAJORVERSION="2026" MINORVERSION="11" RELEASE="20" ID="2" SQL="INSERT INTO CTRLDB (SECAO, IDENTIFICADOR, VALOR) VALUES ('SCRIPTS', 'Teste', '0');" EXECORDER="2026011020002" />
   <item MAJORVERSION="2026" MINORVERSION="11" RELEASE="20" ID="1" SQL="ALTER TABLE TRIBUTOSESTADUAIS ADD X NUMERIC(18,4);
UPDATE TAB SET A = 1 WHERE X < 10 AND Y > 2 AND Z <> 'a/>b';" EXECORDER="2026011020001" />
</DATAPACKET>
"""
        items = parse_sky_xml_text(xml)
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0].execorder, "2026011020001")
        self.assertIn("X < 10 AND Y > 2 AND Z <> 'a/>b'", items[0].sql)
        self.assertEqual(items[1].execorder, "2026011020002")

    def test_filter_pending_with_target_cutoff(self):
        xml = """
<DATAPACKET>
  <item MAJORVERSION="2026" MINORVERSION="11" RELEASE="18" ID="1" SQL="SELECT 1 FROM RDB$DATABASE;" EXECORDER="2026011018001" />
  <item MAJORVERSION="2026" MINORVERSION="11" RELEASE="19" ID="1" SQL="SELECT 2 FROM RDB$DATABASE;" EXECORDER="2026011019001" />
  <item MAJORVERSION="2026" MINORVERSION="11" RELEASE="20" ID="1" SQL="SELECT 3 FROM RDB$DATABASE;" EXECORDER="2026011020001" />
</DATAPACKET>
"""
        items = parse_sky_xml_text(xml)
        cur = format_execorder(2026, 11, 18, 1)
        pending = filter_pending_items(items, cur, target_version="2026.11.19")
        self.assertEqual([i.execorder for i in pending], ["2026011019001"])
        self.assertEqual(parse_target_version("2026.11.20.2"), "2026011020002")

    def test_split_and_auto_commit_after_ddl(self):
        sql = """
ALTER TABLE TRIBUTOSESTADUAIS ALTER COLUMN ALIQUOTA TYPE NUMERIC(18,4);
INSERT INTO CTRLDB (SECAO, IDENTIFICADOR, VALOR) VALUES ('A', 'B;C', '1');
SET TERM ^ ;
EXECUTE BLOCK AS
BEGIN
  UPDATE CTRLDB SET VALOR = '1';
END^
SET TERM ; ^
"""
        stmts = split_sql_statements(sql)
        self.assertGreaterEqual(len(stmts), 4)
        prepared = prepare_isql_script_for_item(sql)
        self.assertIn("ALTER TABLE TRIBUTOSESTADUAIS ALTER COLUMN ALIQUOTA TYPE NUMERIC(18,4);\nCOMMIT;\nINSERT INTO CTRLDB", prepared)
        self.assertTrue(prepared.endswith("COMMIT;\nEXIT;\n"))


if __name__ == "__main__":
    unittest.main()
