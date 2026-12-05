"""D2: ajustes com aprovação humana e idempotência; compensação da Bravo sem dupla devolução
(refinamento v2, 1.3, 3.6, 3.7 e 6.1). Validação: scripts/07 (Bravo setembro −2.445, não −4.935)."""
import sqlite3
from datetime import date, datetime
from decimal import Decimal as D

import pytest

from billing.ajustes import ConflitoIdempotencia, ServicoAjustes
from billing.base import Evento, Pessoa
from billing.base.repositorio import EXTRACAO
from billing.core import compensacao_bravo
from billing.fechamento import Repositorio, ServicoFechamento
from billing.rastreio import Rastreador
from conftest import AURORA, DELTA, escopo_total, nota_futura

EMIS = datetime(2026, 11, 2)


@pytest.fixture
def repo(tmp_path):
    return Repositorio(tmp_path / "aj.sqlite")


@pytest.fixture
def relogio():
    it = iter(datetime(2026, 12, 2, 9, 0, s) for s in range(60))
    return lambda: next(it)


@pytest.fixture
def fech(repo, contratos, relogio):
    return ServicoFechamento(repo, list(contratos.values()), relogio=relogio)


@pytest.fixture
def aj(repo, contratos, fech, relogio, notas):
    futuras = [nota_futura("NF-09999", "Aurora Logística", AURORA, "2026-12"),
               nota_futura("NF-10000", "Aurora Logística", AURORA, "2026-12")]
    return ServicoAjustes(repo, contratos, fech, notas=notas + futuras, relogio=relogio)


def _linha(conc, nota_id):
    return next(l for l in conc.linhas if l.nota.nota_id == nota_id)


@pytest.fixture(scope="module")
def bravo_set(contratos, base_real):
    return compensacao_bravo(contratos["Bravo Tecnologia"], "2026-09", base_real, cobrado=499,
                             emissao_em=datetime(2026, 8, 27), efetivo_em=datetime(2026, 10, 27))


# ---------------- proposta a partir da conciliação ----------------
def test_componente_objetivo_vira_ajuste_definitivo_com_evidencias(aj, conciliacao_real):
    l = _linha(conciliacao_real, "NF-01201")                      # Delta agosto, D_retro +2.061 objetivo
    a = aj.propor_da_conciliacao(l, "D_retro", "operacao")
    assert (a.contrato_id, a.competencia_origem, a.componente, a.valor) == ("CT-DELTA", "2026-08", "retro", D("2061.00"))
    assert a.status == "proposto" and a.definitivo and a.hipoteses == {}
    assert l.ref_componente("D_retro") in a.evidencias["refs"] and "nota:NF-01201" in a.evidencias["refs"]
    assert a.ref == f"ajuste:{a.id}"


def test_componente_que_depende_de_hipotese_carrega_as_hipoteses(aj, conciliacao_real):
    l = _linha(conciliacao_real, "NF-01313")                      # Delta outubro, D_metodo +210 mexe com 'saida'
    a = aj.propor_da_conciliacao(l, "D_metodo", "operacao")
    assert a.componente == "metodo" and not a.definitivo and a.hipoteses["saida"] == "inclusiva"
    assert a.evidencias["hipoteses_que_mexem"] == ["saida"] and a.evidencias["objetivo"] is False


def test_propor_de_novo_devolve_o_mesmo_ajuste(aj, conciliacao_real):
    l = _linha(conciliacao_real, "NF-01201")
    a = aj.propor_da_conciliacao(l, "D_retro", "operacao")
    b = aj.propor_da_conciliacao(l, "D_retro", "outra-pessoa")
    assert a.id == b.id and len(aj.listar("CT-DELTA", "2026-08")) == 1


def test_mesma_chave_com_outro_valor_e_conflito(aj):
    aj._propor("CT-AURORA", "2026-09", "janela", "teste", D("15"), "ana", {"refs": []}, chave_motivo="k")
    with pytest.raises(ConflitoIdempotencia):
        aj._propor("CT-AURORA", "2026-09", "janela", "teste", D("16"), "ana", {"refs": []}, chave_motivo="k")


def test_valor_zero_nao_vira_ajuste(aj):
    with pytest.raises(ValueError):
        aj._propor("CT-AURORA", "2026-09", "janela", "nada", D("0"), "ana", {"refs": []})


# ---------------- aprovação humana ----------------
def test_quem_propoe_nao_aprova(aj, repo):
    a = aj._propor("CT-AURORA", "2026-09", "janela", "teste", D("15"), "ana", {"refs": []})
    with pytest.raises(PermissionError):
        aj.aprovar(a.id, " ANA ", {})
    with pytest.raises(sqlite3.IntegrityError):                   # o banco também recusa
        with repo.transacao() as con:
            con.execute("INSERT INTO aprovacao VALUES ('x','decidir_ajuste',?, 'ana','ana','2026-12-02','aprovado',NULL)",
                        (a.ref,))


def test_aprovacao_exige_assinar_exatamente_as_hipoteses(aj, conciliacao_real):
    a = aj.propor_da_conciliacao(_linha(conciliacao_real, "NF-01313"), "D_metodo", "operacao")
    with pytest.raises(ValueError):
        aj.aprovar(a.id, "financeiro", {})
    ok = aj.aprovar(a.id, "financeiro", a.hipoteses)
    assert ok.status == "aprovado"


def test_so_ajuste_aprovado_entra_em_nota_e_aplicar_e_idempotente(aj):
    a = aj._propor("CT-AURORA", "2026-09", "janela", "teste", D("15"), "ana", {"refs": []})
    with pytest.raises(PermissionError):
        aj.aplicar(a.id, "NF-09999", "2026-12")
    aj.aprovar(a.id, "bia", {})
    with pytest.raises(ValueError):
        aj.aplicar(a.id, "NF-09999", "2026-09")                   # não entra na própria competência
    x = aj.aplicar(a.id, "NF-09999", "2026-12")
    assert (x.status, x.nota_destino, x.competencia_destino) == ("aplicado", "NF-09999", "2026-12")
    assert aj.aplicar(a.id, "NF-09999", "2026-12").aplicado_em == x.aplicado_em
    with pytest.raises(ConflitoIdempotencia):
        aj.aplicar(a.id, "NF-10000", "2026-12")


def test_rejeitado_e_terminal_e_sai_do_saldo(aj):
    a = aj._propor("CT-AURORA", "2026-09", "janela", "teste", D("15"), "ana", {"refs": []})
    r = aj.rejeitar(a.id, "bia", "evento de RH contestado")
    assert r.status == "rejeitado" and aj.saldo("CT-AURORA", "2026-09") == 0
    with pytest.raises(ValueError):
        aj.aprovar(a.id, "caio", {})


def test_banco_nao_deixa_mudar_valor_nem_apagar_nem_mexer_no_aplicado(aj, repo):
    a = aj._propor("CT-AURORA", "2026-09", "janela", "teste", D("15"), "ana", {"refs": []})
    for sql in ("UPDATE ajuste SET valor='99' WHERE id=?", "DELETE FROM ajuste WHERE id=?"):
        with pytest.raises(sqlite3.IntegrityError):
            with repo.transacao() as con:
                con.execute(sql, (a.id,))
    aj.aprovar(a.id, "bia", {})
    aj.aplicar(a.id, "NF-09999", "2026-12")
    with pytest.raises(sqlite3.IntegrityError):
        with repo.transacao() as con:
            con.execute("UPDATE ajuste SET nota_destino='NF-0' WHERE id=?", (a.id,))


# ---------------- Bravo ----------------
def test_bravo_setembro_vira_duas_parcelas_que_somam_menos_2445(aj, bravo_set):
    out = aj.propor_bravo(bravo_set, "NF-01187", "operacao")
    por = {a.componente: a for a in out}
    assert por["exec"].valor == D("-2490.00") and por["4.4"].valor == D("45.00")
    assert aj.saldo("CT-BRAVO", "2026-09") == D("-2445.00") == (bravo_set.efetivo - bravo_set.cobrado) * bravo_set.preco
    assert aj.saldo("CT-BRAVO", "2026-09") != D("-4935.00")
    assert "criterio_efetivo" in por["4.4"].hipoteses and "criterio_efetivo" not in por["exec"].hipoteses


def test_bravo_repetido_nao_devolve_de_novo(aj, bravo_set):
    a = aj.propor_bravo(bravo_set, "NF-01187", "operacao")
    b = aj.propor_bravo(bravo_set, "NF-01187", "outra-pessoa")
    assert [x.id for x in a] == [x.id for x in b] and aj.saldo("CT-BRAVO", "2026-09") == D("-2445.00")


def test_bravo_nao_aceita_o_erro_pela_conciliacao_nem_retroativo_separado(aj, bravo_set, conciliacao_real):
    aj.propor_bravo(bravo_set, "NF-01187", "operacao")
    l = _linha(conciliacao_real, "NF-01187")
    for comp in ("E_exec", "D_retro", "D_janela"):                 # E_exec −2.505 é o mesmo erro da correção −2.490
        with pytest.raises(ValueError):
            aj.propor_da_conciliacao(l, comp, "operacao")
    with pytest.raises(ValueError):
        aj._propor("CT-BRAVO", "2026-09", "4.4", "segunda 4.4 contra o cobrado", D("-2445"), "x", {"refs": []},
                  chave_motivo="contra_cobrado")
    assert aj.saldo("CT-BRAVO", "2026-09") == D("-2445.00")


def test_compensacao_44_nao_existe_fora_do_pre_pago(aj):
    with pytest.raises(ValueError):
        aj._propor("CT-AURORA", "2026-09", "4.4", "x", D("10"), "ana", {"refs": []})


# ---------------- retroativo sobre fechamento congelado ----------------
def _fechar_delta(fech, base):
    f = fech.propor("CT-DELTA", 1, "2026-10", EMIS, base, "ana")
    return fech.aprovar(f.id, "bia", f.params_hipotese_assinados)


def test_retroativo_sobre_fechamento_aprovado_bate_com_d_retro_da_conciliacao(aj, fech, base_real, conciliacao_real):
    f = _fechar_delta(fech, base_real)
    a = aj.propor_retroativo(f.id, EXTRACAO, base_real, "operacao")
    d_retro = _linha(conciliacao_real, "NF-01313").componentes["D_retro"].valor
    assert f.total == D("49130.00") and a.valor == d_retro == D("-3635.00")
    assert a.fechamento_origem == f.id and f.ref in a.evidencias["refs"]
    assert a.hipoteses == f.params_hipotese_assinados and not a.definitivo


def test_retroativo_repetido_com_o_mesmo_conhecimento_e_o_mesmo_ajuste(aj, fech, base_real):
    f = _fechar_delta(fech, base_real)
    a = aj.propor_retroativo(f.id, EXTRACAO, base_real, "operacao")
    b = aj.propor_retroativo(f.id, EXTRACAO, base_real, "operacao")
    assert a.id == b.id and len(aj.listar("CT-DELTA", "2026-10")) == 1


def test_conhecimento_novo_propoe_so_a_diferenca(aj, fech, base_real):
    f = _fechar_delta(fech, base_real)
    a = aj.propor_retroativo(f.id, EXTRACAO, base_real, "operacao")
    quando = datetime(2026, 11, 20, 10)
    ev = [Evento(20_000_000 + i, f"PY{i}", DELTA, "entrada", "Base", quando, date(2026, 10, 5), "carga_rh",
                 f"carga_rh:teste:{quando.date()}") for i in range(3)]
    base2 = base_real.com_eventos(ev)
    for i in range(3):
        base2.pessoas[f"PY{i}"] = Pessoa(f"PY{i}", "titular", None)
    b = aj.propor_retroativo(f.id, datetime(2026, 11, 25), base2, "operacao")
    assert b.id != a.id and b.valor > 0
    total_novo = D(b.evidencias["total_novo"])
    assert f.total + a.valor + b.valor == total_novo                # nada é contado duas vezes


def test_retroativo_da_conciliacao_e_do_fechamento_nao_se_somam(aj, fech, base_real, conciliacao_real):
    f = _fechar_delta(fech, base_real)
    aj.propor_da_conciliacao(_linha(conciliacao_real, "NF-01313"), "D_retro", "operacao")
    assert aj.propor_retroativo(f.id, EXTRACAO, base_real, "operacao") is None
    assert aj.saldo("CT-DELTA", "2026-10") == D("-3635.00")


def test_retroativo_so_sobre_fechamento_aprovado_e_conhecimento_posterior(aj, fech, base_real):
    f = fech.propor("CT-DELTA", 1, "2026-10", EMIS, base_real, "ana")
    with pytest.raises(ValueError):
        aj.propor_retroativo(f.id, EXTRACAO, base_real, "operacao")
    f = fech.aprovar(f.id, "bia", f.params_hipotese_assinados)
    with pytest.raises(ValueError):
        aj.propor_retroativo(f.id, datetime(2026, 11, 1), base_real, "operacao")


# ---------------- rastreio ----------------
def test_ajuste_e_navegavel_no_rastreador(aj, contratos, base_real, notas, bravo_set):
    a, b = aj.propor_bravo(bravo_set, "NF-01187", "operacao")
    aj.aprovar(a.id, "financeiro", a.hipoteses)
    rast = Rastreador(contratos, base_real, notas).visao(escopo_total(contratos))
    assert aj.registrar_no_rastreador(rast) == 2
    r = rast.resolver(a.ref)
    assert r["tipo"] == "ajuste" and r["valor"] == "-2490.00" and "nota:NF-01187" in r["links"]
    assert r["decisao"]["aprovado_por"] == "financeiro" and r["decisao"]["solicitado_por"] == "operacao"
    assert rast.resolver(r["links"][0])["tipo"] == "nota"
