"""Propriedades (refinamento v2, seção 9.2), sobre bases sintéticas aleatórias com semente fixa."""
import random
from dataclasses import replace
from datetime import date, datetime, timedelta

import pytest

from billing.base import AnulacaoLote, BaseVidas, ReversaoAnulacao
from billing.core import calcular
from conftest import AURORA, BRAVO, CEDRO, CLIENTE, DELTA, ESTRELA, FARO, Sintetica, dt

CLIENTES = {"Aurora Logística": [AURORA], "Bravo Tecnologia": [BRAVO], "Delta Benefícios": [DELTA],
            "Estrela Indústria": ESTRELA, "Faro Serviços": [FARO], "Grupo Cedro": CEDRO}
COMP = "2026-10"
K = dt("2026-11-13")
SEMENTES = range(12)


def aleatoria(cnpjs, semente, n=25) -> Sintetica:
    """Vidas com entradas, trocas de plano, saídas e transferências; atrasos de 0 a 20 dias.
    Cada (pessoa, CNPJ) tem datas informadas distintas, para a ordem de chegada ser a única coisa que muda."""
    rnd = random.Random(semente)
    s = Sintetica()
    for i in range(n):
        pid = f"p{i}"
        if i and rnd.random() < 0.3:
            s.pessoa(pid, "dependente", f"p{rnd.randrange(i)}")
        else:
            s.pessoa(pid)
        cn = rnd.choice(cnpjs)
        ini = date(2026, 8, 1) + timedelta(days=rnd.randrange(85))
        atraso = lambda: timedelta(days=rnd.randrange(21), hours=rnd.randrange(1, 23))
        s.ev(pid, cn, "entrada", ini.isoformat(), processado=str(datetime.combine(ini, datetime.min.time()) + atraso()),
             plano=rnd.choice(["Base", "Plus"]), origem=rnd.choice(["carga_rh", "portal_rh"]))
        d = ini
        for _ in range(rnd.randrange(3)):
            d = d + timedelta(days=rnd.randrange(1, 25))
            tipo = rnd.choice(["troca_plano", "saida"])
            s.ev(pid, cn, tipo, d.isoformat(), processado=str(datetime.combine(d, datetime.min.time()) + atraso()),
                 plano=rnd.choice(["Base", "Plus"]))
            if tipo == "saida":
                if len(cnpjs) > 1 and rnd.random() < 0.5:      # transferência no mesmo dia
                    cn2 = rnd.choice([c for c in cnpjs if c != cn])
                    s.ev(pid, cn2, "entrada", d.isoformat(), processado=str(datetime.combine(d, datetime.min.time()) + atraso()))
                break
    return s


@pytest.mark.parametrize("cliente", CLIENTES)
@pytest.mark.parametrize("semente", SEMENTES)
def test_monotonicidade_mais_uma_vida_nunca_diminui(contratos, cliente, semente):
    s = aleatoria(CLIENTES[cliente], semente)
    c = contratos[cliente]
    antes = calcular(c, COMP, K, s.base())
    s.ev("nova", CLIENTES[cliente][0], "entrada", "2026-09-01")
    depois = calcular(c, COMP, K, s.base())
    assert sum(l.quantidade for l in depois.linhas) >= sum(l.quantidade for l in antes.linhas)
    assert depois.total >= antes.total      # Delta por volume é exceção só na borda da faixa (teste abaixo)


def test_delta_por_volume_nao_e_monotona_no_degrau(contratos):
    """Achado documentado, não bug: pela leitura 'volume' a 5.001ª vida baixa a nota em R$ 4.991,00."""
    s = Sintetica()
    for i in range(5000):
        s.ev(f"p{i}", DELTA, "entrada", "2026-09-01")
    c = contratos["Delta Benefícios"]
    a = calcular(c, COMP, K, s.base())
    s.ev("p5000", DELTA, "entrada", "2026-09-01")
    b = calcular(c, COMP, K, s.base())
    assert b.total - a.total == -4991
    assert calcular(c, COMP, K, s.base(), {"faixa": "progressiva"}).total - a.total == 9


@pytest.mark.parametrize("cliente", CLIENTES)
@pytest.mark.parametrize("semente", SEMENTES)
def test_ordem_de_chegada_nao_muda_o_resultado(contratos, cliente, semente):
    s = aleatoria(CLIENTES[cliente], semente)
    base = s.base()
    rnd = random.Random(1000 + semente)
    tempos = [e.processado_em for e in s.eventos]
    rnd.shuffle(tempos)
    embaralhada = BaseVidas([replace(e, processado_em=t) for e, t in zip(s.eventos, tempos)], s.pessoas, CLIENTE)
    c = contratos[cliente]
    K_tudo = dt("2027-01-01")        # todos os eventos já conhecidos: só a ordem de chegada muda
    a, b = calcular(c, COMP, K_tudo, base), calcular(c, COMP, K_tudo, embaralhada)
    assert [(l.cnpj_tomador, l.item, l.quantidade, l.valor) for l in a.linhas] == \
           [(l.cnpj_tomador, l.item, l.quantidade, l.valor) for l in b.linhas]


@pytest.mark.parametrize("cliente", CLIENTES)
@pytest.mark.parametrize("semente", SEMENTES)
def test_anular_e_desanular_volta_ao_original(contratos, cliente, semente):
    s = aleatoria(CLIENTES[cliente], semente)
    base = s.base()
    lote = sorted(base.lotes())[semente % len(base.lotes())]
    a = AnulacaoLote(anulacao_id="A", lotes=[lote], motivo="teste", solicitado_por="ana", aprovado_por="bia",
                     conhecido_em=dt("2026-11-01"))
    r = ReversaoAnulacao(anulacao_id="A", motivo="lote era legítimo", solicitado_por="bia", aprovado_por="caio",
                         conhecido_em=dt("2026-11-05"))
    c = contratos[cliente]
    original = calcular(c, COMP, K, base)
    ida_e_volta = calcular(c, COMP, K, base.com_anulacoes([a], [r]))
    assert ida_e_volta.linhas == original.linhas
    assert ida_e_volta.hash_conhecimento == original.hash_conhecimento


@pytest.mark.parametrize("cliente", CLIENTES)
@pytest.mark.parametrize("semente", SEMENTES)
def test_reprodutibilidade_bitemporal(contratos, cliente, semente):
    """O cálculo em K não muda quando chegam eventos e anulações conhecidos depois de K."""
    s = aleatoria(CLIENTES[cliente], semente)
    c = contratos[cliente]
    Kp = dt("2026-10-20")
    antes = calcular(c, COMP, Kp, s.base())
    s.ev("tarde", CLIENTES[cliente][0], "entrada", "2026-10-01", processado="2026-10-25 10:00")
    s.ev("p0", CLIENTES[cliente][0], "saida", "2026-10-02", processado="2026-10-26 10:00")
    b = s.base()
    lote = sorted(b.lotes())[0]
    b = b.com_anulacoes([AnulacaoLote(anulacao_id="T", lotes=[lote], motivo="tarde", solicitado_por="a",
                                      aprovado_por="b", conhecido_em=dt("2026-10-30"))])
    depois = calcular(c, COMP, Kp, b)
    assert depois.hash_resultado == antes.hash_resultado


def test_hash_congelado_na_base_real(contratos, base_real):
    from billing.base import carregar_base
    outra = carregar_base()
    for cli, c in contratos.items():
        a = calcular(c, COMP, K, base_real)
        b = calcular(c, COMP, K, outra)
        assert a.hash_resultado == b.hash_resultado, cli
        assert calcular(c, COMP, K, base_real, {"saida": "exclusiva"}).hash_resultado != a.hash_resultado or cli == "Estrela Indústria"


@pytest.mark.parametrize("semente", SEMENTES)
def test_cedro_soma_das_notas_igual_ao_grupo(contratos, semente):
    s = aleatoria(CEDRO, semente, n=60)
    for h in ({}, {"contagem": "vinculos"}, {"desempate_transferencia": "ordem_cnpj"}):
        r = calcular(contratos["Grupo Cedro"], COMP, K, s.base(), h)
        assert r.total == sum(l.quantidade for l in r.linhas) * 8
