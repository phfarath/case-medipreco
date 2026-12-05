"""Testes derivados das cláusulas (refinamento v2, seção 9.1). Bases sintéticas pequenas sobre os CNPJs reais.
Cada teste cita a cláusula. Onde o resultado depende de hipótese, o teste fixa a hipótese explicitamente."""
from datetime import datetime
from decimal import Decimal as D

import pytest

from billing.base import AnulacaoLote
from billing.core import calcular, compensacao_bravo, diferenca
from billing.core.dinheiro import ratear
from conftest import AURORA, BRAVO, CEDRO, DELTA, ESTRELA, FARO, dt

K_OUT = dt("2026-11-01")


# ---------------- Aurora (cl. 5.1 a 5.3) ----------------
class TestAurora:
    def calc(self, contratos, b, **h):
        return calcular(contratos["Aurora Logística"], "2026-10", K_OUT, b, h or None)

    def test_entrou_dia_10_saiu_dia_20_nao_conta_no_dia_26(self, contratos, sint):
        b = sint.ev("p1", AURORA, "entrada", "2026-10-10").ev("p1", AURORA, "saida", "2026-10-20").base()
        r = self.calc(contratos, b)
        assert r.total == 0

    def test_entrou_dia_27_nao_conta(self, contratos, sint):
        b = sint.ev("p1", AURORA, "entrada", "2026-10-27").base()
        assert self.calc(contratos, b).total == 0

    def test_troca_de_plano_no_meio_do_mes_cobra_o_plano_do_dia_26(self, contratos, sint):
        b = (sint.ev("p1", AURORA, "entrada", "2026-09-01", plano="Base")
             .ev("p1", AURORA, "troca_plano", "2026-10-15", plano="Plus").base())
        r = self.calc(contratos, b)
        assert r.linha(item="Mensalidade Plano Plus").quantidade == 1
        assert r.linha(item="Mensalidade Plano Base").quantidade == 0
        assert r.total == D("12.00")

    def test_saida_no_proprio_dia_26_depende_da_hipotese(self, contratos, sint):
        b = sint.ev("p1", AURORA, "entrada", "2026-09-01").ev("p1", AURORA, "saida", "2026-10-26").base()
        assert self.calc(contratos, b).total == D("7.50")                  # padrão: inclusiva
        assert self.calc(contratos, b, saida="exclusiva").total == 0

    def test_dependente_conta_como_vida_no_plano_do_titular(self, contratos, sint):
        b = (sint.pessoa("t1").pessoa("d1", "dependente", "t1")
             .ev("t1", AURORA, "entrada", "2026-09-01", plano="Plus")
             .ev("d1", AURORA, "entrada", "2026-09-01", plano="Plus").base())
        assert self.calc(contratos, b).linha(item="Mensalidade Plano Plus").quantidade == 2

    def test_dia_26_no_sabado_com_corte_util_anterior(self, contratos, sint):
        # 26/09/2026 é sábado; quem entrou no sábado só conta se o corte for o próprio dia 26
        b = sint.ev("p1", AURORA, "entrada", "2026-09-26").base()
        c = contratos["Aurora Logística"]
        assert calcular(c, "2026-09", K_OUT, b).total == D("7.50")
        assert calcular(c, "2026-09", K_OUT, b, {"corte": "util_anterior"}).total == 0


# ---------------- Bravo (cl. 4.1 a 4.4) ----------------
class TestBravo:
    def test_dependentes_ficam_de_fora(self, contratos, sint):
        b = (sint.pessoa("t1").pessoa("d1", "dependente", "t1").pessoa("d2", "dependente", "t1")
             .ev("t1", BRAVO, "entrada", "2026-09-01").ev("d1", BRAVO, "entrada", "2026-09-01")
             .ev("d2", BRAVO, "entrada", "2026-09-01").base())
        r = calcular(contratos["Bravo Tecnologia"], "2026-10", dt("2026-09-27"), b)
        assert r.linha().quantidade == 1 and r.total == D("15.00")

    def test_antecipado_usa_dia_26_do_mes_anterior(self, contratos, sint):
        b = sint.ev("t1", BRAVO, "entrada", "2026-09-27").base()      # entrou depois do dia 26/09
        assert calcular(contratos["Bravo Tecnologia"], "2026-10", K_OUT, b).total == 0

    def test_saida_no_dia_26_inclusiva_vs_exclusiva(self, contratos, sint):
        b = sint.ev("t1", BRAVO, "entrada", "2026-08-01").ev("t1", BRAVO, "saida", "2026-09-26").base()
        c = contratos["Bravo Tecnologia"]
        assert calcular(c, "2026-10", dt("2026-09-27"), b).total == D("15.00")
        assert calcular(c, "2026-10", dt("2026-09-27"), b, {"saida": "exclusiva"}).total == 0

    def test_compensacao_44_mais_correcao_igual_efetivo_menos_cobrado(self, contratos, sint):
        b = (sint.ev("t1", BRAVO, "entrada", "2026-08-01").ev("t2", BRAVO, "entrada", "2026-08-01")
             .ev("t3", BRAVO, "entrada", "2026-10-10").base())
        r = compensacao_bravo(contratos["Bravo Tecnologia"], "2026-10", b, cobrado=4,
                              emissao_em=dt("2026-09-27"), efetivo_em=dt("2026-11-27"))
        assert (r.devido, r.cobrado, r.efetivo) == (2, 4, 3)
        assert r.compensacao_44 == D("15.00")       # 1 titular a mais no mês: débito pela 4.4
        assert r.correcao_erro == D("-30.00")       # nota cobrou 2 a mais do que devia
        assert r.total == (r.efetivo - r.cobrado) * 15 == D("-15.00")

    def test_efetivo_antes_do_fim_do_mes_e_recusado(self, contratos, sint):
        b = sint.ev("t1", BRAVO, "entrada", "2026-08-01").base()
        with pytest.raises(ValueError, match="não terminou"):
            compensacao_bravo(contratos["Bravo Tecnologia"], "2026-11", b, 1, dt("2026-10-27"), dt("2026-11-13"))


# ---------------- Cedro (cl. 6.1 a 6.3) ----------------
class TestCedro:
    A, B = CEDRO[2], CEDRO[0]     # A é o maior CNPJ: separa 'destino' de 'ordem_cnpj'

    def base_transferencia(self, sint):
        return (sint.ev("p", self.A, "entrada", "2026-09-01").ev("p", self.A, "saida", "2026-10-01")
                .ev("p", self.B, "entrada", "2026-10-01").ev("q", self.A, "entrada", "2026-09-01").base())

    def test_transferencia_no_mes_nao_conta_duas_vezes(self, contratos, sint):
        r = calcular(contratos["Grupo Cedro"], "2026-10", K_OUT, self.base_transferencia(sint))
        assert sum(l.quantidade for l in r.linhas) == 2 and r.total == D("16.00")

    def test_contagem_por_vinculo_contaria_duas_vezes(self, contratos, sint):
        r = calcular(contratos["Grupo Cedro"], "2026-10", K_OUT, self.base_transferencia(sint), {"contagem": "vinculos"})
        assert r.total == D("24.00")    # mostra por que 'pessoas' é a hipótese padrão

    def test_desempate_do_dia_da_transferencia(self, contratos, sint):
        b = self.base_transferencia(sint)
        c = contratos["Grupo Cedro"]
        destino = calcular(c, "2026-10", K_OUT, b)
        ordem = calcular(c, "2026-10", K_OUT, b, {"desempate_transferencia": "ordem_cnpj"})
        assert destino.linha(self.B).quantidade == 1 and destino.linha(self.A).quantidade == 1
        assert ordem.linha(self.B).quantidade == 0 and ordem.linha(self.A).quantidade == 2
        assert destino.total == ordem.total     # o desempate só muda o rateio, nunca o total do grupo

    def test_rateio_fecha_no_centavo(self):
        partes = ratear(D("100.00"), {"a": 1, "b": 1, "c": 1})
        assert partes == {"a": D("33.34"), "b": D("33.33"), "c": D("33.33")}
        assert sum(partes.values()) == D("100.00")

    def test_rateio_soma_o_valor_do_grupo(self, contratos, base_real):
        for comp in ("2026-08", "2026-09", "2026-10"):
            r = calcular(contratos["Grupo Cedro"], comp, dt("2026-11-13"), base_real)
            assert r.total == sum(l.quantidade for l in r.linhas) * 8


# ---------------- Delta (cl. 7.1 a 7.3) ----------------
class TestDelta:
    def base_n(self, sint, n):
        for i in range(n):
            sint.ev(f"p{i}", DELTA, "entrada", "2026-09-01", processado="2026-09-01 09:00", origem="carga_rh")
        return sint

    def test_um_dia_ativo_cobra_mensalidade_cheia(self, contratos, sint):
        b = sint.ev("p1", DELTA, "entrada", "2026-10-31").base()
        assert calcular(contratos["Delta Benefícios"], "2026-10", K_OUT, b).total == D("10.00")

    @pytest.mark.parametrize("n, volume, progressiva", [
        (5000, D("50000.00"), D("50000.00")),
        (5001, D("45009.00"), D("50009.00")),
    ])
    def test_vida_abaixo_e_acima_da_borda_da_faixa(self, contratos, sint, n, volume, progressiva):
        b = self.base_n(sint, n).base()
        c = contratos["Delta Benefícios"]
        assert calcular(c, "2026-10", K_OUT, b).total == volume
        assert calcular(c, "2026-10", K_OUT, b, {"faixa": "progressiva"}).total == progressiva

    def test_lote_anulado_depois_da_emissao_so_vale_a_partir_de_conhecido_em(self, contratos, sint):
        self.base_n(sint, 2)
        for i in range(3):
            sint.ev(f"x{i}", DELTA, "entrada", "2026-10-07", processado="2026-10-07 10:31", origem="carga_rh")
        sem = sint.base()
        anul = AnulacaoLote(anulacao_id="A1", lotes=["carga_rh:Delta Benefícios:2026-10-07"], motivo="carga duplicada",
                            solicitado_por="ana", aprovado_por="bruno", conhecido_em=dt("2026-10-09 16:05"))
        com = sem.com_anulacoes([anul])
        c = contratos["Delta Benefícios"]
        antes_sem, antes_com = (calcular(c, "2026-10", dt("2026-10-08"), x) for x in (sem, com))
        assert antes_com.total == antes_sem.total == D("50.00")
        assert antes_com.hash_resultado == antes_sem.hash_resultado     # passado não muda
        assert calcular(c, "2026-10", K_OUT, com).total == D("20.00")    # a partir de conhecido_em, fora

    def test_anulacao_exige_dois_nomes(self):
        with pytest.raises(ValueError, match="aprovador"):
            AnulacaoLote(anulacao_id="A1", lotes=["x"], motivo="m", solicitado_por="ana", aprovado_por="Ana",
                         conhecido_em=datetime(2026, 10, 9))


# ---------------- Estrela (cl. 5.1 a 5.3) ----------------
class TestEstrela:
    def test_abaixo_do_minimo_cobra_500(self, contratos, sint):
        for i in range(10):
            sint.ev(f"p{i}", ESTRELA[i % 2], "entrada", "2026-09-01")
        r = calcular(contratos["Estrela Indústria"], "2026-10", K_OUT, sint.base())
        assert r.linha().quantidade == 500 and r.total == D("4750.00")

    def test_matriz_e_filial_numa_nota_so_contra_a_matriz(self, contratos, sint):
        for i in range(600):
            sint.ev(f"p{i}", ESTRELA[i % 2], "entrada", "2026-09-01")
        r = calcular(contratos["Estrela Indústria"], "2026-10", K_OUT, sint.base())
        assert [l.cnpj_tomador for l in r.linhas] == [ESTRELA[0]] and r.total == D("5700.00")

    def test_saida_retroativa_vira_ajuste(self, contratos, sint):
        for i in range(600):
            sint.ev(f"p{i}", ESTRELA[i % 2], "entrada", "2026-09-01")
        b = sint.ev("p7", ESTRELA[1], "saida", "2026-10-20", processado="2026-11-05 10:00").base()
        c = contratos["Estrela Indústria"]
        emissao, hoje = calcular(c, "2026-10", dt("2026-11-01"), b), calcular(c, "2026-10", dt("2026-11-06"), b)
        assert emissao.total == D("5700.00")             # na emissão ninguém sabia da saída
        aj = diferenca(emissao, hoje)
        assert aj["total"] == D("-9.50")                 # crédito no ciclo seguinte, não reemissão


# ---------------- Faro (cl. 4.1 e 4.2) ----------------
class TestFaro:
    def test_fevereiro_com_divisor_30(self, contratos, sint):
        b = sint.ev("p1", FARO, "entrada", "2026-01-01").base()
        c = contratos["Faro Serviços"]
        assert calcular(c, "2026-02", K_OUT, b).total == D("11.00")
        assert calcular(c, "2026-02", K_OUT, b, {"divisor": "30"}).total == D("10.27")

    def test_entrada_e_saida_no_mesmo_dia(self, contratos, sint):
        b = sint.ev("p1", FARO, "entrada", "2026-10-15").ev("p1", FARO, "saida", "2026-10-15", processado="2026-10-15 18:00").base()
        c = contratos["Faro Serviços"]
        assert calcular(c, "2026-10", K_OUT, b).linha().quantidade == 1          # 1 vida-dia
        assert calcular(c, "2026-10", K_OUT, b, {"saida": "exclusiva"}).total == 0

    def test_arredondamento_no_total(self, contratos, sint):
        for i in range(3):
            sint.ev(f"p{i}", FARO, "entrada", "2026-10-31")
        b = sint.base()
        c = contratos["Faro Serviços"]
        assert calcular(c, "2026-10", K_OUT, b).total == D("1.06")                       # 33/31
        assert calcular(c, "2026-10", K_OUT, b, {"arredondamento": "por_vida"}).total == D("1.05")
