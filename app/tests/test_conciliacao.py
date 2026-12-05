"""D2: decomposição das divergências (execução, método, janela, retroativo) e reconciliação bruta e líquida.
Validação contra os scripts de investigação: saidas/conciliacao_v2.json (scripts/06_conciliacao_v2.py)."""
import json
from decimal import Decimal as D
from pathlib import Path

import pytest

from billing.conciliacao import COMPONENTES, conciliar, linhas_de_nota, registrar_no_rastreador
from conftest import escopo_total
from billing.rastreio import Rastreador

V2 = Path(__file__).resolve().parents[2] / "saidas" / "conciliacao_v2.json"


@pytest.fixture(scope="module")
def conc(conciliacao_real):
    return conciliacao_real


@pytest.fixture(scope="module")
def v2():
    return {(x["cliente"], x["competencia"], x["linha"]): x for x in json.loads(V2.read_text(encoding="utf-8"))}


def test_28_linhas_de_nota(notas, contratos):
    ls = linhas_de_nota(notas, contratos)
    assert len(ls) == 28
    assert sum(l.cobrado for l in ls) == D("233561.50")


# ---------------- igual ao script 06, linha a linha ----------------
def test_valores_padrao_iguais_ao_v2_em_todas_as_linhas(conc, v2):
    for l in conc.linhas:
        x = v2[(l.nota.cliente, l.nota.competencia, l.nota.chave)]
        assert D(x["C"]) == l.C
        for k in ("P", "R_corte", "R_emis", "R_hoje"):
            assert D(x[k]) == getattr(l, k), (l.nota.nota_id, k)
        for k in COMPONENTES:
            assert D(x[k]) == l.componentes[k].valor, (l.nota.nota_id, k)


def test_faixas_iguais_ao_v2_com_duas_diferencas_explicadas(conc, v2):
    """Delta: no D1 a anulação ANL-2026-0001 é fato aprovado, não hipótese; a faixa fica dentro da do v2.
    Faro: o D1 acrescentou a hipótese de arredondamento por pessoa; muda centavos."""
    for l in conc.linhas:
        x = v2[(l.nota.cliente, l.nota.competencia, l.nota.chave)]
        for k in COMPONENTES:
            f2 = tuple(D(y) for y in x["faixa"][k])
            f = l.componentes[k].faixa
            if l.nota.cliente == "Delta Benefícios":
                assert f2[0] <= f[0] <= f[1] <= f2[1]
            elif l.nota.cliente == "Faro Serviços":
                assert abs(f[0] - f2[0]) <= D("0.03") and abs(f[1] - f2[1]) <= D("0.03")
            else:
                assert f == f2, (l.nota.nota_id, l.nota.chave, k)


# ---------------- agregados (refinamento v2, 1.4) ----------------
@pytest.mark.parametrize("nome,liq,bruto,afet", [
    ("E_exec", "-2505.00", "2505.00", 1), ("D_metodo", "780.74", "2648.80", 14),
    ("D_janela", "-111.96", "212.60", 8), ("D_retro", "-5178.72", "9410.28", 9),
    ("total_emissao", "-1836.22", "5333.56", 20), ("total_hoje", "-7014.94", "13932.42", 24)])
def test_agregados_liquido_e_bruto(conc, nome, liq, bruto, afet):
    a = conc.agregado(nome)
    assert (a.liquido, a.bruto, a.linhas_afetadas) == (D(liq), D(bruto), afet)
    assert a.a_cobrar + a.a_devolver == a.liquido and a.a_cobrar - a.a_devolver == a.bruto


def test_totais(conc):
    assert conc.totais == {"cobrado": D("233561.50"), "R_emis": D("231725.28"), "R_hoje": D("226546.56")}


@pytest.mark.parametrize("cliente,liq,bruto", [
    ("Aurora Logística", "-130.50", "160.50"), ("Bravo Tecnologia", "-2490.00", "2520.00"),
    ("Delta Benefícios", "390.00", "390.00"), ("Faro Serviços", "2.28", "15.06"),
    ("Estrela Indústria", "0.00", "0.00"), ("Grupo Cedro", "392.00", "2248.00")])
def test_por_cliente_na_emissao(conc, cliente, liq, bruto):
    a = conc.agregado("total_emissao", cliente)
    assert (a.liquido, a.bruto) == (D(liq), D(bruto))


def test_cedro_outubro_liquido_esconde_duas_notas_erradas(conc):
    out = {l.nota.chave[-7:]: l.total_emissao for l in conc.linhas
           if l.nota.cliente == "Grupo Cedro" and l.nota.competencia == "2026-10"}
    assert out["0001-32"] == D("1024.00") and out["0001-70"] == D("-920.00")
    a = conc.agregado("total_emissao", "Grupo Cedro")
    assert a.bruto > 5 * abs(a.liquido)


def test_componentes_somam_o_total_de_cada_linha(conc):
    for l in conc.linhas:
        assert sum(l.componentes[k].valor for k in COMPONENTES) == l.total_hoje
        assert l.componentes["E_exec"].valor + l.componentes["D_metodo"].valor + l.componentes["D_janela"].valor \
            == l.total_emissao


# ---------------- objetividade ----------------
OBJETIVOS_V2 = {("NF-01187", "E_exec", "-2505.00"), ("NF-01187", "D_janela", "15.00"), ("NF-01187", "D_retro", "15.00"),
                ("NF-01299", "D_janela", "15.00"), ("NF-01250", "D_janela", "15.00"), ("NF-01306", "D_janela", "-108.00"),
                ("NF-01208", "D_retro", "-9.50"), ("NF-01320", "D_retro", "-95.00"),
                ("NF-01222", "D_metodo", "120.00"), ("NF-01229", "D_metodo", "72.00")}


def test_componentes_objetivos(conc):
    obj = {(l.nota.nota_id, c.nome, str(c.valor)) for l, c in conc.objetivos()}
    # D2 acrescenta um: com a anulação como fato aprovado, o retroativo da Delta em agosto não depende de hipótese
    assert obj == OBJETIVOS_V2 | {("NF-01201", "D_retro", "2061.00")}


def test_erro_objetivo_de_execucao_so_na_bravo(conc):
    e = [(l.nota.nota_id, l.componentes["E_exec"].valor) for l in conc.linhas if l.componentes["E_exec"].valor]
    assert e == [("NF-01187", D("-2505.00"))]
    c = next(l for l in conc.linhas if l.nota.nota_id == "NF-01187").componentes["E_exec"]
    assert c.objetivo and c.hipoteses_que_mexem == [] and "corrigir" in c.quem_resolve


def test_sensibilidade_aponta_a_hipotese_que_mexe(conc):
    l = next(l for l in conc.linhas if l.nota.nota_id == "NF-01348")      # Cedro out /0001-70
    assert "rateio" in l.componentes["D_metodo"].hipoteses_que_mexem


def test_trocar_hipotese_padrao_muda_o_cenario(notas, contratos, base_real):
    c = conciliar([n for n in notas if n["cliente"] == "Delta Benefícios"], contratos, base_real,
                  hipoteses={"Delta Benefícios": {"faixa": "progressiva"}}, grade=False)
    assert c.hipoteses_padrao["Delta Benefícios"]["faixa"] == "progressiva"
    assert c.linhas[0].R_hoje != D("47520.00")


# ---------------- navegação ----------------
def test_componente_navegavel_ate_as_linhas_do_motor(conc, notas, contratos, base_real):
    rast = Rastreador(contratos, base_real, notas).visao(escopo_total(contratos))
    c2 = conciliar([n for n in notas if n["nota_id"] == "NF-01187"], contratos, base_real, grade=False,
                   registrar=rast.registrar)
    registrar_no_rastreador(rast, c2, base_real, contratos)
    l = c2.linhas[0]
    comp = rast.resolver(l.ref_componente("D_retro"))
    assert comp["valor"] == "15.00" and comp["de"] == l.calculos["emissao"]
    lin = rast.resolver(comp["para"])
    assert lin["valor"] == "5010.00" and lin["clausulas"]
    proc = rast.resolver(rast.resolver(l.ref_componente("E_exec"))["para"])
    assert proc["itens"][0]["cobrado_q"] == 499 and proc["itens"][0]["reproduzido_q"] == 332
