"""D2: fechamentos congelados, versionados e reproduzíveis (refinamento v2, 5, 6.1 e 9.2)."""
import json
import sqlite3
from datetime import date, datetime
from decimal import Decimal as D

import pytest

from billing.base import AnulacaoLote, Evento
from billing.core import calcular
from billing.core.motor import Calculo
from billing.fechamento import CompetenciaFechada, FechamentoImutavel, Repositorio, ServicoFechamento
from conftest import AURORA, DELTA

EMIS_DELTA_OUT = datetime(2026, 11, 2)
EMIS_AURORA_OUT = datetime(2026, 11, 2)


@pytest.fixture
def serv(tmp_path, contratos):
    relogio = iter(datetime(2026, 12, 1, 9, m) for m in range(60))
    return ServicoFechamento(Repositorio(tmp_path / "f.sqlite"), list(contratos.values()), relogio=lambda: next(relogio))


def _tarde(base, cnpj, n=3, quando=datetime(2026, 11, 20, 10)):
    """Eventos que chegam depois do fechamento (retroativos para outubro)."""
    lote = f"carga_rh:teste:{quando.date()}"
    ev = [Evento(10_000_000 + i, f"PX{i}", cnpj, "entrada", "Base", quando, date(2026, 10, 5), "carga_rh", lote)
          for i in range(n)]
    from billing.base import Pessoa
    base2 = base.com_eventos(ev)
    for i in range(n):
        base2.pessoas[f"PX{i}"] = Pessoa(f"PX{i}", "titular", None)
    return base2


def test_proposta_congela_os_tres_hashes(serv, contratos, base_real):
    f = serv.propor("CT-AURORA", 1, "2026-10", EMIS_AURORA_OUT, base_real, "ana")
    calc = calcular(contratos["Aurora Logística"], "2026-10", EMIS_AURORA_OUT, base_real)
    assert f.status == "proposto" and f.versao == 1 and f.id == "FCH-CT-AURORA-2026-10-v1"
    assert (f.hash_resultado, f.hash_memoria, f.total) == (calc.hash_resultado, calc.hash_memoria, D("6232.50"))
    assert f.params_hipotese_assinados == {"corte": "dia26", "saida": "inclusiva"} and not f.definitivo


def test_propor_de_novo_com_a_mesma_entrada_e_idempotente(serv, base_real):
    a = serv.propor("CT-AURORA", 1, "2026-10", EMIS_AURORA_OUT, base_real, "ana")
    b = serv.propor("CT-AURORA", 1, "2026-10", EMIS_AURORA_OUT, base_real, "ana")
    assert a.id == b.id and len(serv.historico("CT-AURORA", "2026-10")) == 1


def test_calculo_congelado_volta_inteiro_do_banco(serv, base_real):
    f = serv.propor("CT-CEDRO", 1, "2026-10", datetime(2026, 11, 2), base_real, "ana")
    c = serv.calculo(f.id)
    assert isinstance(c, Calculo) and c.hash_memoria == f.hash_memoria and c.hash_resultado == f.hash_resultado
    assert sum(len(l.fundamentos) for l in c.linhas) > 0


# ---------------- reprodutibilidade ----------------
def test_reproduz_com_a_mesma_base(serv, base_real):
    f = serv.propor("CT-DELTA", 1, "2026-10", EMIS_DELTA_OUT, base_real, "ana")
    assert serv.reproduzir(f.id, base_real).ok


def test_eventos_que_chegam_depois_nao_mudam_o_fechamento(serv, contratos, base_real):
    f = serv.propor("CT-AURORA", 1, "2026-10", EMIS_AURORA_OUT, base_real, "ana")
    serv.aprovar(f.id, "bruno", f.params_hipotese_assinados)
    nova = _tarde(base_real, AURORA)
    r = serv.reproduzir(f.id, nova)
    assert r.ok and r.diferenca_total == 0
    hoje = calcular(contratos["Aurora Logística"], "2026-10", datetime(2026, 11, 21), nova)
    assert hoje.total == f.total + 3 * D("7.50")          # o retroativo existe, mas vai para ajuste


def test_anulacao_conhecida_depois_nao_muda_o_fechamento(serv, contratos, base_real):
    f = serv.propor("CT-DELTA", 1, "2026-10", EMIS_DELTA_OUT, base_real, "ana")
    lote = max((r.eventos, l) for l, r in base_real.lotes().items()
               if r.cliente == "Delta Benefícios" and r.ultimo_processamento < EMIS_DELTA_OUT
               and l not in base_real.lotes_anulados(EMIS_DELTA_OUT))[1]
    extra = AnulacaoLote(anulacao_id="ANL-TESTE", lotes=[lote], motivo="teste", solicitado_por="suporte",
                         aprovado_por="operacao", conhecido_em=datetime(2026, 11, 10))
    nova = base_real.com_anulacoes(base_real.anulacoes + [extra])
    assert serv.reproduzir(f.id, nova).ok
    assert calcular(contratos["Delta Benefícios"], "2026-10", datetime(2026, 11, 11), nova).total != f.total


def test_fechamento_da_emissao_fica_no_valor_da_emissao_mesmo_com_retroativo_da_delta(serv, base_real):
    f = serv.propor("CT-DELTA", 1, "2026-10", EMIS_DELTA_OUT, base_real, "ana")
    assert f.total == D("49130.00")                    # R_emis do script 06; R_hoje é 45.495
    assert serv.reproduzir(f.id, base_real).ok


def test_base_adulterada_antes_de_K_e_detectada(serv, base_real):
    f = serv.propor("CT-AURORA", 1, "2026-10", EMIS_AURORA_OUT, base_real, "ana")
    from billing.base import BaseVidas
    alvo = next(e for e in base_real.eventos if e.cnpj == AURORA and e.processado_em < datetime(2026, 10, 1))
    adult = BaseVidas([e for e in base_real.eventos if e is not alvo], base_real.pessoas, base_real.cliente_do_cnpj,
                      base_real.anulacoes, base_real.reversoes)
    r = serv.reproduzir(f.id, adult)
    assert not r.ok and r.hash_entrada[0] != r.hash_entrada[1]


# ---------------- versões e estados ----------------
def test_nova_versao_antes_da_aprovacao_substitui_a_anterior(serv, base_real):
    v1 = serv.propor("CT-AURORA", 1, "2026-10", datetime(2026, 10, 26, 9), base_real, "ana")
    with pytest.raises(ValueError, match="motivo"):
        serv.propor("CT-AURORA", 1, "2026-10", EMIS_AURORA_OUT, base_real, "ana")
    v2 = serv.propor("CT-AURORA", 1, "2026-10", EMIS_AURORA_OUT, base_real, "ana", motivo="saídas informadas até a emissão")
    h = serv.historico("CT-AURORA", "2026-10")
    assert [x.status for x in h] == ["substituido", "proposto"] and v2.substitui == v1.id and v2.versao == 2
    assert serv.reproduzir(v1.id, base_real).ok              # a versão substituída continua reproduzível
    assert serv.vigente("CT-AURORA", "2026-10").id == v2.id


def test_aprovacao_exige_outra_pessoa_e_assinatura_das_hipoteses(serv, base_real):
    f = serv.propor("CT-BRAVO", 1, "2026-11", datetime(2026, 10, 27), base_real, "ana")
    with pytest.raises(PermissionError):
        serv.aprovar(f.id, "ANA ", f.params_hipotese_assinados)
    with pytest.raises(ValueError, match="assinadas"):
        serv.aprovar(f.id, "bruno", {"corte": "dia26"})
    a = serv.aprovar(f.id, "bruno", f.params_hipotese_assinados)
    assert a.status == "aprovado" and a.aprovado_por == "bruno" and a.congelado_em
    apr = serv.repo.um("SELECT * FROM aprovacao WHERE entidade_ref=?", a.ref)
    assert (apr["solicitado_por"], apr["aprovado_por"], apr["decisao"]) == ("ana", "bruno", "aprovado")


def test_depois_de_aprovado_nao_volta_e_nao_ganha_versao(serv, base_real):
    f = serv.propor("CT-BRAVO", 1, "2026-11", datetime(2026, 10, 27), base_real, "ana")
    serv.aprovar(f.id, "bruno", f.params_hipotese_assinados)
    with pytest.raises(CompetenciaFechada):
        serv.propor("CT-BRAVO", 1, "2026-11", datetime(2026, 11, 13), base_real, "ana", motivo="retroativo")
    with pytest.raises(FechamentoImutavel):
        serv.aprovar(f.id, "carla", f.params_hipotese_assinados)


def test_hipotese_trocada_vira_outra_entrada_e_fica_assinada(serv, base_real):
    a = serv.propor("CT-DELTA", 1, "2026-10", EMIS_DELTA_OUT, base_real, "ana")
    b = serv.propor("CT-DELTA", 1, "2026-10", EMIS_DELTA_OUT, base_real, "ana", hipoteses={"faixa": "progressiva"},
                    motivo="operação escolheu a leitura progressiva")
    assert a.hash_entrada != b.hash_entrada and b.params_hipotese_assinados["faixa"] == "progressiva"
    assert serv.reproduzir(b.id, base_real).ok


# ---------------- imutabilidade no banco ----------------
def test_banco_barra_edicao_e_exclusao(serv, base_real):
    f = serv.propor("CT-AURORA", 1, "2026-10", EMIS_AURORA_OUT, base_real, "ana")
    serv.aprovar(f.id, "bruno", f.params_hipotese_assinados)
    con = serv.repo.con
    for sql in ["UPDATE fechamento SET total='0' WHERE id=?", "DELETE FROM fechamento WHERE id=?",
                "UPDATE fechamento_linha SET valor='0' WHERE fechamento_id=?",
                "DELETE FROM memoria_linha WHERE fechamento_id=?"]:
        with pytest.raises(sqlite3.DatabaseError):
            con.execute(sql, (f.id,))
    with pytest.raises(sqlite3.IntegrityError):
        con.execute("INSERT INTO aprovacao VALUES ('x','a','r','ana','Ana','t','aprovado',NULL)")


# ---------------- memória para o agente ----------------
def test_memoria_opaca_nao_tem_pessoa_e_fecha_a_quantidade(serv, base_real):
    f = serv.propor("CT-AURORA", 1, "2026-10", EMIS_AURORA_OUT, base_real, "ana")
    m = serv.memoria_opaca(f.id)
    assert m and all(x["ref_opaca"].startswith("opaca:") and "pessoa_id" not in x for x in m)
    assert not any(pid in json.dumps(m) for pid in list(base_real.pessoas)[:3000])
    qtd = {r["linha_id"]: D(r["quantidade"]) for r in serv.repo.todos(
        "SELECT linha_id, quantidade FROM fechamento_linha WHERE fechamento_id=?", f.id)}
    for lid, q in qtd.items():
        assert sum(D(x["quantidade"]) for x in m if x["linha_id"] == lid) == q
