# -*- coding: utf-8 -*-
"""Origin System Simulator (BASE ANTIGA vs BASE NOVA) for Sky Financeiro."""
from __future__ import annotations

import pathlib
import time
from typing import Any, Callable, Optional

from core.firebird import FirebirdManager
from core.models import DatabaseTarget, SystemProfile
from core.updater import UpdateEngine

ProgressCallback = Optional[Callable[[str, float], None]]

SCENARIO_DETAILS: dict[str, dict[str, str]] = {
    "C01_ENC_SIMPLES_2026": {
        "resumo": "Encaminhamento simples 2026 (emolumentos + ISSQN 5%)",
        "objetivo": "Simula um encaminhamento comum enviado pelo sistema de origem antes de 2027, verificando cálculo base de emolumentos, arredondamento/truncamento de ISSQN e gravação automática em ENCAMINHARECIBOS.",
        "dados": "1 encaminhamento (data 15/11/2026) com 2 itens de emolumento: R$ 100,12 + R$ 50,07 (total R$ 150,19) e ISSQN 5%.",
        "validacoes": "Compara OBTERTOTENCAMINHA vs tabela ENCAMINHARECIBOS (ISSQN=7,51 ou 7,50 conforme regra da base, sem CBS/IBS).",
    },
    "C02A_RECIBO_REPASSE_T_2026": {
        "resumo": "Recibo com ISSQNREPASSE='T' (2026)",
        "objetivo": "Simula o ciclo completo de encaminhamento + emissão de recibo quando o ISSQN é repassado ao cliente (ISSQNREPASSE='T'), validando se cobrança e caixa fecham com o total.",
        "dados": "Encaminhamento + Recibo (R$ 100,12 + R$ 50,07 = R$ 150,19), ISSQN 5% e ISSQNREPASSE='T'.",
        "validacoes": "Compara OBTERTOTENCAMINHA, ENCAMINHARECIBOS, OBTERTOTAISRECIBO, RECIBOS e movimentação de caixa (OBTERLANCAMENTOSMOVIMENTACAO).",
    },
    "C02B_RECIBO_REPASSE_F_2026": {
        "resumo": "Recibo com ISSQNREPASSE='F' (2026)",
        "objetivo": "Simula emissão de recibo quando o cartório absorve o ISSQN sem repassar ao cliente (ISSQNREPASSE='F'), garantindo que TOTALRECIBO, TOTALAPAGAR e o Caixa não somem o ISSQN.",
        "dados": "Encaminhamento + Recibo (R$ 100,12 + R$ 50,07 = R$ 150,19), ISSQN 5% e ISSQNREPASSE='F'.",
        "validacoes": "Verifica TOTALISSQN calculado (informativo), ISSQNREPASSE=0, TOTALRECIBO/TOTALAPAGAR=150,19 e Caixa=150,19.",
    },
    "C03_ISSQN_POR_DENTRO_2026": {
        "resumo": "Cálculo ISSQN por dentro (ISSQNCALCULO='2')",
        "objetivo": "Valida a fórmula de ISSQN embutido 'por dentro' — valor / (1 - alíquota) - valor — tanto no encaminhamento quanto no recibo emitido.",
        "dados": "Encaminhamento + Recibo com ISSQNCALCULO='2', emolumento de R$ 200,00 e alíquota de 5% (ISSQN esperado ~10,53 ou 10,52).",
        "validacoes": "Compara cálculo por dentro nas procedures e tabelas do encaminhamento, recibo e movimento de caixa.",
    },
    "C04_TRIBUTOS_ORIGEM_FRJ_FUNDEP_2026": {
        "resumo": "Tributos pré-gravados na origem (FRJ/FUNDEP/ISSQN)",
        "objetivo": "Simula quando o sistema de origem já grava previamente FRJ, FUNDEP e ISSQN na tabela ENCAMINHALANCAMENTOSTRIBUTOS (ELT), garantindo que o Financeiro respeite e some esses tributos corretamente.",
        "dados": "Emolumento R$ 200,00 + ELT pré-gravado com FRJ=R$ 25,00, FUNDEP=R$ 5,00 e ISSQN=R$ 10,00 (ISS 5%).",
        "validacoes": "Confere se FRJ, FUNDEP e ISSQN aparecem preservados em OBTERTOTENCAMINHA, ENCAMINHARECIBOS, OBTERTOTAISRECIBO, RECIBOS e Caixa.",
    },
    "C05_DEPOSITO_ANTECIPADO_E_RECIBO": {
        "resumo": "Depósito antecipado + emissão de recibo vinculado",
        "objetivo": "Simula encaminhamento com pagamento antecipado (depósito prévio deduzido a débito), validando o abatimento em TOTALAPAGAR, o cálculo no comprovante de depósito e o reflexo no caixa.",
        "dados": "Emolumento R$ 300,00 (ISS 5% = R$ 15,00) + depósito antecipado de R$ 150,00 (DEBITOCREDITO='D', DEPOSITO='T') com comprovante 999001.",
        "validacoes": "Confere TOTALENCAMINHA/TOTALRECIBO=315,00, abatimento para TOTALAPAGAR=165,00, Caixa=165,00 e OBTERVALORTOTDEPOSITOENCAMINHA=150,00.",
    },
    "C06_COMPROVANTE_CUSTAS": {
        "resumo": "Comprovante de custas (emol + repasse + avulso + selo)",
        "objetivo": "Simula a rotina de Comprovante de Custas combinando emolumento tributável, repasse, item avulso sem emolumento e selo (em ENCAMINHALANCAMENTOSELOS ou selo SC).",
        "dados": "Emolumento R$ 180,00 (ISS 5%) + Repasse R$ 45,00 + Avulso R$ 20,00 + Selo R$ 12,00 vinculados ao comprovante 999002.",
        "validacoes": "Verifica separação entre EMOL, REP, LANC (avulso), SELO, ISSQN=9,00 e fechamento em OBTERTOTENCAMINHA vs ENCAMINHARECIBOS.",
    },
    "C07_ORCAMENTO_COMPLETO": {
        "resumo": "Orçamento (pendente + parcial emitido em recibo)",
        "objetivo": "Valida o cálculo de orçamento quando há simultaneamente um encaminhamento ainda pendente e outro já faturado em recibo (conferindo qual parcela compõe OBTERTOTAISORCAMENTO).",
        "dados": "Orçamento único com 2 encaminhamentos em 2026: R$ 150,00 pendente + R$ 250,00 emitido em recibo (ISS 5%).",
        "validacoes": "Compara todos os campos retornados por OBTERTOTAISORCAMENTO entre Base Antiga e Base Nova.",
    },
    "C08_MULTI_ENCAMINHAMENTO_RECIBO": {
        "resumo": "Múltiplos encaminhamentos agrupados em um recibo",
        "objetivo": "Simula a emissão de um único recibo agrupando dois encaminhamentos com valores quebrados, testando o ponto exato onde arredondar por item vs no total gera diferença de R$ 0,01 no ISSQN.",
        "dados": "Encaminhamento 1 (R$ 120,33) + Encaminhamento 2 (R$ 80,67) = R$ 201,00 no mesmo Recibo, ISSQN 5%.",
        "validacoes": "Compara OBTERTOTENCAMINHA com lista ('E1,E2'), ENCAMINHARECIBOS, OBTERTOTAISRECIBO, RECIBOS e Caixa.",
    },
    "C09_DEBITO_ESTORNO_E_GRATUITO": {
        "resumo": "Lançamento crédito/débito (estorno) + ato gratuito",
        "objetivo": "Testa se estornos parciais a débito (DEBITOCREDITO='D') abatem corretamente a base de cálculo do ISSQN e se atos gratuitos (COBRAREMOL='F') ficam de fora da tributação.",
        "dados": "Crédito R$ 500,00 + Débito/Estorno R$ 200,00 (emolumento líquido = R$ 300,00) + item gratuito R$ 100,00 com COBRAREMOL='F' e ISSQN 5%.",
        "validacoes": "Verifica se EMOL=300,00 e se ISSQN incide sobre os 300,00 líquidos (R$ 15,00), sem cobrar ISSQN sobre o estorno nem sobre o ato gratuito.",
    },
    "C10A_CANCELAMENTO_PARCIAL_ENC": {
        "resumo": "Encaminhamento ativo com lançamento cancelado",
        "objetivo": "Simula um encaminhamento ativo onde um de seus lançamentos foi cancelado (SITUACAO='C'), garantindo que o item cancelado não seja cobrado nem tributado.",
        "dados": "1 lançamento ativo (R$ 200,00, SITUACAO='P') + 1 lançamento cancelado (R$ 150,00, SITUACAO='C'), ISSQN 5%.",
        "validacoes": "Confere que apenas o lançamento ativo de R$ 200,00 entra em OBTERTOTENCAMINHA e ENCAMINHARECIBOS (APAGAR=210,00).",
    },
    "C10B_RECIBO_CANCELADO_COM_FRJ": {
        "resumo": "Recibo cancelado mantendo histórico tributário",
        "objetivo": "Simula encaminhamento e recibo cancelados (SITUACAO='C') com tributo FRJ gravado, verificando o comportamento do cancelamento nas procedures de encaminhamento e recibo.",
        "dados": "Encaminhamento cancelado (SITUACAO='C', R$ 100,00 + FRJ R$ 20,00 + ISSQN R$ 5,00) ligado a Recibo cancelado (SITUACAO='C').",
        "validacoes": "Compara OBTERTOTENCAMINHA, ENCAMINHARECIBOS, OBTERTOTAISRECIBO e RECIBOS entre Base Antiga e Base Nova.",
    },
    "C11_FLUXO_2027_FALLBACK": {
        "resumo": "Fluxo 2027 fallback automático (CBS/IBS sem ELT de origem)",
        "objetivo": "Simula operações a partir de 01/01/2027 quando a origem ainda NÃO preencheu ENCAMINHALANCAMENTOSTRIBUTOS, testando o cálculo automático via TRIBUTOSESTADUAIS ('IG') e propagação para recibo, orçamento e caixa.",
        "dados": "Data 02/01/2027: Orçamento + Encaminhamento + Recibo com Emol R$ 500,00 (ISS 5%), Repasse R$ 50,00 e Depósito R$ 100,00 (CBS 11,20% + IBS 0,10%).",
        "validacoes": "Valida geração automática de CBS=56,00, IBS=0,50, TOTALTRIBUTOS=81,50 e fechamento em R$ 531,50 no Encaminhamento, Recibo, Orçamento e Caixa.",
    },
    "C12_FLUXO_2027_COM_ELT_ORIGEM": {
        "resumo": "Fluxo 2027 com ELT preenchido em 6 casas decimais pela origem",
        "objetivo": "Simula operações em 2027 quando a origem envia ISS, CBS e IBS calculados em 6 casas decimais em ENCAMINHALANCAMENTOSTRIBUTOS, validando se o Financeiro preserva a precisão e fecha o centavo no caixa.",
        "dados": "Data 02/01/2027: Emol R$ 500,00 + ELT com VALORISS=25,123456, VALORCBS=55,555555 e VALORIBS=0,555555 (soma tributos 81,234566).",
        "validacoes": "Confere preservação exata das 6 casas em TISS/TCBS/TIBS/TTRIB, arredondamento para R$ 581,23 no documento e lançamento no Caixa (MOV) por tipo de tributo.",
    },
}

SCENARIO_CATALOG: dict[str, str] = {k: v["resumo"] for k, v in SCENARIO_DETAILS.items()}

SCENARIO_ORDER = list(SCENARIO_DETAILS.keys())


def _qrows(fb_mgr: FirebirdManager, db: DatabaseTarget, copy_path: pathlib.Path, sql: str) -> list[list[str]]:
    return [[c.strip() for c in ln.split("|")] for ln in fb_mgr.query_pipe(db, copy_path, sql)]


def _get_sim_meta(fb_mgr: FirebirdManager, db: DatabaseTarget, copy_path: pathlib.Path) -> dict[str, Any]:
    sql = """SET HEADING OFF;
SELECT 'ESTADO|' || COALESCE(TRIM(CAST(ESTADO AS VARCHAR(2))), '') FROM OBTERESTADO;
SELECT 'CFG|' || TRIM(IDENTIFICADOR) || '|' || COALESCE(TRIM(VALOR), '')
FROM FINANCEIRO
WHERE SECAO = 'PROCEDURESTOTAIS'
  AND IDENTIFICADOR IN (
    'USARPROCEDURESANTIGAS','FORMAARREDONDAMENTOISSQN','ARREDONDARISSQNTIPO',
    'ARREDONDARISSQNPORENCRECIBO','ARREDONDARISSQNPORENCAMINHA','VERIFICARDTPAGDEPOSITO'
  );
SELECT 'PARAM|' || TRIM(P.RDB$PROCEDURE_NAME) || '|' || TRIM(P.RDB$PARAMETER_NAME)
FROM RDB$PROCEDURE_PARAMETERS P
WHERE TRIM(P.RDB$PROCEDURE_NAME) IN (
    'OBTERTOTAISRECIBO', 'OBTERTOTENCAMINHA', 'ATUALIZARTOTAISENCAMINHA',
    'OBTERLANCAMENTOSMOVIMENTACAO', 'OBTERTOTAISORCAMENTO'
)
  AND P.RDB$PARAMETER_TYPE = 1;
SELECT 'IPARAM|' || TRIM(P.RDB$PROCEDURE_NAME) || '|' || TRIM(P.RDB$PARAMETER_NAME)
FROM RDB$PROCEDURE_PARAMETERS P
WHERE TRIM(P.RDB$PROCEDURE_NAME) IN (
    'OBTERTOTAISRECIBO', 'OBTERTOTENCAMINHA', 'ATUALIZARTOTAISENCAMINHA',
    'OBTERLANCAMENTOSMOVIMENTACAO', 'OBTERTOTAISORCAMENTO'
)
  AND P.RDB$PARAMETER_TYPE = 0;
SELECT 'COL|' || TRIM(RDB$RELATION_NAME) || '|' || TRIM(RDB$FIELD_NAME) || '|' || COALESCE(RDB$NULL_FLAG, 0)
FROM RDB$RELATION_FIELDS
WHERE TRIM(RDB$RELATION_NAME) IN (
    'ENCAMINHALANCAMENTOSTRIBUTOS','ENCAMINHARECIBOS','ENCAMINHALANCAMENTOS',
    'RECIBOS','RECIBOLANCAMENTOS','TRIBUTOSESTADUAIS','ORCAMENTO','ENCAMINHALANCAMENTOSELOS'
);
SELECT 'PROC|' || TRIM(RDB$PROCEDURE_NAME)
FROM RDB$PROCEDURES
WHERE TRIM(RDB$PROCEDURE_NAME) IN (
    'OBTERTOTAISRECIBO','OBTERTOTENCAMINHA','ATUALIZARTOTAISENCAMINHA',
    'OBTERLANCAMENTOSMOVIMENTACAO','OBTERTOTAISORCAMENTO','OBTERFRJLC807SC',
    'OBTERREPASSEISSQN','OBTERVALORTOTEMOLENCAMINHA','OBTERVALORTOTSELOENCAMINHA',
    'OBTERVALORTOTISSQNENCAMINHA','OBTERVALORTOTREPASSEENCAMINHA',
    'OBTERVALORTOTDEPOSITOENCAMINHA','OBTERVALORTOTLANCENCAMINHA'
);
SELECT 'MAXIDS|' ||
  (SELECT COALESCE(MAX(NUMEROENCAMINHARECIBO), 0) FROM ENCAMINHARECIBOS) || '|' ||
  (SELECT COALESCE(MAX(NUMERORECIBO), 0) FROM RECIBOS WHERE TALAORECIBO = 'A') || '|' ||
  (SELECT COALESCE(MAX(NUMEROORCAMENTO), 0) FROM ORCAMENTO) || '|' ||
  (SELECT COALESCE(MAX(CODIGOORCAMENTO), 0) FROM ORCAMENTO)
FROM RDB$DATABASE;
SELECT FIRST 1 'COD_LANC_EMOL|' || COALESCE(CODIGOLANCAMENTO, 0)
FROM TIPOLANCAMENTO
WHERE TIPOIMPOSTO IS NULL AND CODIGOCONTA IS NOT NULL
ORDER BY CODIGOLANCAMENTO;
SELECT FIRST 1 'COD_LANC_ANY|' || COALESCE(CODIGOLANCAMENTO, 0)
FROM TIPOLANCAMENTO
WHERE TIPOIMPOSTO IS NULL
ORDER BY CODIGOLANCAMENTO;
SELECT FIRST 1 'COD_EMOL_NORM|' || COALESCE(CODIGOEMOLUMENTO, 0)
FROM TIPOEMOLUMENTO
WHERE COALESCE(SELO, 'F') <> 'T' AND CODIGOEMOLUMENTO > 0
ORDER BY CODIGOEMOLUMENTO;
ROLLBACK;
EXIT;
"""
    rc, out, err = fb_mgr.run_isql(db, copy_path, sql, bail=True)
    if fb_mgr.has_isql_error(rc, out, err):
        raise RuntimeError(f"Falha ao ler metadados simulador ({db.id}):\n{out}\n{err}")

    estado = ""
    cfg: dict[str, str] = {}
    out_params: dict[str, set[str]] = {}
    in_params: dict[str, set[str]] = {}
    cols: set[str] = set()
    notnull_cols: dict[str, set[str]] = {}
    procs: set[str] = set()
    max_enc = max_rec = max_orc = max_codorc = 100000
    cod_lanc_emol = cod_lanc_any = cod_emol_norm = 0

    for line in out.splitlines():
        s = line.strip()
        if s.startswith("ESTADO|"):
            estado = s.split("|", 1)[1].strip()
        elif s.startswith("CFG|"):
            _, k, v = s.split("|", 2)
            cfg[k] = v
        elif s.startswith("PARAM|"):
            _, pr, pm = s.split("|", 2)
            out_params.setdefault(pr, set()).add(pm)
        elif s.startswith("IPARAM|"):
            _, pr, pm = s.split("|", 2)
            in_params.setdefault(pr, set()).add(pm)
        elif s.startswith("COL|"):
            _, rel, col, nn = s.split("|", 3)
            cols.add(f"{rel}.{col}")
            if nn == "1":
                notnull_cols.setdefault(rel, set()).add(col)
        elif s.startswith("PROC|"):
            procs.add(s.split("|", 1)[1].strip())
        elif s.startswith("MAXIDS|"):
            parts = s.split("|")
            max_enc = int(parts[1] or 0)
            max_rec = int(parts[2] or 0)
            max_orc = int(parts[3] or 0)
            max_codorc = int(parts[4] or 0)
        elif s.startswith("COD_LANC_EMOL|"):
            cod_lanc_emol = int(s.split("|", 1)[1] or 0)
        elif s.startswith("COD_LANC_ANY|"):
            cod_lanc_any = int(s.split("|", 1)[1] or 0)
        elif s.startswith("COD_EMOL_NORM|"):
            cod_emol_norm = int(s.split("|", 1)[1] or 0)

    cod_emol_selo = 0
    if estado == "SC":
        r = _qrows(
            fb_mgr,
            db,
            copy_path,
            "SELECT FIRST 1 TE.CODIGOEMOLUMENTO || '|' FROM TIPOEMOLUMENTO TE "
            "WHERE TE.ESTADO = 'SC' AND TE.SELO = 'T' ORDER BY TE.DATAINICIOVIGENCIA DESC, TE.CODIGOEMOLUMENTO;",
        )
        if r:
            cod_emol_selo = int(r[0][0] or 0)

    if cod_emol_norm == 0:
        r2 = _qrows(fb_mgr, db, copy_path, "SELECT FIRST 1 CODIGOEMOLUMENTO || '|' FROM TIPOEMOLUMENTO ORDER BY CODIGOEMOLUMENTO;")
        if r2:
            cod_emol_norm = int(r2[0][0] or 0)

    lc807 = ""
    if "OBTERFRJLC807SC" in procs:
        r_lc = _qrows(fb_mgr, db, copy_path, "SELECT COALESCE(VIGENCIAATIVA, '') || '|' FROM OBTERFRJLC807SC;")
        if r_lc:
            lc807 = r_lc[0][0]

    repasse_notar = ""
    if "OBTERREPASSEISSQN" in procs:
        r_rep = _qrows(fb_mgr, db, copy_path, "SELECT COALESCE(REPASSAR, '') || '|' FROM OBTERREPASSEISSQN('NOTAR');")
        if r_rep:
            repasse_notar = r_rep[0][0]

    return {
        "estado": estado,
        "cfg": cfg,
        "lc807": lc807,
        "repasse_notar": repasse_notar,
        "out_params": {k: sorted(v) for k, v in out_params.items()},
        "in_params": {k: sorted(v) for k, v in in_params.items()},
        "cols": cols,
        "notnull_cols": {k: sorted(v) for k, v in notnull_cols.items()},
        "procs": procs,
        "base_enc": max_enc + 100000,
        "base_rec": max_rec + 100000,
        "base_orc": max_orc + 100000,
        "base_codorc": max_codorc + 100000,
        "cod_lanc": cod_lanc_emol or cod_lanc_any or 1,
        "cod_emol_norm": cod_emol_norm,
        "cod_emol_selo": cod_emol_selo,
    }


def _build_simulation_sql(meta: dict[str, Any], is_new: bool, fixed_ids: dict[str, int]) -> str:
    estado = meta["estado"]
    cols = meta["cols"]
    out_p = meta["out_params"]
    in_p = meta["in_params"]

    be = fixed_ids["base_enc"]
    br = fixed_ids["base_rec"]
    bo = fixed_ids["base_orc"]
    bco = fixed_ids["base_codorc"]
    cod_lanc = fixed_ids["cod_lanc"]
    cod_emol = fixed_ids["cod_emol_norm"]
    cod_selo_sc = fixed_ids["cod_emol_selo"] or cod_emol

    has_el_agrup = "ENCAMINHALANCAMENTOS.CODIGOAGRUPAMENTOTRIBUTOS" in cols
    has_el_dtcalc = "ENCAMINHALANCAMENTOS.DATACALCULOEMOLUMENTO" in cols
    has_el_impostotipo = "ENCAMINHALANCAMENTOS.IMPOSTOTIPO" in cols
    has_el_numcomp = "ENCAMINHALANCAMENTOS.NUMEROCOMPROVANTE" in cols
    has_el_dtemiss = "ENCAMINHALANCAMENTOS.DATAEMISSAOCOMPROVANTE" in cols
    has_el_dtpag = "ENCAMINHALANCAMENTOS.DATAPAGAMENTOCOMPROVANTE" in cols

    has_er_issqncalc = "ENCAMINHARECIBOS.ISSQNCALCULO" in cols
    has_er_numorc = "ENCAMINHARECIBOS.NUMEROORCAMENTO" in cols
    has_er_numcomp = "ENCAMINHARECIBOS.NUMEROCOMPROVANTE" in cols
    has_er_ccrcpn = "ENCAMINHARECIBOS.TOTALCCRCPN" in cols

    has_rec_issqncalc = "RECIBOS.ISSQNCALCULO" in cols
    has_rec_ccrcpn = "RECIBOS.TOTALCCRCPN" in cols
    has_rec_trib = "RECIBOS.TOTALTRIBUTOS" in cols

    has_elt_fundep = "ENCAMINHALANCAMENTOSTRIBUTOS.VALORFUNDEP" in cols
    has_elt_trib = "ENCAMINHALANCAMENTOSTRIBUTOS.VALORCBS" in cols

    enc_params = out_p.get("OBTERTOTENCAMINHA", [])
    enc_has_cc = "TOTALCCRCPN" in enc_params
    enc_has_trib = "TOTALCBS" in enc_params
    enc_in = in_p.get("OBTERTOTENCAMINHA", [])
    enc_has_tipo_in = "TIPO" in enc_in
    enc_has_auto_in = "AUTOCOMMIT" in enc_in

    rec_params = out_p.get("OBTERTOTAISRECIBO", [])
    rec_has_cc = "TOTALCCRCPN" in rec_params
    rec_has_trib = "TOTALCBS" in rec_params
    rec_in = in_p.get("OBTERTOTAISRECIBO", [])
    rec_has_tipo_in = "TIPO" in rec_in
    rec_has_auto_in = "AUTOCOMMIT" in rec_in

    orc_params = out_p.get("OBTERTOTAISORCAMENTO", [])
    orc_has_trib = "TOTALCBS" in orc_params

    mov_in = in_p.get("OBTERLANCAMENTOSMOVIMENTACAO", [])
    mov_has_auto = "AUTOCOMMIT" in mov_in

    has_atu_enc = "ATUALIZARTOTAISENCAMINHA" in meta["procs"]
    atu_enc_in = in_p.get("ATUALIZARTOTAISENCAMINHA", [])

    def call_ote_args(lista_expr: str, dt_expr: str, tipo: str = "'T'", autocommit: str = "'F'") -> str:
        args = [lista_expr, f"'{estado}'", dt_expr]
        if enc_has_tipo_in:
            args.append(tipo)
        if enc_has_auto_in:
            args.append(autocommit)
        return ", ".join(args)

    def call_otr_args(tal_expr: str, num_expr: str, tipo: str = "'T'", autocommit: str = "'T'") -> str:
        args = [tal_expr, num_expr, f"'{estado}'"]
        if rec_has_tipo_in:
            args.append(tipo)
        if rec_has_auto_in:
            args.append(autocommit)
        return ", ".join(args)

    def call_atu_enc_sql(num_enc: int, dt_str: str) -> str:
        if not has_atu_enc:
            return "-- ATUALIZARTOTAISENCAMINHA ausente"
        args = [f"'{num_enc}'", f"'{estado}'", f"'{dt_str}'"]
        if "TIPO" in atu_enc_in:
            args.append("'T'")
        if "AUTOCOMMIT" in atu_enc_in:
            args.append("'T'")
        return f"SELECT FIRST 1 TOTALAPAGAR FROM ATUALIZARTOTAISENCAMINHA({', '.join(args)}) INTO :V_TMP;"

    def ins_er(
        num_enc: int,
        sit: str,
        dt: str,
        issqncalc: str = "1",
        num_rec: int | None = None,
        tal: str | None = None,
        num_orc: int | None = None,
        num_comp: int | None = None,
        tipo_enc: str = "R",
        sistema: str = "NOTAR",
    ) -> str:
        c = ["NUMEROENCAMINHARECIBO", "SITUACAO", "SISTEMA", "DATAATENDIMENTO", "DATACRIACAO", "TOTALSELO", "TIPOENCAMINHAMENTO", "COBRARSELO"]
        v = [str(num_enc), f"'{sit}'", f"'{sistema}'", f"'{dt}'", f"'{dt} 10:00:00'", "0", f"'{tipo_enc}'", "'T'"]
        if num_rec is not None and tal is not None:
            c += ["NUMERORECIBO", "TALAORECIBO"]
            v += [str(num_rec), f"'{tal}'"]
        if has_er_issqncalc:
            c.append("ISSQNCALCULO")
            v.append(f"'{issqncalc}'")
        if has_er_numorc and num_orc is not None:
            c.append("NUMEROORCAMENTO")
            v.append(str(num_orc))
        if has_er_numcomp and num_comp is not None:
            c.append("NUMEROCOMPROVANTE")
            v.append(str(num_comp))
        return f"INSERT INTO ENCAMINHARECIBOS ({', '.join(c)}) VALUES ({', '.join(v)});"

    def ins_el(
        num_enc: int,
        nro: int,
        val_unit: float,
        qtd: float = 1.0,
        iss: float = 5.0,
        dc: str = "C",
        dep: str = "F",
        rep: str = "F",
        cob_emol: str = "T",
        cob_selo: str = "T",
        qtd_selo: int = 0,
        val_selo: float = 0.0,
        emol: int | None = None,
        lanc: int | None = None,
        sit: str = "P",
        agrup: int = 1,
        dt_calc: str = "2026-11-15",
        num_comp: int | None = None,
        dt_emiss_comp: str | None = None,
        dt_pag_comp: str | None = None,
    ) -> str:
        emol_id = cod_emol if emol is None else emol
        lanc_id = cod_lanc if lanc is None else lanc
        vt = round(val_unit * qtd, 2)
        c = [
            "NUMEROENCAMINHARECIBO", "NROLANCAMENTO", "CODIGOLANCAMENTO", "DESCRICAO",
            "QUANTIDADE", "VALORUNITARIO", "VALORTOTAL", "DEBITOCREDITO", "DEBITOCREDITODEPOSITO",
            "REPASSE", "DEPOSITO", "ISSQN", "COBRAREMOL", "COBRARSELO", "QUANTIDADESELO", "VALORSELO",
            "SITUACAO", "CODIGOEMOLUMENTO",
        ]
        v = [
            str(num_enc), str(nro), str(lanc_id), f"'SIMULADOR ITEM {nro}'",
            f"{qtd:.2f}", f"{val_unit:.2f}", f"{vt:.2f}", f"'{dc}'", "'F'",
            f"'{rep}'", f"'{dep}'", f"{iss:.2f}", f"'{cob_emol}'", f"'{cob_selo}'",
            str(qtd_selo), f"{val_selo:.2f}", f"'{sit}'", str(emol_id),
        ]
        if has_el_agrup:
            c.append("CODIGOAGRUPAMENTOTRIBUTOS")
            v.append(str(agrup))
        if has_el_dtcalc:
            c.append("DATACALCULOEMOLUMENTO")
            v.append(f"'{dt_calc}'")
        if has_el_impostotipo:
            c.append("IMPOSTOTIPO")
            v.append("0")
        if has_el_numcomp and num_comp is not None:
            c.append("NUMEROCOMPROVANTE")
            v.append(str(num_comp))
        if has_el_dtemiss and dt_emiss_comp is not None:
            c.append("DATAEMISSAOCOMPROVANTE")
            v.append(f"'{dt_emiss_comp}'")
        if has_el_dtpag and dt_pag_comp is not None:
            c.append("DATAPAGAMENTOCOMPROVANTE")
            v.append(f"'{dt_pag_comp}'")
        return f"INSERT INTO ENCAMINHALANCAMENTOS ({', '.join(c)}) VALUES ({', '.join(v)});"

    def ins_rec(num_rec: int, dt: str, sit: str = "N", iss_rep: str = "T", issqncalc: str = "1") -> str:
        c = [
            "TALAORECIBO", "NUMERORECIBO", "SITUACAO", "DATACRIACAO", "DATAATENDIMENTO", "DATAEMISSAO",
            "SISTEMA", "USUARIO", "NOME", "TOTALSELO", "TOTALC", "TOTALD", "TOTALREPASSEC", "TOTALREPASSED",
            "ISSQN", "BASECALCULOISSQN", "ISSQNREPASSE", "COBRARSELO", "TOTAISRECIBOCALCULADO",
        ]
        v = [
            "'A'", str(num_rec), f"'{sit}'", f"'{dt}'", f"'{dt}'", f"'{dt}'",
            "'NOTAR'", "0", "'SIMULADOR ORIGEM'", "0", "0", "0", "0", "0",
            "0", "0", f"'{iss_rep}'", "'T'", "'F'",
        ]
        if has_rec_issqncalc:
            c.append("ISSQNCALCULO")
            v.append(f"'{issqncalc}'")
        return f"INSERT INTO RECIBOS ({', '.join(c)}) VALUES ({', '.join(v)});"

    def ins_rl(
        num_rec: int,
        seq: int,
        val_unit: float,
        qtd: float = 1.0,
        iss: float = 5.0,
        dc: str = "C",
        dep: str = "F",
        rep: str = "F",
        cob_emol: str = "T",
        cob_selo: str = "T",
        emol: int | None = None,
        lanc: int | None = None,
    ) -> str:
        emol_id = cod_emol if emol is None else emol
        lanc_id = cod_lanc if lanc is None else lanc
        vt = round(val_unit * qtd, 2)
        return (
            "INSERT INTO RECIBOLANCAMENTOS (TALAORECIBO, NUMERORECIBO, SEQUENCIA, CODIGOLANCAMENTO, CODIGOEMOLUMENTO, "
            "DESCRICAO, QUANTIDADE, VALORUNITARIO, VALORTOTAL, VALORSELO, DEBITOCREDITO, REPASSE, DEPOSITO, "
            "IMPOSTO, PRINCIPAL, ISSQN, DEBITOCREDITODEPOSITO, RECIBOAGRUPAMENTO, COBRAREMOL, COBRARSELO) "
            f"VALUES ('A', {num_rec}, {seq}, {lanc_id}, {emol_id}, 'SIMULADOR RL {seq}', {qtd:.2f}, {val_unit:.2f}, "
            f"{vt:.2f}, 0, '{dc}', '{rep}', '{dep}', 'F', 'T', {iss:.2f}, 'C', 1, '{cob_emol}', '{cob_selo}');"
        )

    def ins_elt(
        num_enc: int,
        agrup: int,
        frj: float,
        issqn: float,
        fundep: float = 0.0,
        v_iss: float | None = None,
        p_iss: float = 5.0,
        v_cbs: float | None = None,
        p_cbs: float = 0.0,
        v_ibs: float | None = None,
        p_ibs: float = 0.0,
    ) -> str:
        c = ["NUMEROENCAMINHARECIBO", "CODIGOAGRUPAMENTOTRIBUTOS", "VALORFRJ", "VALORISSQN"]
        v = [str(num_enc), str(agrup), f"{frj:.2f}", f"{issqn:.2f}"]
        if has_elt_fundep:
            c.append("VALORFUNDEP")
            v.append(f"{fundep:.2f}")
        if has_elt_trib and is_new:
            if v_iss is not None:
                c += ["VALORISS", "PERCENTUALISS"]
                v += [f"{v_iss:.6f}", f"{p_iss:.2f}"]
            if v_cbs is not None:
                c += ["VALORCBS", "PERCENTUALCBS"]
                v += [f"{v_cbs:.6f}", f"{p_cbs:.2f}"]
            if v_ibs is not None:
                c += ["VALORIBS", "PERCENTUALIBS"]
                v += [f"{v_ibs:.6f}", f"{p_ibs:.2f}"]
        return f"INSERT INTO ENCAMINHALANCAMENTOSTRIBUTOS ({', '.join(c)}) VALUES ({', '.join(v)});"

    def ins_els(num_enc: int, nro: int, val_selo: float, dt: str) -> str:
        return (
            "INSERT INTO ENCAMINHALANCAMENTOSELOS (NUMEROENCAMINHARECIBO, NROLANCAMENTO, ITEMSELO, SELO, "
            "VALORSELO, COBRARSELO, DATAUTILIZACAO, SISTEMA) "
            f"VALUES ({num_enc}, {nro}, 1, 'SIM{num_enc}_{nro}', {val_selo:.2f}, 'T', '{dt}', 'NOTAR');"
        )

    def ins_orc(cod_orc: int, num_orc: int, dt: str) -> str:
        orc_nn = set(meta["notnull_cols"].get("ORCAMENTO", []))
        c = ["CODIGOORCAMENTO", "NUMEROORCAMENTO", "SITUACAO", "DATAORCAMENTO", "VALORORCAMENTO"]
        v = [str(cod_orc), str(num_orc), "'A'", f"'{dt}'", "0"]
        if "USUARIOORCAMENTO" in orc_nn or "ORCAMENTO.USUARIOORCAMENTO" in cols:
            c.append("USUARIOORCAMENTO")
            v.append("'SKY'")
        if "CODIGOMENSALISTA" in orc_nn:
            c.append("CODIGOMENSALISTA")
            v.append("NULL")
        return f"INSERT INTO ORCAMENTO ({', '.join(c)}) VALUES ({', '.join(v)});"

    E = {i: be + i for i in range(1, 20)}
    R = {
        "2A": br + 1, "2B": br + 2, "3": br + 3, "4": br + 4, "5": br + 5,
        "7B": br + 6, "8": br + 7, "9": br + 8, "10B": br + 9, "11": br + 10, "12": br + 11,
    }
    O7, CO7 = bo + 1, bco + 1
    O11, CO11 = bo + 2, bco + 2

    ote_cc_col = ", TOTALCCRCPN" if enc_has_cc else ""
    ote_cc_var = ", :V_CCRCPN" if enc_has_cc else ""
    ote_tr_col = ", TOTALISS, TOTALCBS, TOTALIBS, TOTALTRIBUTOS, TOTALAPAGARSEMTRIBUTOS" if enc_has_trib else ""
    ote_tr_var = ", :V_TISS, :V_TCBS, :V_TIBS, :V_TTRIB, :V_SEM" if enc_has_trib else ""

    otr_cc_col = ", TOTALCCRCPN" if rec_has_cc else ""
    otr_cc_var = ", :V_CCRCPN" if rec_has_cc else ""
    otr_tr_col = ", TOTALISS, TOTALCBS, TOTALIBS, TOTALTRIBUTOS" if rec_has_trib else ""
    otr_tr_var = ", :V_TISS, :V_TCBS, :V_TIBS, :V_TTRIB" if rec_has_trib else ""

    er_cc_sel = "COALESCE(ER.TOTALCCRCPN, 0)" if has_er_ccrcpn else "CAST(0 AS NUMERIC(15,2))"
    r_cc_sel = "COALESCE(R.TOTALCCRCPN, 0)" if has_rec_ccrcpn else "CAST(0 AS NUMERIC(15,2))"
    r_tr_sel = (
        "COALESCE(R.TOTALISS,0) || '|' || COALESCE(R.TOTALCBS,0) || '|' || COALESCE(R.TOTALIBS,0) || '|' || COALESCE(R.TOTALTRIBUTOS,0)"
        if has_rec_trib
        else "'0|0|0|0'"
    )

    stmts = [
        ins_er(E[1], "P", "2026-11-15"),
        ins_el(E[1], 1, 100.12, 1.0, 5.0, dt_calc="2026-11-15"),
        ins_el(E[1], 2, 50.07, 1.0, 5.0, dt_calc="2026-11-15"),

        ins_er(E[2], "P", "2026-11-15", num_rec=R["2A"], tal="A"),
        ins_el(E[2], 1, 100.12, 1.0, 5.0, dt_calc="2026-11-15"),
        ins_el(E[2], 2, 50.07, 1.0, 5.0, dt_calc="2026-11-15"),
        ins_rec(R["2A"], "2026-11-15", iss_rep="T"),
        ins_rl(R["2A"], 1, 100.12, 1.0, 5.0),
        ins_rl(R["2A"], 2, 50.07, 1.0, 5.0),
        f"INSERT INTO RECIBOENCAMINHAMENTOS (NUMERORECIBO, TALAORECIBO, NUMEROENCAMINHARECIBO) VALUES ({R['2A']}, 'A', {E[2]});",

        ins_er(E[3], "P", "2026-11-15", num_rec=R["2B"], tal="A"),
        ins_el(E[3], 1, 100.12, 1.0, 5.0, dt_calc="2026-11-15"),
        ins_el(E[3], 2, 50.07, 1.0, 5.0, dt_calc="2026-11-15"),
        ins_rec(R["2B"], "2026-11-15", iss_rep="F"),
        ins_rl(R["2B"], 1, 100.12, 1.0, 5.0),
        ins_rl(R["2B"], 2, 50.07, 1.0, 5.0),
        f"INSERT INTO RECIBOENCAMINHAMENTOS (NUMERORECIBO, TALAORECIBO, NUMEROENCAMINHARECIBO) VALUES ({R['2B']}, 'A', {E[3]});",

        ins_er(E[4], "P", "2026-11-15", issqncalc="2", num_rec=R["3"], tal="A"),
        ins_el(E[4], 1, 200.00, 1.0, 5.0, dt_calc="2026-11-15"),
        ins_rec(R["3"], "2026-11-15", iss_rep="T", issqncalc="2"),
        ins_rl(R["3"], 1, 200.00, 1.0, 5.0),
        f"INSERT INTO RECIBOENCAMINHAMENTOS (NUMERORECIBO, TALAORECIBO, NUMEROENCAMINHARECIBO) VALUES ({R['3']}, 'A', {E[4]});",

        ins_er(E[5], "P", "2026-11-15", num_rec=R["4"], tal="A"),
        ins_el(E[5], 1, 200.00, 1.0, 5.0, dt_calc="2026-11-15", agrup=1),
        ins_elt(E[5], 1, frj=25.00, issqn=10.00, fundep=5.00, v_iss=10.000000, p_iss=5.00),
        ins_rec(R["4"], "2026-11-15", iss_rep="T"),
        ins_rl(R["4"], 1, 200.00, 1.0, 5.0),
        f"INSERT INTO RECIBOENCAMINHAMENTOS (NUMERORECIBO, TALAORECIBO, NUMEROENCAMINHARECIBO) VALUES ({R['4']}, 'A', {E[5]});",

        ins_er(E[6], "P", "2026-11-15", num_rec=R["5"], tal="A", num_comp=999001),
        ins_el(E[6], 1, 300.00, 1.0, 5.0, dt_calc="2026-11-15"),
        ins_el(
            E[6], 2, 150.00, 1.0, 0.0, dc="D", dep="T", cob_emol="T", cob_selo="F", emol=0,
            dt_calc="2026-11-15", num_comp=999001, dt_emiss_comp="2026-11-15", dt_pag_comp="2026-11-15",
        ),
        ins_rec(R["5"], "2026-11-15", iss_rep="T"),
        ins_rl(R["5"], 1, 300.00, 1.0, 5.0),
        ins_rl(R["5"], 2, 150.00, 1.0, 0.0, dc="D", dep="T", cob_selo="F", emol=0),
        f"INSERT INTO RECIBOENCAMINHAMENTOS (NUMERORECIBO, TALAORECIBO, NUMEROENCAMINHARECIBO) VALUES ({R['5']}, 'A', {E[6]});",

        ins_er(E[7], "P", "2026-11-15", num_comp=999002),
        ins_el(E[7], 1, 180.00, 1.0, 5.0, dt_calc="2026-11-15", num_comp=999002, dt_emiss_comp="2026-11-15"),
        ins_el(E[7], 2, 45.00, 1.0, 0.0, rep="T", cob_selo="F", emol=0, dt_calc="2026-11-15", num_comp=999002, dt_emiss_comp="2026-11-15"),
        ins_el(E[7], 3, 20.00, 1.0, 0.0, emol=0, cob_selo="F", dt_calc="2026-11-15", num_comp=999002, dt_emiss_comp="2026-11-15"),
    ]
    if estado == "SC":
        stmts.append(
            ins_el(E[7], 4, 12.00, 1.0, 0.0, qtd_selo=1, emol=cod_selo_sc, dt_calc="2026-11-15", num_comp=999002, dt_emiss_comp="2026-11-15")
        )
    else:
        stmts.append(ins_els(E[7], 1, 12.00, "2026-11-15"))

    stmts += [
        ins_orc(CO7, O7, "2026-11-15"),
        ins_er(E[8], "P", "2026-11-15", num_orc=O7),
        ins_el(E[8], 1, 150.00, 1.0, 5.0, dt_calc="2026-11-15"),
        ins_er(E[9], "P", "2026-11-15", num_rec=R["7B"], tal="A", num_orc=O7),
        ins_el(E[9], 1, 250.00, 1.0, 5.0, dt_calc="2026-11-15"),
        ins_rec(R["7B"], "2026-11-15", iss_rep="T"),
        ins_rl(R["7B"], 1, 250.00, 1.0, 5.0),
        f"INSERT INTO RECIBOENCAMINHAMENTOS (NUMERORECIBO, TALAORECIBO, NUMEROENCAMINHARECIBO) VALUES ({R['7B']}, 'A', {E[9]});",

        ins_er(E[10], "P", "2026-11-15", num_rec=R["8"], tal="A"),
        ins_el(E[10], 1, 120.33, 1.0, 5.0, dt_calc="2026-11-15"),
        ins_er(E[11], "P", "2026-11-15", num_rec=R["8"], tal="A"),
        ins_el(E[11], 1, 80.67, 1.0, 5.0, dt_calc="2026-11-15"),
        ins_rec(R["8"], "2026-11-15", iss_rep="T"),
        ins_rl(R["8"], 1, 120.33, 1.0, 5.0),
        ins_rl(R["8"], 2, 80.67, 1.0, 5.0),
        f"INSERT INTO RECIBOENCAMINHAMENTOS (NUMERORECIBO, TALAORECIBO, NUMEROENCAMINHARECIBO) VALUES ({R['8']}, 'A', {E[10]});",
        f"INSERT INTO RECIBOENCAMINHAMENTOS (NUMERORECIBO, TALAORECIBO, NUMEROENCAMINHARECIBO) VALUES ({R['8']}, 'A', {E[11]});",

        ins_er(E[12], "P", "2026-11-15", num_rec=R["9"], tal="A"),
        ins_el(E[12], 1, 500.00, 1.0, 5.0, dc="C", dt_calc="2026-11-15"),
        ins_el(E[12], 2, 200.00, 1.0, 5.0, dc="D", emol=0, cob_selo="F", dt_calc="2026-11-15"),
        ins_el(E[12], 3, 100.00, 1.0, 5.0, dc="C", cob_emol="F", cob_selo="F", dt_calc="2026-11-15"),
        ins_rec(R["9"], "2026-11-15", iss_rep="T"),
        ins_rl(R["9"], 1, 500.00, 1.0, 5.0, dc="C"),
        ins_rl(R["9"], 2, 200.00, 1.0, 5.0, dc="D", emol=0, cob_selo="F"),
        ins_rl(R["9"], 3, 100.00, 1.0, 5.0, dc="C", cob_emol="F", cob_selo="F"),
        f"INSERT INTO RECIBOENCAMINHAMENTOS (NUMERORECIBO, TALAORECIBO, NUMEROENCAMINHARECIBO) VALUES ({R['9']}, 'A', {E[12]});",

        ins_er(E[13], "P", "2026-11-15"),
        ins_el(E[13], 1, 200.00, 1.0, 5.0, sit="P", dt_calc="2026-11-15"),
        ins_el(E[13], 2, 150.00, 1.0, 5.0, sit="C", dt_calc="2026-11-15"),

        ins_er(E[14], "C", "2026-11-15", num_rec=R["10B"], tal="A"),
        ins_el(E[14], 1, 100.00, 1.0, 5.0, sit="P", dt_calc="2026-11-15", agrup=1),
        ins_elt(E[14], 1, frj=20.00, issqn=5.00),
        ins_rec(R["10B"], "2026-11-15", sit="C", iss_rep="T"),
        ins_rl(R["10B"], 1, 100.00, 1.0, 5.0),
        f"INSERT INTO RECIBOENCAMINHAMENTOS (NUMERORECIBO, TALAORECIBO, NUMEROENCAMINHARECIBO) VALUES ({R['10B']}, 'A', {E[14]});",

        ins_orc(CO11, O11, "2027-01-02"),
        ins_er(E[15], "P", "2027-01-02", num_rec=R["11"], tal="A", num_orc=O11),
        ins_el(E[15], 1, 500.00, 1.0, 5.0, dt_calc="2027-01-02"),
        ins_el(E[15], 2, 50.00, 1.0, 0.0, rep="T", emol=0, cob_selo="F", dt_calc="2027-01-02"),
        ins_el(E[15], 3, 100.00, 1.0, 0.0, dc="D", dep="T", emol=0, cob_selo="F", dt_calc="2027-01-02"),
        ins_rec(R["11"], "2027-01-02", iss_rep="T"),
        ins_rl(R["11"], 1, 500.00, 1.0, 5.0),
        ins_rl(R["11"], 2, 50.00, 1.0, 0.0, rep="T", emol=0, cob_selo="F"),
        ins_rl(R["11"], 3, 100.00, 1.0, 0.0, dc="D", dep="T", emol=0, cob_selo="F"),
        f"INSERT INTO RECIBOENCAMINHAMENTOS (NUMERORECIBO, TALAORECIBO, NUMEROENCAMINHARECIBO) VALUES ({R['11']}, 'A', {E[15]});",

        ins_er(E[16], "P", "2027-01-02", num_rec=R["12"], tal="A"),
        ins_el(E[16], 1, 500.00, 1.0, 5.0, dt_calc="2027-01-02", agrup=1),
        ins_elt(
            E[16], 1, frj=0.00, issqn=25.12, v_iss=25.123456, p_iss=5.00,
            v_cbs=55.555555, p_cbs=11.20, v_ibs=0.555555, p_ibs=0.10,
        ),
        ins_rec(R["12"], "2027-01-02", iss_rep="T"),
        ins_rl(R["12"], 1, 500.00, 1.0, 5.0),
        f"INSERT INTO RECIBOENCAMINHAMENTOS (NUMERORECIBO, TALAORECIBO, NUMEROENCAMINHARECIBO) VALUES ({R['12']}, 'A', {E[16]});",
    ]

    atu_stmts = [
        call_atu_enc_sql(E[1], "2026-11-15"),
        call_atu_enc_sql(E[2], "2026-11-15"),
        call_atu_enc_sql(E[3], "2026-11-15"),
        call_atu_enc_sql(E[4], "2026-11-15"),
        call_atu_enc_sql(E[5], "2026-11-15"),
        call_atu_enc_sql(E[6], "2026-11-15"),
        call_atu_enc_sql(E[7], "2026-11-15"),
        call_atu_enc_sql(E[8], "2026-11-15"),
        call_atu_enc_sql(E[9], "2026-11-15"),
        call_atu_enc_sql(E[10], "2026-11-15"),
        call_atu_enc_sql(E[11], "2026-11-15"),
        call_atu_enc_sql(E[12], "2026-11-15"),
        call_atu_enc_sql(E[13], "2026-11-15"),
        call_atu_enc_sql(E[15], "2027-01-02"),
        call_atu_enc_sql(E[16], "2027-01-02"),
    ]

    inserts_block = "\n  ".join(stmts)
    atu_block = "\n  ".join(atu_stmts)

    ote_cases = [
        ("C01_ENC_SIMPLES_2026", f"'{E[1]}'", "'2026-11-15'"),
        ("C02A_RECIBO_REPASSE_T_2026", f"'{E[2]}'", "'2026-11-15'"),
        ("C02B_RECIBO_REPASSE_F_2026", f"'{E[3]}'", "'2026-11-15'"),
        ("C03_ISSQN_POR_DENTRO_2026", f"'{E[4]}'", "'2026-11-15'"),
        ("C04_TRIBUTOS_ORIGEM_FRJ_FUNDEP_2026", f"'{E[5]}'", "'2026-11-15'"),
        ("C05_DEPOSITO_ANTECIPADO_E_RECIBO", f"'{E[6]}'", "'2026-11-15'"),
        ("C06_COMPROVANTE_CUSTAS", f"'{E[7]}'", "'2026-11-15'"),
        ("C08_MULTI_ENCAMINHAMENTO_RECIBO", f"'{E[10]},{E[11]}'", "'2026-11-15'"),
        ("C09_DEBITO_ESTORNO_E_GRATUITO", f"'{E[12]}'", "'2026-11-15'"),
        ("C10A_CANCELAMENTO_PARCIAL_ENC", f"'{E[13]}'", "'2026-11-15'"),
        ("C10B_RECIBO_CANCELADO_COM_FRJ", f"'{E[14]}'", "'2026-11-15'"),
        ("C11_FLUXO_2027_FALLBACK", f"'{E[15]}'", "'2027-01-02'"),
        ("C12_FLUXO_2027_COM_ELT_ORIGEM", f"'{E[16]}'", "'2027-01-02'"),
    ]
    otr_cases = [
        ("C02A_RECIBO_REPASSE_T_2026", R["2A"]),
        ("C02B_RECIBO_REPASSE_F_2026", R["2B"]),
        ("C03_ISSQN_POR_DENTRO_2026", R["3"]),
        ("C04_TRIBUTOS_ORIGEM_FRJ_FUNDEP_2026", R["4"]),
        ("C05_DEPOSITO_ANTECIPADO_E_RECIBO", R["5"]),
        ("C08_MULTI_ENCAMINHAMENTO_RECIBO", R["8"]),
        ("C09_DEBITO_ESTORNO_E_GRATUITO", R["9"]),
        ("C10B_RECIBO_CANCELADO_COM_FRJ", R["10B"]),
        ("C11_FLUXO_2027_FALLBACK", R["11"]),
        ("C12_FLUXO_2027_COM_ELT_ORIGEM", R["12"]),
    ]
    mov_cases = [c for c in otr_cases if c[0] != "C10B_RECIBO_CANCELADO_COM_FRJ"]
    orc_cases = [("C07_ORCAMENTO_COMPLETO", O7), ("C11_FLUXO_2027_FALLBACK", O11)]

    q_t, q_f, q_a = "'T'", "'F'", "'A'"
    ote_cc_expr = "COALESCE(TOTALCCRCPN,0)" if enc_has_cc else "0"
    ote_tr_expr = (
        "COALESCE(TOTALISS,0) || '|' || COALESCE(TOTALCBS,0) || '|' || COALESCE(TOTALIBS,0) || '|' || COALESCE(TOTALTRIBUTOS,0) || '|' || COALESCE(TOTALAPAGARSEMTRIBUTOS,0)"
        if enc_has_trib
        else "'0|0|0|0|0'"
    )
    otr_cc_expr = "COALESCE(TOTALCCRCPN,0)" if rec_has_cc else "0"
    otr_tr_expr = (
        "COALESCE(TOTALISS,0) || '|' || COALESCE(TOTALCBS,0) || '|' || COALESCE(TOTALIBS,0) || '|' || COALESCE(TOTALTRIBUTOS,0)"
        if rec_has_trib
        else "'0|0|0|0'"
    )
    mov_auto_arg = ", 'F'" if mov_has_auto else ""
    orc_tr_expr = (
        "COALESCE(TOTALISS,0) || '|' || COALESCE(TOTALCBS,0) || '|' || COALESCE(TOTALIBS,0) || '|' || COALESCE(TOTALTRIBUTOS,0)"
        if orc_has_trib
        else "'0|0|0|0'"
    )

    ote_selects = "\n".join(
        [
            f"SELECT 'OTE|{cen}|' || COALESCE(TOTALEMOLUMENTO,0) || '|' || COALESCE(TOTALLANCAMENTO,0) || '|' || COALESCE(TOTALREPASSE,0) || '|' || "
            f"COALESCE(TOTALSELO,0) || '|' || COALESCE(TOTALISSQN,0) || '|' || COALESCE(TOTALDEPOSITO,0) || '|' || COALESCE(TOTALENCAMINHA,0) || '|' || "
            f"COALESCE(TOTALAPAGAR,0) || '|' || COALESCE(TOTALFRJ,0) || '|' || COALESCE(TOTALFRJANTECIPADO,0) || '|' || COALESCE(TOTALFUNDEP,0) || '|' || "
            f"COALESCE(TOTALDISTRIBUIDOR,0) || '|' || {ote_cc_expr} || '|' || {ote_tr_expr} "
            f"FROM OBTERTOTENCAMINHA({call_ote_args(lst, dt, q_t, q_f)});"
            for cen, lst, dt in ote_cases
        ]
    )
    otr_selects = "\n".join(
        [
            f"SELECT 'OTR|{cen}|' || COALESCE(TOTALEMOLUMENTO,0) || '|' || COALESCE(TOTALLANCAMENTO,0) || '|' || COALESCE(TOTALREPASSE,0) || '|' || "
            f"COALESCE(TOTALSELO,0) || '|' || COALESCE(TOTALISSQN,0) || '|' || COALESCE(TOTALISSQNREPASSE,0) || '|' || COALESCE(TOTALDEPOSITO,0) || '|' || "
            f"COALESCE(TOTALRECIBO,0) || '|' || COALESCE(TOTALAPAGAR,0) || '|' || COALESCE(TOTALFRJ,0) || '|' || COALESCE(TOTALFRJANTECIPADO,0) || '|' || "
            f"COALESCE(TOTALFUNDEP,0) || '|' || COALESCE(TOTALDISTRIBUIDOR,0) || '|' || {otr_cc_expr} || '|' || {otr_tr_expr} "
            f"FROM OBTERTOTAISRECIBO({call_otr_args(q_a, str(nr), q_t, q_f)});"
            for cen, nr in otr_cases
        ]
    )
    mov_selects = "\n".join(
        [
            f"SELECT 'MOV|{cen}|' || COUNT(*) || '|' || "
            f"COALESCE(SUM(CASE WHEN COALESCE(DEBITOCREDITO, 'C') = 'C' THEN VALORMOVIMENTO ELSE -VALORMOVIMENTO END), 0) || '|' || "
            f"COALESCE(LIST(COALESCE(TIPOVALOR, '?') || ':' || COALESCE(DEBITOCREDITO, 'C') || '=' || CAST(COALESCE(VALORMOVIMENTO, 0) AS VARCHAR(20)), ';'), '') "
            f"FROM OBTERLANCAMENTOSMOVIMENTACAO({nr}, 'A', '{estado}'{mov_auto_arg});"
            for cen, nr in mov_cases
        ]
    )
    orc_selects = "\n".join(
        [
            f"SELECT 'ORC|{cen}|' || COALESCE(TOTALAPAGAR,0) || '|' || COALESCE(TOTALEMOLUMENTO,0) || '|' || COALESCE(TOTALISSQN,0) || '|' || "
            f"COALESCE(TOTALSELO,0) || '|' || COALESCE(TOTALREPASSE,0) || '|' || COALESCE(TOTALDEPOSITO,0) || '|' || {orc_tr_expr} "
            f"FROM OBTERTOTAISORCAMENTO({no}, '{estado}');"
            for cen, no in orc_cases
        ]
    )

    return f"""
SET HEADING OFF;
SET TERM ^ ;
EXECUTE BLOCK AS
BEGIN
  {inserts_block}
END^
SET TERM ; ^
COMMIT;

SET TERM ^ ;
EXECUTE BLOCK AS
  DECLARE VARIABLE V_TMP NUMERIC(15,2);
BEGIN
  {atu_block}
END^
SET TERM ; ^
COMMIT;

SET TERM ^ ;
EXECUTE BLOCK AS
  DECLARE VARIABLE NR INTEGER;
  DECLARE VARIABLE V_EMOL NUMERIC(15,2);
  DECLARE VARIABLE V_LANC NUMERIC(15,2);
  DECLARE VARIABLE V_REP NUMERIC(15,2);
  DECLARE VARIABLE V_SELO NUMERIC(15,2);
  DECLARE VARIABLE V_ISSQN NUMERIC(15,2);
  DECLARE VARIABLE V_ISSQNREP NUMERIC(15,2);
  DECLARE VARIABLE V_DEP NUMERIC(15,2);
  DECLARE VARIABLE V_REC NUMERIC(15,2);
  DECLARE VARIABLE V_APAGAR NUMERIC(15,2);
  DECLARE VARIABLE V_ISSL NUMERIC(18,2);
  DECLARE VARIABLE V_ISSE NUMERIC(18,2);
  DECLARE VARIABLE V_ISSF NUMERIC(18,2);
  DECLARE VARIABLE V_ISSB NUMERIC(18,4);
  DECLARE VARIABLE V_FRJ NUMERIC(15,2);
  DECLARE VARIABLE V_FRJA NUMERIC(15,2);
  DECLARE VARIABLE V_FUNDEP NUMERIC(15,2);
  DECLARE VARIABLE V_DISTR NUMERIC(15,2);
  DECLARE VARIABLE V_CCRCPN NUMERIC(15,2);
  DECLARE VARIABLE V_TISS NUMERIC(15,6);
  DECLARE VARIABLE V_TCBS NUMERIC(15,6);
  DECLARE VARIABLE V_TIBS NUMERIC(15,6);
  DECLARE VARIABLE V_TTRIB NUMERIC(15,6);
BEGIN
  FOR SELECT NUMERORECIBO FROM RECIBOS WHERE TALAORECIBO = 'A' AND NUMERORECIBO BETWEEN {br+1} AND {br+11} INTO :NR DO
  BEGIN
    SELECT TOTALEMOLUMENTO, TOTALLANCAMENTO, TOTALREPASSE, TOTALSELO, TOTALISSQN,
           TOTALISSQNREPASSE, TOTALDEPOSITO, TOTALRECIBO, TOTALAPAGAR,
           TOTALISSQNLANCAMENTO, TOTALISSQNENCAMINHA, TOTALISSQNFINAL, TOTALISSQNBRUTO,
           TOTALFRJ, TOTALFRJANTECIPADO, TOTALFUNDEP, TOTALDISTRIBUIDOR{otr_cc_col}{otr_tr_col}
    FROM OBTERTOTAISRECIBO({call_otr_args("'A'", ":NR", "'T'", "'T'")})
    INTO :V_EMOL, :V_LANC, :V_REP, :V_SELO, :V_ISSQN, :V_ISSQNREP, :V_DEP, :V_REC, :V_APAGAR,
         :V_ISSL, :V_ISSE, :V_ISSF, :V_ISSB, :V_FRJ, :V_FRJA, :V_FUNDEP, :V_DISTR{otr_cc_var}{otr_tr_var};
  END
END^
SET TERM ; ^
COMMIT;

{ote_selects}
{otr_selects}
{mov_selects}
{orc_selects}

SELECT 'COMP_DEP|C05_DEPOSITO_ANTECIPADO_E_RECIBO|' || (
  (SELECT COALESCE(VALORTOTALDEPOSITO, 0) FROM OBTERVALORTOTDEPOSITOENCAMINHA('{E[6]}', 'D', 'F')) -
  (SELECT COALESCE(VALORTOTALDEPOSITO, 0) FROM OBTERVALORTOTDEPOSITOENCAMINHA('{E[6]}', 'C', 'F'))
) FROM RDB$DATABASE;

SELECT
  'TBL_ER|' ||
  CASE ER.NUMEROENCAMINHARECIBO
    WHEN {E[1]} THEN 'C01_ENC_SIMPLES_2026'
    WHEN {E[2]} THEN 'C02A_RECIBO_REPASSE_T_2026'
    WHEN {E[3]} THEN 'C02B_RECIBO_REPASSE_F_2026'
    WHEN {E[4]} THEN 'C03_ISSQN_POR_DENTRO_2026'
    WHEN {E[5]} THEN 'C04_TRIBUTOS_ORIGEM_FRJ_FUNDEP_2026'
    WHEN {E[6]} THEN 'C05_DEPOSITO_ANTECIPADO_E_RECIBO'
    WHEN {E[7]} THEN 'C06_COMPROVANTE_CUSTAS'
    WHEN {E[10]} THEN 'C08_MULTI_ENCAMINHAMENTO_RECIBO'
    WHEN {E[12]} THEN 'C09_DEBITO_ESTORNO_E_GRATUITO'
    WHEN {E[13]} THEN 'C10A_CANCELAMENTO_PARCIAL_ENC'
    WHEN {E[14]} THEN 'C10B_RECIBO_CANCELADO_COM_FRJ'
    WHEN {E[15]} THEN 'C11_FLUXO_2027_FALLBACK'
    WHEN {E[16]} THEN 'C12_FLUXO_2027_COM_ELT_ORIGEM'
  END || '|' ||
  COALESCE(ER.TOTALEMOLUMENTO,0) || '|' || COALESCE(ER.TOTALLANCAMENTO,0) || '|' || COALESCE(ER.TOTALREPASSE,0) || '|' ||
  COALESCE(ER.TOTALSELO,0) || '|' || COALESCE(ER.TOTALISSQN,0) || '|' || COALESCE(ER.TOTALDEPOSITO,0) || '|' ||
  COALESCE(ER.TOTALENCAMINHA,0) || '|' || COALESCE(ER.TOTALAPAGAR,0) || '|' ||
  COALESCE(ER.TOTALFRJ,0) || '|' || COALESCE(ER.TOTALFUNDEP,0) || '|' || {er_cc_sel}
FROM ENCAMINHARECIBOS ER
WHERE ER.NUMEROENCAMINHARECIBO IN ({E[1]},{E[2]},{E[3]},{E[4]},{E[5]},{E[6]},{E[7]},{E[10]},{E[12]},{E[13]},{E[14]},{E[15]},{E[16]});

SELECT
  'TBL_REC|' ||
  CASE R.NUMERORECIBO
    WHEN {R['2A']} THEN 'C02A_RECIBO_REPASSE_T_2026'
    WHEN {R['2B']} THEN 'C02B_RECIBO_REPASSE_F_2026'
    WHEN {R['3']} THEN 'C03_ISSQN_POR_DENTRO_2026'
    WHEN {R['4']} THEN 'C04_TRIBUTOS_ORIGEM_FRJ_FUNDEP_2026'
    WHEN {R['5']} THEN 'C05_DEPOSITO_ANTECIPADO_E_RECIBO'
    WHEN {R['8']} THEN 'C08_MULTI_ENCAMINHAMENTO_RECIBO'
    WHEN {R['9']} THEN 'C09_DEBITO_ESTORNO_E_GRATUITO'
    WHEN {R['10B']} THEN 'C10B_RECIBO_CANCELADO_COM_FRJ'
    WHEN {R['11']} THEN 'C11_FLUXO_2027_FALLBACK'
    WHEN {R['12']} THEN 'C12_FLUXO_2027_COM_ELT_ORIGEM'
  END || '|' ||
  COALESCE(R.TOTAISRECIBOCALCULADO,'') || '|' ||
  COALESCE(R.TOTALEMOLUMENTO,0) || '|' || COALESCE(R.TOTALLANCAMENTO,0) || '|' || COALESCE(R.TOTALREPASSE,0) || '|' ||
  COALESCE(R.TOTALSELO,0) || '|' || COALESCE(R.TOTALISSQN,0) || '|' || COALESCE(R.TOTALISSQNREPASSE,0) || '|' ||
  COALESCE(R.TOTALDEPOSITO,0) || '|' || COALESCE(R.TOTALRECIBO,0) || '|' || COALESCE(R.TOTALAPAGAR,0) || '|' ||
  COALESCE(R.TOTALFRJ,0) || '|' || COALESCE(R.TOTALFUNDEP,0) || '|' || {r_cc_sel} || '|' || {r_tr_sel}
FROM RECIBOS R
WHERE R.TALAORECIBO = 'A' AND R.NUMERORECIBO IN ({R['2A']},{R['2B']},{R['3']},{R['4']},{R['5']},{R['8']},{R['9']},{R['10B']},{R['11']},{R['12']});

ROLLBACK;
EXIT;
"""


def _parse_snapshot(rows: list[list[str]]) -> dict[str, Any]:
    snap: dict[str, Any] = {"OTE": {}, "OTR": {}, "MOV": {}, "ORC": {}, "COMP_DEP": {}, "TBL_ER": {}, "TBL_REC": {}}
    ote_keys = ["EMOL", "LANC", "REP", "SELO", "ISSQN", "DEP", "ENC", "APAGAR", "FRJ", "FRJA", "FUNDEP", "DISTR", "CCRCPN", "TISS", "TCBS", "TIBS", "TTRIB", "APAGAR_SEM_TRIB"]
    otr_keys = ["EMOL", "LANC", "REP", "SELO", "ISSQN", "ISSQNREP", "DEP", "REC", "APAGAR", "FRJ", "FRJA", "FUNDEP", "DISTR", "CCRCPN", "TISS", "TCBS", "TIBS", "TTRIB"]
    orc_keys = ["APAGAR", "EMOL", "ISSQN", "SELO", "REP", "DEP", "TISS", "TCBS", "TIBS", "TTRIB"]
    t_er_keys = ["EMOL", "LANC", "REP", "SELO", "ISSQN", "DEP", "ENC", "APAGAR", "FRJ", "FUNDEP", "CCRCPN"]
    t_rec_keys = ["CALC", "EMOL", "LANC", "REP", "SELO", "ISSQN", "ISSQNREP", "DEP", "REC", "APAGAR", "FRJ", "FUNDEP", "CCRCPN", "TISS", "TCBS", "TIBS", "TTRIB"]

    for r in rows:
        if len(r) < 3:
            continue
        tag, cen = r[0], r[1]
        vals = r[2:]
        if tag == "OTE":
            snap["OTE"][cen] = dict(zip(ote_keys, [float(x) for x in vals]))
        elif tag == "OTR":
            snap["OTR"][cen] = dict(zip(otr_keys, [float(x) for x in vals]))
        elif tag == "ORC":
            snap["ORC"][cen] = dict(zip(orc_keys, [float(x) for x in vals]))
        elif tag == "TBL_ER":
            snap["TBL_ER"][cen] = dict(zip(t_er_keys, [float(x) for x in vals]))
        elif tag == "TBL_REC":
            d: dict[str, Any] = {"CALC": vals[0]}
            d.update(dict(zip(t_rec_keys[1:], [float(x) for x in vals[1:]])))
            snap["TBL_REC"][cen] = d
        elif tag == "MOV":
            snap["MOV"][cen] = {"CNT": int(vals[0]), "SUM": float(vals[1]), "LST": vals[2] if len(vals) > 2 else ""}
        elif tag == "COMP_DEP":
            snap["COMP_DEP"][cen] = float(vals[0])
    return snap


def classify_scenario_diff(cid: str, c_res: dict[str, Any]) -> dict[str, str]:
    """Classify scenario diffs into ATENÇÃO, CORREÇÃO, PADRONIZAÇÃO, NOVOS_TRIBUTOS_2027, or IDÊNTICO."""
    diffs = c_res.get("diffs") or {}
    old_d = c_res.get("old") or {}
    new_d = c_res.get("new") or {}

    # 1. Checagem obrigatória de consistência interna na BASE NOVA (nunca mascarar base nova inconsistente)
    if "OTR" in new_d and "MOV" in new_d:
        new_otr = float(new_d["OTR"].get("APAGAR", 0.0))
        new_mov = float(new_d["MOV"].get("SUM", 0.0))
        if abs(new_otr - new_mov) >= 0.005:
            return {
                "status": "ATENÇÃO",
                "reason": (
                    f"Inconsistência na base nova: Recibo (APAGAR={new_otr:.2f}) "
                    f"diverge da Movimentação de Caixa (MOV={new_mov:.2f})."
                ),
            }

    if "OTE" in new_d and "TBL_ER" in new_d and cid != "C08_MULTI_ENCAMINHAMENTO_RECIBO":
        new_ote_ap = float(new_d["OTE"].get("APAGAR", 0.0))
        new_er_ap = float(new_d["TBL_ER"].get("APAGAR", 0.0))
        new_ote_iss = float(new_d["OTE"].get("ISSQN", 0.0))
        new_er_iss = float(new_d["TBL_ER"].get("ISSQN", 0.0))
        if abs(new_ote_ap - new_er_ap) >= 0.005 or abs(new_ote_iss - new_er_iss) >= 0.005:
            return {
                "status": "ATENÇÃO",
                "reason": (
                    f"Inconsistência na base nova entre OBTERTOTENCAMINHA (APAGAR={new_ote_ap:.2f}, ISSQN={new_ote_iss:.2f}) "
                    f"e tabela ENCAMINHARECIBOS (APAGAR={new_er_ap:.2f}, ISSQN={new_er_iss:.2f})."
                ),
            }

    if "OTR" in new_d and "TBL_REC" in new_d:
        new_otr_ap = float(new_d["OTR"].get("APAGAR", 0.0))
        new_rec_ap = float(new_d["TBL_REC"].get("APAGAR", 0.0))
        if abs(new_otr_ap - new_rec_ap) >= 0.005:
            return {
                "status": "ATENÇÃO",
                "reason": (
                    f"Inconsistência na base nova entre OBTERTOTAISRECIBO (APAGAR={new_otr_ap:.2f}) "
                    f"e tabela RECIBOS (APAGAR={new_rec_ap:.2f})."
                ),
            }

    # 2. Sem diffs -> Idêntico
    if not diffs:
        return {
            "status": "IDÊNTICO",
            "reason": "Sem alterações entre Base Antiga e Base Nova.",
        }

    # 3. Cenários 2027 com consistência interna validada acima
    if cid.startswith(("C11", "C12")):
        return {
            "status": "NOVOS_TRIBUTOS_2027",
            "reason": "Ativação de CBS/IBS em 2027 com fechamento consistente entre tabelas, procedures e caixa.",
        }

    # 4. Tabela ENCAMINHARECIBOS passou a alinhar com OBTERTOTENCAMINHA (antes gravava zerado)
    if set(diffs.keys()) == {"TBL_ER"} and "OTE" in old_d and "TBL_ER" in old_d and "TBL_ER" in new_d:
        if cid == "C08_MULTI_ENCAMINHAMENTO_RECIBO":
            old_iss = float(old_d["TBL_ER"].get("ISSQN", 0.0))
            new_emol = float(new_d["TBL_ER"].get("EMOL", 0.0))
            new_iss = float(new_d["TBL_ER"].get("ISSQN", 0.0))
            new_enc = float(new_d["TBL_ER"].get("ENC", 0.0))
            if abs(old_iss) < 0.005 and new_iss > 0.0 and abs(new_enc - (new_emol + new_iss)) < 0.005:
                return {
                    "status": "CORREÇÃO",
                    "reason": (
                        "Tabela ENCAMINHARECIBOS passou a gravar os mesmos totais retornados por OBTERTOTENCAMINHA "
                        "(antes gravava ISSQN zerado)."
                    ),
                }
        else:
            old_ote_ap = float(old_d["OTE"].get("APAGAR", 0.0))
            old_er_ap = float(old_d["TBL_ER"].get("APAGAR", 0.0))
            old_ote_iss = float(old_d["OTE"].get("ISSQN", 0.0))
            old_er_iss = float(old_d["TBL_ER"].get("ISSQN", 0.0))
            if abs(old_er_ap - old_ote_ap) >= 0.005 or abs(old_er_iss - old_ote_iss) >= 0.005:
                return {
                    "status": "CORREÇÃO",
                    "reason": (
                        "Tabela ENCAMINHARECIBOS passou a gravar os mesmos totais retornados por OBTERTOTENCAMINHA "
                        "(antes gravava ISSQN/tributos zerados)."
                    ),
                }

    # 5. Base antiga tinha divergência entre Recibo (OTR) e Caixa (MOV) que agora fecha 100% na base nova
    if "OTR" in old_d and "MOV" in old_d and "OTR" in new_d:
        old_otr = float(old_d["OTR"].get("APAGAR", 0.0))
        old_mov = float(old_d["MOV"].get("SUM", 0.0))
        new_otr = float(new_d["OTR"].get("APAGAR", 0.0))
        if abs(old_otr - old_mov) >= 0.005:
            return {
                "status": "CORREÇÃO",
                "reason": (
                    f"Fechou divergência da base antiga entre Recibo ({old_otr:.2f}) e Caixa ({old_mov:.2f}); "
                    f"na base nova ambos fecham em {new_otr:.2f}."
                ),
            }

    # 6. Correção de ISSQN sobre débito/estorno e item gratuito no C09
    if cid == "C09_DEBITO_ESTORNO_E_GRATUITO" and "OTR" in old_d and "OTR" in new_d:
        old_iss = float(old_d["OTR"].get("ISSQN", 0.0))
        new_iss = float(new_d["OTR"].get("ISSQN", 0.0))
        if abs(new_iss - 15.0) < 0.005 and abs(old_iss - 15.0) >= 0.005:
            return {
                "status": "CORREÇÃO",
                "reason": (
                    f"Corrigiu ISSQN sobre estorno/ato gratuito (antes {old_iss:.2f}, "
                    f"agora {new_iss:.2f} = 5% sobre emolumento líquido)."
                ),
            }

    # 7. Padronização de sinal de TOTALDEPOSITO em OBTERTOTENCAMINHA
    if set(diffs.keys()) == {"OTE"} and set((diffs.get("OTE") or {}).keys()) == {"DEP"}:
        if "OTE" in old_d and "OTE" in new_d:
            old_dep = float(old_d["OTE"].get("DEP", 0.0))
            new_dep = float(new_d["OTE"].get("DEP", 0.0))
            if abs(abs(old_dep) - abs(new_dep)) < 0.005:
                return {
                    "status": "PADRONIZAÇÃO",
                    "reason": "Padronização do sinal de OBTERTOTENCAMINHA.TOTALDEPOSITO (valor absoluto, TOTALAPAGAR e Caixa inalterados).",
                }

    # 8. Padronização de encaminhamento cancelado no C10B
    if cid == "C10B_RECIBO_CANCELADO_COM_FRJ" and all(k in new_d for k in ("OTE", "TBL_ER", "OTR")) and "OTR" in old_d:
        if (
            abs(float(new_d["OTE"].get("APAGAR", -1.0))) < 0.005
            and abs(float(new_d["TBL_ER"].get("APAGAR", -1.0))) < 0.005
            and abs(float(new_d["OTR"].get("APAGAR", 0.0)) - float(old_d["OTR"].get("APAGAR", 0.0))) < 0.005
        ):
            return {
                "status": "PADRONIZAÇÃO",
                "reason": "Padronização de encaminhamento cancelado (SITUACAO='C') zerando valores pendentes sem alterar o total do recibo.",
            }

    # 9. Fallback seguro -> ATENÇÃO
    return {
        "status": "ATENÇÃO",
        "reason": "Divergência não classificada como correção/padronização — revisar valores lado a lado.",
    }


def _compare_snapshots(old_s: dict[str, Any], new_s: dict[str, Any], order: list[str]) -> dict[str, Any]:
    summary: dict[str, Any] = {}
    base_cols_ote = ["EMOL", "LANC", "REP", "SELO", "ISSQN", "DEP", "ENC", "APAGAR", "FRJ", "FRJA", "FUNDEP", "DISTR", "CCRCPN"]
    base_cols_otr = ["EMOL", "LANC", "REP", "SELO", "ISSQN", "ISSQNREP", "DEP", "REC", "APAGAR", "FRJ", "FRJA", "FUNDEP", "DISTR", "CCRCPN"]
    base_cols_er = ["EMOL", "LANC", "REP", "SELO", "ISSQN", "DEP", "ENC", "APAGAR", "FRJ", "FUNDEP", "CCRCPN"]
    base_cols_rec = ["EMOL", "LANC", "REP", "SELO", "ISSQN", "ISSQNREP", "DEP", "REC", "APAGAR", "FRJ", "FUNDEP", "CCRCPN"]
    base_cols_orc = ["APAGAR", "EMOL", "ISSQN", "SELO", "REP", "DEP"]

    def diff_dict(old_d: dict[str, Any], new_d: dict[str, Any], keys: list[str]) -> dict[str, Any]:
        diffs: dict[str, Any] = {}
        for k in keys:
            ov = old_d.get(k, 0.0)
            nv = new_d.get(k, 0.0)
            if abs(nv - ov) >= 0.005:
                diffs[k] = {"old": ov, "new": nv, "delta": round(nv - ov, 6)}
        return diffs

    for cen in order:
        c_res: dict[str, Any] = {"diffs": {}, "old": {}, "new": {}}
        for sec, cols in [
            ("OTE", base_cols_ote),
            ("TBL_ER", base_cols_er),
            ("OTR", base_cols_otr),
            ("TBL_REC", base_cols_rec),
            ("ORC", base_cols_orc),
        ]:
            if cen in old_s[sec] and cen in new_s[sec]:
                c_res["old"][sec] = old_s[sec][cen]
                c_res["new"][sec] = new_s[sec][cen]
                d = diff_dict(old_s[sec][cen], new_s[sec][cen], cols)
                if d:
                    c_res["diffs"][sec] = d
        if cen in old_s["MOV"] and cen in new_s["MOV"]:
            c_res["old"]["MOV"] = old_s["MOV"][cen]
            c_res["new"]["MOV"] = new_s["MOV"][cen]
            if abs(old_s["MOV"][cen]["SUM"] - new_s["MOV"][cen]["SUM"]) >= 0.005:
                c_res["diffs"]["MOV"] = {
                    "old": old_s["MOV"][cen]["SUM"],
                    "new": new_s["MOV"][cen]["SUM"],
                    "delta": round(new_s["MOV"][cen]["SUM"] - old_s["MOV"][cen]["SUM"], 2),
                }
        if cen in old_s["COMP_DEP"] and cen in new_s["COMP_DEP"]:
            c_res["old"]["COMP_DEP"] = old_s["COMP_DEP"][cen]
            c_res["new"]["COMP_DEP"] = new_s["COMP_DEP"][cen]
            if abs(old_s["COMP_DEP"][cen] - new_s["COMP_DEP"][cen]) >= 0.005:
                c_res["diffs"]["COMP_DEP"] = {
                    "old": old_s["COMP_DEP"][cen],
                    "new": new_s["COMP_DEP"][cen],
                    "delta": round(new_s["COMP_DEP"][cen] - old_s["COMP_DEP"][cen], 2),
                }
        c_res["classification"] = classify_scenario_diff(cen, c_res)
        summary[cen] = c_res
    return summary


def _run_sim_script(fb_mgr: FirebirdManager, db: DatabaseTarget, copy_path: pathlib.Path, sql: str) -> list[list[str]]:
    full_sql = f"SET HEADING OFF;\nSET LIST OFF;\nSET WIDTH 4000;\n{sql.strip()}\n"
    rc, out, err = fb_mgr.run_isql(db, copy_path, full_sql, bail=True, timeout=300)
    if fb_mgr.has_isql_error(rc, out, err):
        raise RuntimeError(f"Erro Firebird isql ({db.id}, rc={rc}):\nSTDOUT:\n{out}\nSTDERR:\n{err}")
    rows: list[list[str]] = []
    for raw_line in out.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("Database:") or line.startswith("SQL>"):
            continue
        if "|" in line:
            rows.append([c.strip() for c in line.split("|")])
    return rows


def run_financeiro_origin_simulator(
    fb_mgr: FirebirdManager,
    updater: UpdateEngine,
    db: DatabaseTarget,
    profile: SystemProfile,
    selected_scenarios: Optional[list[str]] = None,
    progress_cb: ProgressCallback = None,
) -> dict[str, Any]:
    t0 = time.time()
    order = [c for c in SCENARIO_ORDER if (not selected_scenarios or c in selected_scenarios)]
    if not order:
        order = list(SCENARIO_ORDER)

    with fb_mgr.disposable_copy(db, role="sim_ant") as ant_copy:
        if progress_cb:
            progress_cb("Simulando cenários na BASE ANTIGA...", 0.15)
        meta_ant = _get_sim_meta(fb_mgr, db, ant_copy)
        fixed_ids = {
            "base_enc": meta_ant["base_enc"],
            "base_rec": meta_ant["base_rec"],
            "base_orc": meta_ant["base_orc"],
            "base_codorc": meta_ant["base_codorc"],
            "cod_lanc": meta_ant["cod_lanc"],
            "cod_emol_norm": meta_ant["cod_emol_norm"],
            "cod_emol_selo": meta_ant["cod_emol_selo"],
        }
        sql_ant = _build_simulation_sql(meta_ant, is_new=False, fixed_ids=fixed_ids)
        rows_ant = _run_sim_script(fb_mgr, db, ant_copy, sql_ant)
        snap_ant = _parse_snapshot(rows_ant)

    with fb_mgr.disposable_copy(db, role="sim_new") as new_copy:
        if progress_cb:
            progress_cb("Atualizando cópia para BASE NOVA...", 0.48)
        up_rep = updater.apply_to_existing_copy(
            db=db,
            copy_path=new_copy,
            xml_path=profile.xml_path,
            target_version=profile.target_version,
            post_update_command=profile.post_update_command,
            post_update_sql=profile.post_update_sql,
            continue_on_error=True,
            ignore_already_exists=True,
            sync_generators=True,
            capture_diff=False,
        )
        if progress_cb:
            progress_cb("Simulando mesmos cenários na BASE NOVA...", 0.8)
        meta_new = _get_sim_meta(fb_mgr, db, new_copy)
        sql_new = _build_simulation_sql(meta_new, is_new=True, fixed_ids=fixed_ids)
        rows_new = _run_sim_script(fb_mgr, db, new_copy, sql_new)
        snap_new = _parse_snapshot(rows_new)

    comp = _compare_snapshots(snap_ant, snap_new, order)
    diff_non_2027 = sum(
        1
        for cid, cdata in comp.items()
        if (cdata.get("diffs") or {}) and not cid.startswith(("C11", "C12"))
    )
    classification_counts = {
        "IDÊNTICO": 0,
        "CORREÇÃO": 0,
        "PADRONIZAÇÃO": 0,
        "NOVOS_TRIBUTOS_2027": 0,
        "ATENÇÃO": 0,
    }
    for cdata in comp.values():
        st_cls = (cdata.get("classification") or {}).get("status", "ATENÇÃO")
        classification_counts[st_cls] = classification_counts.get(st_cls, 0) + 1
    attention_count = classification_counts["ATENÇÃO"]
    if progress_cb:
        progress_cb("Simulador de Origem concluído.", 1.0)

    return {
        "mode": "financeiro",
        "db_id": db.id,
        "db_label": db.label,
        "fb_version": db.fb_version,
        "estado": meta_ant["estado"],
        "orig_cfg": meta_ant["cfg"],
        "lc807": meta_ant["lc807"],
        "repasse_notar": meta_ant["repasse_notar"],
        "update_verdict": up_rep.verdict,
        "fixed_ids": fixed_ids,
        "catalog": {k: SCENARIO_CATALOG[k] for k in order},
        "scenario_details": {k: SCENARIO_DETAILS[k] for k in order},
        "comparison": comp,
        "diff_non_2027_count": diff_non_2027,
        "attention_count": attention_count,
        "classification_counts": classification_counts,
        "elapsed_s": round(time.time() - t0, 2),
    }
