"""D2: memória de cálculo estruturada e navegável. Cada valor precisa chegar à cláusula, aos parâmetros
(com status), às vidas contadas e aos eventos que as fundamentam."""
import json
from datetime import datetime
from decimal import Decimal as D

import pytest

from billing.base import AnulacaoLote
from billing.core import calcular
from billing.core.contratos import carregar_clausulas
from billing.core.memoria import Ref, clausulas_da_fonte
from billing.rastreio import Rastreador, RefDesconhecida
from conftest import AURORA, BRAVO, CEDRO, DELTA, dt, escopo_total

HOJE = datetime(2026, 11, 13)
COMPS = ["2026-08", "2026-09", "2026-10"]


@pytest.fixture(scope="module")
def calculos(contratos, base_real):
    return [calcular(c, comp, HOJE, base_real) for c in contratos.values() for comp in COMPS]


@pytest.fixture(scope="module")
def rast(contratos, base_real, notas, calculos):
    r = Rastreador(contratos, base_real, notas).visao(escopo_total(contratos))
    for c in calculos:
        r.registrar(c)
    return r


# ---------------- coerência interna ----------------
def test_soma_dos_pesos_das_vidas_fecha_a_quantidade_de_cada_linha(calculos):
    """Ou fecha exatamente, ou a diferença é o mínimo contratual, e há um passo que diz isso."""
    minimos = 0
    for c in calculos:
        for l in c.linhas:
            soma = sum((f.peso for f in l.fundamentos), D(0))
            if soma != l.quantidade:
                minimos += 1
                ref_min = c.parametros["minimo_vidas"].ref
                assert l.quantidade == c.parametros["minimo_vidas"].valor > soma
                assert any(ref_min in p.parametros and l.id in p.linhas for p in c.passos)
    assert minimos == 1          # Estrela 10/2026: 479 vidas, cobra o mínimo de 500 (cl. 5.2)


def test_cada_vida_aparece_uma_vez_por_linha(calculos):
    for c in calculos:
        for l in c.linhas:
            ids = [f.pessoa_id for f in l.fundamentos]
            if l.base_calculo != "vidas-dia":           # pró-rata soma por vínculo (pessoa, CNPJ)
                assert len(ids) == len(set(ids)), (c.cliente, l.item)


def test_bravo_so_conta_titulares(calculos):
    for c in calculos:
        if c.cliente == "Bravo Tecnologia":
            assert {f.tipo_pessoa for f in c.linhas[0].fundamentos} == {"titular"}


def test_textos_do_d1_saem_dos_passos(calculos):
    for c in calculos:
        assert c.memoria == [p.texto for p in c.passos]


def test_todo_passo_com_valor_aponta_para_clausula(calculos):
    for c in calculos:
        for p in c.passos:
            if p.valor is not None:
                assert p.clausulas, (c.cliente, p.texto)


def test_linha_sabe_quais_hipoteses_a_afetam(calculos):
    for c in calculos:
        for l in c.linhas:
            assert set(l.hipoteses) <= set(c.hipoteses_usadas)
            assert l.definitiva == (not l.hipoteses)
            for n in l.hipoteses:
                assert c.parametros[n].status == "hipotese" and c.parametros[n].alternativas


def test_delta_linha_depende_da_hipotese_de_faixa_e_saida(calculos):
    c = next(x for x in calculos if x.cliente == "Delta Benefícios")
    assert set(c.linhas[0].hipoteses) == {"faixa", "saida"}


def test_parametros_confirmados_e_hipoteses_separados(calculos):
    for c in calculos:
        hip = {n for n, p in c.parametros.items() if p.status == "hipotese"}
        assert hip == set(c.hipoteses_usadas)


# ---------------- catálogo de cláusulas ----------------
def test_toda_clausula_citada_existe_no_texto_do_contrato(contratos):
    cat = carregar_clausulas()
    for c in contratos.values():
        nums = cat[(c.contrato_id, c.versao)]["clausulas"]
        for nome, p in list(c.params.items()) + [("emissao", c.emissao)]:
            for n in clausulas_da_fonte(p.fonte):
                assert n in nums, (c.contrato_id, nome, n)


def test_texto_da_clausula_e_literal_do_pdf():
    cat = carregar_clausulas()
    assert "dia 26 (vinte e seis)" in cat[("CT-AURORA", 1)]["clausulas"]["5.3"]["texto"]
    assert "ao menos 1 (um) dia" in cat[("CT-DELTA", 1)]["clausulas"]["7.2"]["texto"]


# ---------------- hashes ----------------
def test_hash_memoria_e_deterministico(contratos, base_real):
    a = calcular(contratos["Grupo Cedro"], "2026-10", HOJE, base_real)
    b = calcular(contratos["Grupo Cedro"], "2026-10", HOJE, base_real)
    assert a.hash_memoria == b.hash_memoria and a.ref == b.ref


def test_mesmo_valor_por_caminhos_diferentes_muda_so_o_hash_da_memoria(contratos, sint):
    from conftest import Sintetica
    b1 = Sintetica().ev("p1", AURORA, "entrada", "2026-09-01").base()
    b2 = Sintetica().ev("p2", AURORA, "entrada", "2026-09-01").base()
    r1 = calcular(contratos["Aurora Logística"], "2026-10", dt("2026-11-01"), b1)
    r2 = calcular(contratos["Aurora Logística"], "2026-10", dt("2026-11-01"), b2)
    assert r1.total == r2.total
    assert r1.hash_memoria != r2.hash_memoria


# ---------------- fundamentos em base sintética ----------------
def test_fundamentos_sao_exatamente_as_vidas_do_dia_26(contratos, sint):
    b = (sint.ev("a", AURORA, "entrada", "2026-10-01").ev("b", AURORA, "entrada", "2026-10-27")
         .ev("c", AURORA, "entrada", "2026-09-01").ev("c", AURORA, "saida", "2026-10-20").base())
    r = calcular(contratos["Aurora Logística"], "2026-10", dt("2026-11-01"), b)
    l = r.linha(item="Mensalidade Plano Base")
    assert [f.pessoa_id for f in l.fundamentos] == ["a"]
    assert l.fundamentos[0].eventos == [1]


def test_pro_rata_peso_e_vidas_dia(contratos, sint):
    from conftest import FARO
    b = sint.ev("a", FARO, "entrada", "2026-10-22").base()
    r = calcular(contratos["Faro Serviços"], "2026-10", dt("2026-11-01"), b)
    assert r.linhas[0].fundamentos[0].peso == 10


def test_cedro_fundamentos_do_dia_do_maximo(contratos, sint):
    b = (sint.ev("a", CEDRO[0], "entrada", "2026-10-01").ev("b", CEDRO[1], "entrada", "2026-10-05")
         .ev("b", CEDRO[1], "saida", "2026-10-06").ev("c", CEDRO[2], "entrada", "2026-10-06").base())
    r = calcular(contratos["Grupo Cedro"], "2026-10", dt("2026-11-01"), b)
    assert sum(len(l.fundamentos) for l in r.linhas) == 3        # 06/10: a, b (saída inclusiva) e c


# ---------------- navegação ----------------
def test_navega_da_cobranca_ate_o_lote(rast, calculos):
    c = next(x for x in calculos if x.cliente == "Aurora Logística" and x.competencia == "2026-10")
    t = rast.caminho(c.ref_linha("L2"), max_vidas=2)
    assert t["linha"]["item"] == "Mensalidade Plano Plus"
    cl = [x for p in t["passos"] for x in p["clausulas"]]
    assert any(x["numero"] == "5.3" and "dia 26" in x["texto"] for x in cl)
    pr = {x["nome"]: x for p in t["passos"] for x in p["parametros"]}
    assert pr["dia_apuracao"]["status"] == "confirmado" and pr["corte"]["status"] == "hipotese"
    ev = t["vidas"]["amostra"][0]["eventos"][0]
    assert ev["tipo"] == "evento" and ev["lote"].startswith("lote:")
    assert rast.resolver(ev["lote"])["tipo"] == "lote"


def test_lote_anulado_aparece_no_calculo_e_no_lote(rast, calculos):
    c = next(x for x in calculos if x.cliente == "Delta Benefícios" and x.competencia == "2026-10")
    lote = "carga_rh:Delta Benefícios:2026-10-07"
    assert lote in c.lotes_anulados
    assert Ref.lote(lote) in rast.resolver(c.ref)["links"]
    r = rast.resolver(Ref.lote(lote))
    assert r["anulado_hoje"] and r["anulacoes"][0]["anulacao_id"] == "ANL-2026-0001" and r["eventos"] == 600


def test_paginacao_das_vidas(rast, calculos):
    c = next(x for x in calculos if x.cliente == "Delta Benefícios")
    p1 = rast.resolver(c.ref_linha("L1"), limite=10)
    p2 = rast.resolver(c.ref_linha("L1"), limite=10, deslocamento=10)
    assert p1["fundamentos"]["total"] == int(c.linhas[0].quantidade)
    assert {x["pessoa"] for x in p1["fundamentos"]["itens"]}.isdisjoint({x["pessoa"] for x in p2["fundamentos"]["itens"]})


def test_nota_e_parametro_resolvem(rast):
    assert rast.resolver(Ref.nota("NF-01187"))["quantidade"] == 499
    p = rast.resolver("parametro:CT-BRAVO@v1/criterio_efetivo")
    assert p["status"] == "hipotese" and p["links"] == ["clausula:CT-BRAVO@v1#4.4"]


def test_ref_desconhecida_falha_alto(rast):
    for r in ["clausula:CT-AURORA@v1#9.9", "pessoa:NAO", "linha:0000/L1", "parametro:CT-AURORA@v9/x", "xyz"]:
        with pytest.raises((RefDesconhecida, ValueError)):
            rast.resolver(r)


def test_versao_para_agente_nao_expoe_pessoa_nem_evento(rast, calculos, base_real):
    c = next(x for x in calculos if x.cliente == "Bravo Tecnologia")
    texto = json.dumps(rast.para_agente(rast.caminho(c.ref_linha("L1"), max_vidas=3)), ensure_ascii=False)
    assert "pessoa:" not in texto and "evento:" not in texto and '"evento_inicio": 6' not in texto
    assert not any(pid in texto for pid in list(base_real.pessoas)[:2000])
    op = rast.para_agente(rast.resolver(c.ref_linha("L1"), limite=1))["fundamentos"]["itens"][0]["pessoa"]
    assert rast.resolver(op)["tipo"] == "pessoa"          # o servidor resolve; o agente só vê o opaco
