# -*- coding: utf-8 -*-
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.models import ValidationRunReport
from core.reports import export_html, export_markdown
from core.runner import compute_overall_verdict
from systems.financeiro.origin_simulator import (
    SCENARIO_DETAILS,
    SCENARIO_ORDER,
    classify_scenario_diff,
)
from systems.financeiro.plugin import FinanceiroPlugin


class SimulatorClassificationTests(unittest.TestCase):
    def test_identical_scenario(self):
        c_res = {
            "diffs": {},
            "old": {"ORC": {"APAGAR": 262.5}},
            "new": {"ORC": {"APAGAR": 262.5}},
        }
        cls = classify_scenario_diff("C07_ORCAMENTO_COMPLETO", c_res)
        self.assertEqual(cls["status"], "IDÊNTICO")

    def test_tbl_er_alignment_is_correcao(self):
        c_res = {
            "diffs": {"TBL_ER": {"ISSQN": {"old": 0.0, "new": 7.51, "delta": 7.51}}},
            "old": {
                "OTE": {"ISSQN": 7.51, "APAGAR": 157.7},
                "TBL_ER": {"ISSQN": 0.0, "APAGAR": 150.19},
            },
            "new": {
                "OTE": {"ISSQN": 7.51, "APAGAR": 157.7},
                "TBL_ER": {"ISSQN": 7.51, "APAGAR": 157.7},
            },
        }
        cls = classify_scenario_diff("C01_ENC_SIMPLES_2026", c_res)
        self.assertEqual(cls["status"], "CORREÇÃO")

    def test_multi_enc_c08_tbl_er_alignment_is_correcao(self):
        c_res = {
            "diffs": {"TBL_ER": {"ISSQN": {"old": 0.0, "new": 6.02, "delta": 6.02}}},
            "old": {
                "OTE": {"EMOL": 201.0, "ISSQN": 10.05, "APAGAR": 211.05},
                "TBL_ER": {"EMOL": 120.33, "ISSQN": 0.0, "ENC": 120.33, "APAGAR": 120.33},
            },
            "new": {
                "OTE": {"EMOL": 201.0, "ISSQN": 10.05, "APAGAR": 211.05},
                "TBL_ER": {"EMOL": 120.33, "ISSQN": 6.02, "ENC": 126.35, "APAGAR": 126.35},
                "OTR": {"APAGAR": 211.05},
                "TBL_REC": {"APAGAR": 211.05},
                "MOV": {"SUM": 211.05},
            },
        }
        cls = classify_scenario_diff("C08_MULTI_ENCAMINHAMENTO_RECIBO", c_res)
        self.assertEqual(cls["status"], "CORREÇÃO")

    def test_receipt_cash_closure_fix_is_correcao(self):
        c_res = {
            "diffs": {"OTR": {"APAGAR": {"old": 215.0, "new": 240.0, "delta": 25.0}}},
            "old": {
                "OTE": {"APAGAR": 240.0, "ISSQN": 10.0},
                "TBL_ER": {"APAGAR": 200.0, "ISSQN": 0.0},
                "OTR": {"APAGAR": 215.0},
                "TBL_REC": {"APAGAR": 215.0},
                "MOV": {"SUM": 240.0},
            },
            "new": {
                "OTE": {"APAGAR": 240.0, "ISSQN": 10.0},
                "TBL_ER": {"APAGAR": 240.0, "ISSQN": 10.0},
                "OTR": {"APAGAR": 240.0},
                "TBL_REC": {"APAGAR": 240.0},
                "MOV": {"SUM": 240.0},
            },
        }
        cls = classify_scenario_diff("C04_TRIBUTOS_ORIGEM_FRJ_FUNDEP_2026", c_res)
        self.assertEqual(cls["status"], "CORREÇÃO")

    def test_new_base_otr_vs_mov_mismatch_is_atencao(self):
        c_res = {
            "diffs": {"OTR": {"APAGAR": {"old": 210.0, "new": 215.0, "delta": 5.0}}},
            "old": {
                "OTE": {"APAGAR": 210.0, "ISSQN": 10.0},
                "TBL_ER": {"APAGAR": 210.0, "ISSQN": 10.0},
                "OTR": {"APAGAR": 210.0},
                "MOV": {"SUM": 210.0},
            },
            "new": {
                "OTE": {"APAGAR": 215.0, "ISSQN": 10.0},
                "TBL_ER": {"APAGAR": 215.0, "ISSQN": 10.0},
                "OTR": {"APAGAR": 215.0},
                "TBL_REC": {"APAGAR": 215.0},
                "MOV": {"SUM": 210.0},
            },
        }
        cls = classify_scenario_diff("C04_TRIBUTOS_ORIGEM_FRJ_FUNDEP_2026", c_res)
        self.assertEqual(cls["status"], "ATENÇÃO")
        self.assertIn("Caixa", cls["reason"])

    def test_c09_estorno_gratuito_issqn_fix_is_correcao(self):
        c_res = {
            "diffs": {"OTR": {"ISSQN": {"old": 35.0, "new": 15.0, "delta": -20.0}}},
            "old": {"OTR": {"ISSQN": 35.0, "APAGAR": 335.0}},
            "new": {
                "OTE": {"ISSQN": 15.0, "APAGAR": 315.0},
                "TBL_ER": {"ISSQN": 15.0, "APAGAR": 315.0},
                "OTR": {"ISSQN": 15.0, "APAGAR": 315.0},
                "TBL_REC": {"ISSQN": 15.0, "APAGAR": 315.0},
                "MOV": {"SUM": 315.0},
            },
        }
        cls = classify_scenario_diff("C09_DEBITO_ESTORNO_E_GRATUITO", c_res)
        self.assertEqual(cls["status"], "CORREÇÃO")

    def test_deposit_sign_and_cancelled_forwarding_are_padronizacao(self):
        c05 = {
            "diffs": {"OTE": {"DEP": {"old": -150.0, "new": 150.0, "delta": 300.0}}},
            "old": {"OTE": {"DEP": -150.0, "APAGAR": 165.0}},
            "new": {
                "OTE": {"DEP": 150.0, "APAGAR": 165.0, "ISSQN": 15.0},
                "TBL_ER": {"DEP": -150.0, "APAGAR": 165.0, "ISSQN": 15.0},
                "OTR": {"APAGAR": 165.0},
                "TBL_REC": {"APAGAR": 165.0},
                "MOV": {"SUM": 165.0},
            },
        }
        self.assertEqual(classify_scenario_diff("C05_DEPOSITO_ANTECIPADO_E_RECIBO", c05)["status"], "PADRONIZAÇÃO")

        c10b = {
            "diffs": {"OTE": {"APAGAR": {"old": 105.0, "new": 0.0, "delta": -105.0}}},
            "old": {"OTR": {"APAGAR": 105.0}},
            "new": {
                "OTE": {"APAGAR": 0.0, "ISSQN": 0.0},
                "TBL_ER": {"APAGAR": 0.0, "ISSQN": 0.0},
                "OTR": {"APAGAR": 105.0},
                "TBL_REC": {"APAGAR": 105.0},
            },
        }
        self.assertEqual(classify_scenario_diff("C10B_RECIBO_CANCELADO_COM_FRJ", c10b)["status"], "PADRONIZAÇÃO")

    def test_2027_and_unexpected_regression(self):
        c11 = {
            "diffs": {"OTE": {"APAGAR": {"old": 475.0, "new": 531.5, "delta": 56.5}}},
            "old": {"OTE": {"APAGAR": 475.0}},
            "new": {
                "OTE": {"APAGAR": 531.5, "ISSQN": 25.0},
                "TBL_ER": {"APAGAR": 531.5, "ISSQN": 25.0},
                "OTR": {"APAGAR": 531.5},
                "TBL_REC": {"APAGAR": 531.5},
                "MOV": {"SUM": 531.5},
            },
        }
        self.assertEqual(classify_scenario_diff("C11_FLUXO_2027_FALLBACK", c11)["status"], "NOVOS_TRIBUTOS_2027")

        reg = {
            "diffs": {"OTE": {"EMOL": {"old": 150.0, "new": 140.0, "delta": -10.0}}},
            "old": {"OTE": {"EMOL": 150.0, "APAGAR": 157.5}},
            "new": {
                "OTE": {"EMOL": 140.0, "APAGAR": 147.0, "ISSQN": 7.0},
                "TBL_ER": {"EMOL": 140.0, "APAGAR": 147.0, "ISSQN": 7.0},
            },
        }
        self.assertEqual(classify_scenario_diff("C01_ENC_SIMPLES_2026", reg)["status"], "ATENÇÃO")

    def test_verdict_uses_attention_count(self):
        self.assertEqual(
            compute_overall_verdict(sim_dict={"mode": "financeiro", "attention_count": 0, "diff_non_2027_count": 11}),
            "APROVADO",
        )
        self.assertEqual(
            compute_overall_verdict(sim_dict={"mode": "financeiro", "attention_count": 1, "diff_non_2027_count": 1}),
            "APROVADO_COM_ALERTAS",
        )

    def test_all_scenarios_have_complete_explanations(self):
        for cid in SCENARIO_ORDER:
            det = SCENARIO_DETAILS.get(cid)
            self.assertIsNotNone(det, f"Missing SCENARIO_DETAILS for {cid}")
            for field in ("resumo", "objetivo", "dados", "validacoes"):
                self.assertTrue((det.get(field) or "").strip(), f"Empty {field} in {cid}")

        listed = FinanceiroPlugin().list_scenarios()
        self.assertEqual(len(listed), len(SCENARIO_ORDER))
        for item in listed:
            self.assertTrue(item.get("objetivo"))
            self.assertTrue(item.get("dados"))
            self.assertTrue(item.get("validacoes"))

        rep = ValidationRunReport(
            run_id="20261202_test_sim",
            created_at="2026-12-02 10:50:00",
            run_type="origin_simulator",
            system_id="financeiro",
            db_id="TEST",
            db_label="Base Teste",
            fb_version="5.0",
            verdict="APROVADO",
            elapsed_s=1.0,
            simulator_report={
                "mode": "financeiro",
                "estado": "RS",
                "catalog": {"C01_ENC_SIMPLES_2026": SCENARIO_DETAILS["C01_ENC_SIMPLES_2026"]["resumo"]},
                "comparison": {
                    "C01_ENC_SIMPLES_2026": {
                        "diffs": {},
                        "old": {},
                        "new": {},
                    }
                },
            },
        )
        md = export_markdown(rep)
        ht = export_html(rep)
        self.assertIn("Explicação dos cenários simulados", md)
        self.assertIn(SCENARIO_DETAILS["C01_ENC_SIMPLES_2026"]["objetivo"], md)
        self.assertIn(SCENARIO_DETAILS["C01_ENC_SIMPLES_2026"]["objetivo"], ht)


if __name__ == "__main__":
    unittest.main()
