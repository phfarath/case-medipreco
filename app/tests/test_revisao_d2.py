"""Revisão do D2 feita pelo PH (05/12/2026): um bloco de testes por ponto.
O ponto 3 (identidade vem do contexto autenticado) é da API e está em test_api.py."""
import inspect
import json
import sqlite3
import threading
from datetime import date, datetime
from decimal import Decimal as D

import pytest

from billing import config
from billing.acesso import Escopo, organizacoes
from billing.ajustes import ConflitoIdempotencia, NotaInvalida, ServicoAjustes
from billing.base import Evento, Pessoa
from billing.base.repositorio import EXTRACAO
from billing.core import compensacao_bravo
from billing.core.bravo import CompensacaoBravo
from billing.core.motor import calcular
from billing.core.selo import SeloInvalido
from billing.fechamento import Repositorio, ServicoFechamento
from billing.rastreio import AcessoNegado, Rastreador, RefDesconhecida
from billing.saida_agente import VazamentoNaSaida
from conftest import AURORA, BRAVO, DELTA, escopo_total, nota_futura

EMIS = datetime(2026, 11, 2)


def _linha(conc, nota_id):
    return next(l for l in conc.linhas if l.nota.nota_id == nota_id)


@pytest.fixture
def relogio():
    it = iter(datetime(2026, 12, 2, 9, m, s) for m in range(60) for s in range(60))
    return lambda: next(it)


@pytest.fixture
def repo(tmp_path):
    return Repositorio(tmp_path / "rev.sqlite")


@pytest.fixture
def fech(repo, contratos, relogio):
    return ServicoFechamento(repo, list(contratos.values()), relogio=relogio)


@pytest.fixture
def aj(repo, contratos, fech, notas, relogio):
    futuras = [nota_futura("NF-AUR-12", "Aurora Logística", AURORA, "2026-12"),
               nota_futura("NF-AUR-12-BRAVO", "Aurora Logística", BRAVO, "2026-12"),     # tomador errado
               nota_futura("NF-BRAVO-12", "Bravo Tecnologia", BRAVO, "2026-12")]
    return ServicoAjustes(repo, contratos, fech, notas=notas + futuras, relogio=relogio)


@pytest.fixture(scope="module")
def bravo_set(contratos, base_real):
    return compensacao_bravo(contratos["Bravo Tecnologia"], "2026-09", base_real, cobrado=499,
                             emissao_em=datetime(2026, 8, 27), efetivo_em=datetime(2026, 10, 27))


def _aprovado_aurora(aj, conciliacao_real):
    """Um ajuste da Aurora aprovado, vindo da conciliação (Aurora outubro, D_janela)."""
    l = next(x for x in conciliacao_real.linhas if x.nota.cliente == "Aurora Logística"
             and any(c.valor != 0 for c in x.componentes.values()))
    nome = next(k for k, c in l.componentes.items() if c.valor != 0)
    a = aj.propor_da_conciliacao(l, nome, "operacao")
    return aj.aprovar(a.id, "financeiro", a.hipoteses)


# ======================= 1. valores só pelo Billing Core =======================
def test_1_nenhum_metodo_publico_recebe_valor(aj):
    publicos = [m for n, m in inspect.getmembers(aj, inspect.ismethod) if not n.startswith("_")]
    assert publicos
    for m in publicos:
        assert "valor" not in inspect.signature(m).parameters, m.__name__


def test_1_linha_conciliada_alterada_depois_do_core_nao_vira_ajuste(aj, conciliacao_real):
    l = _linha(conciliacao_real, "NF-01201")
    falsa = l.model_copy(deep=True)
    falsa.componentes["D_retro"].valor = D("999999.00")
    with pytest.raises(SeloInvalido):
        aj.propor_da_conciliacao(falsa, "D_retro", "operacao")
    sem_selo = l.model_copy(update={"selo": ""})
    with pytest.raises(SeloInvalido):
        aj.propor_da_conciliacao(sem_selo, "D_retro", "operacao")
    assert aj.listar() == []


def test_1_compensacao_bravo_montada_a_mao_ou_alterada_e_recusada(aj, bravo_set):
    mao = CompensacaoBravo(**bravo_set.model_dump(exclude={"selo", "compensacao_44", "correcao_erro"}))
    with pytest.raises(SeloInvalido):
        aj.propor_bravo(mao, "NF-01187", "operacao")
    alterada = bravo_set.model_copy(update={"efetivo": D("100")})
    with pytest.raises(SeloInvalido):
        aj.propor_bravo(alterada, "NF-01187", "operacao")
    assert aj.listar() == []


def test_1_compensacao_bravo_confere_a_nota_de_origem(aj, contratos, base_real, bravo_set):
    with pytest.raises(NotaInvalida):                       # nota de outro cliente
        aj.propor_bravo(bravo_set, "NF-AUR-12", "operacao")
    with pytest.raises(NotaInvalida):                       # nota que não existe
        aj.propor_bravo(bravo_set, "NF-00000", "operacao")
    errada = compensacao_bravo(contratos["Bravo Tecnologia"], "2026-09", base_real, cobrado=400,
                               emissao_em=datetime(2026, 8, 27), efetivo_em=datetime(2026, 10, 27))
    with pytest.raises(NotaInvalida, match="cobrou 499"):   # quantidade cobrada diferente da nota
        aj.propor_bravo(errada, "NF-01187", "operacao")
    assert len(aj.propor_bravo(bravo_set, "NF-01187", "operacao")) == 2


# ======================= 2. autorização por organização =======================
@pytest.fixture(scope="module")
def rast_base(contratos, base_real, notas):
    r = Rastreador(contratos, base_real, notas)
    r.calc_bravo = calcular(contratos["Bravo Tecnologia"], "2026-10", EXTRACAO, base_real)
    r.calc_aurora = calcular(contratos["Aurora Logística"], "2026-10", EXTRACAO, base_real)
    r.registrar(r.calc_bravo)
    r.registrar(r.calc_aurora)
    r.registrar_objeto("ajuste:AJ-TESTE-BRAVO", {"valor": "1.00", "links": []}, cliente="Bravo Tecnologia")
    return r


def _aurora(sessao=""):
    return Escopo("rh-aurora", frozenset({"ORG-AURORA"}), sessao=sessao)


def _refs_da_bravo(r, base_real):
    ev = next(e for e in base_real.eventos if e.cnpj == BRAVO)
    lote = next(k for k, l in base_real.lotes().items() if l.cliente == "Bravo Tecnologia")
    return ["contrato:CT-BRAVO@v1", "parametro:CT-BRAVO@v1/criterio_efetivo", r.calc_bravo.ref,
            r.calc_bravo.ref_linha("L1"), f"pessoa:{ev.pessoa_id}", f"evento:{ev.evento_id}", f"lote:{lote}",
            "nota:NF-01187", "ajuste:AJ-TESTE-BRAVO"]


def test_2_cliente_nao_le_nada_de_outra_organizacao(rast_base, base_real):
    v = rast_base.visao(_aurora())
    for ref in _refs_da_bravo(rast_base, base_real):
        with pytest.raises(AcessoNegado):
            v.resolver(ref)
    assert v.resolver("contrato:CT-AURORA@v1")["cliente"] == "Aurora Logística"
    assert v.resolver(rast_base.calc_aurora.ref_linha("L1"))["tipo"] == "linha"


def test_2_negado_e_inexistente_parecem_iguais_para_quem_pergunta(rast_base):
    v = rast_base.visao(_aurora())
    with pytest.raises(RefDesconhecida):
        v.resolver("nota:NF-01187")                          # existe, mas é da Bravo
    with pytest.raises(RefDesconhecida):
        v.resolver("nota:NF-99999")                          # não existe


def test_2_escopo_vazio_nao_le_nada_nem_da_propria_medipreco(rast_base, base_real):
    v = rast_base.visao(Escopo("ninguem", frozenset()))
    for ref in _refs_da_bravo(rast_base, base_real) + ["contrato:CT-AURORA@v1"]:
        with pytest.raises(AcessoNegado):
            v.resolver(ref)


def test_2_pessoa_so_mostra_eventos_do_escopo(rast_base, contratos, base_real):
    ev = next(e for e in base_real.eventos if e.cnpj == AURORA)
    total = rast_base.visao(escopo_total(contratos)).resolver(f"pessoa:{ev.pessoa_id}")
    so_aurora = rast_base.visao(_aurora()).resolver(f"pessoa:{ev.pessoa_id}")
    assert so_aurora["eventos"] and all(e["cnpj"] == AURORA for e in so_aurora["eventos"])
    assert len(so_aurora["eventos"]) <= len(total["eventos"])


def test_2_objeto_registrado_precisa_de_dono(rast_base):
    with pytest.raises(ValueError):
        rast_base.registrar_objeto("ajuste:SEM-DONO", {"links": []})


def test_2_referencia_opaca_vale_so_no_escopo_e_na_sessao_que_a_criou(rast_base, contratos, base_real):
    ev = next(e for e in base_real.eventos if e.cnpj == BRAVO)
    ref = f"pessoa:{ev.pessoa_id}"
    interno = rast_base.visao(escopo_total(contratos, sessao="conversa-1"))
    op = interno.opaca(ref)
    assert interno.resolver(op)["tipo"] == "pessoa"
    with pytest.raises(RefDesconhecida):                     # outra organização
        rast_base.visao(_aurora("conversa-1")).resolver(op)
    with pytest.raises(RefDesconhecida):                     # mesma equipe, outra conversa
        rast_base.visao(escopo_total(contratos, sessao="conversa-2")).resolver(op)
    assert rast_base.visao(escopo_total(contratos, sessao="conversa-2")).opaca(ref) != op


def test_2_bravo_le_o_proprio_ajuste_e_a_propria_nota(rast_base):
    v = rast_base.visao(Escopo("rh-bravo", frozenset({"ORG-BRAVO"})))
    assert v.resolver("ajuste:AJ-TESTE-BRAVO")["valor"] == "1.00"
    assert v.resolver("nota:NF-01187")["quantidade"] == 499


# ======================= 4. nota de destino validada =======================
def test_4_nota_de_destino_inexistente_ou_de_outro_cliente(aj, conciliacao_real):
    a = _aprovado_aurora(aj, conciliacao_real)
    with pytest.raises(NotaInvalida):
        aj.aplicar(a.id, "NF-NAO-EXISTE")
    with pytest.raises(NotaInvalida):
        aj.aplicar(a.id, "NF-BRAVO-12")                      # outro cliente
    with pytest.raises(NotaInvalida):
        aj.aplicar(a.id, "NF-AUR-12-BRAVO")                  # tomador fora dos CNPJs do contrato
    assert aj.obter(a.id).status == "aprovado"


def test_4_competencia_vem_da_nota(aj, conciliacao_real, notas):
    a = _aprovado_aurora(aj, conciliacao_real)
    mesma = next(n["nota_id"] for n in notas if n["cliente"] == "Aurora Logística"
                 and n["competencia"] <= a.competencia_origem)
    with pytest.raises(NotaInvalida):                        # competência não posterior
        aj.aplicar(a.id, mesma)
    with pytest.raises(NotaInvalida):                        # competência informada não bate com a nota
        aj.aplicar(a.id, "NF-AUR-12", "2027-01")
    x = aj.aplicar(a.id, "NF-AUR-12")
    assert (x.status, x.nota_destino, x.competencia_destino) == ("aplicado", "NF-AUR-12", "2026-12")


def test_4_sem_registro_de_notas_nao_aplica(repo, contratos, fech, relogio, conciliacao_real):
    s = ServicoAjustes(repo, contratos, fech, relogio=relogio)
    a = _aprovado_aurora(s, conciliacao_real)
    with pytest.raises(RuntimeError):
        s.aplicar(a.id, "NF-AUR-12")


# ======================= 5. gatilhos de imutabilidade =======================
@pytest.fixture
def aprovado(fech, base_real):
    f = fech.propor("CT-AURORA", 1, "2026-10", EMIS, base_real, "ana")
    return fech.aprovar(f.id, "bia", f.params_hipotese_assinados)


def test_5_insert_de_linha_e_memoria_depois_da_aprovacao(repo, aprovado):
    with pytest.raises(sqlite3.IntegrityError, match="proposto"):
        repo.con.execute("INSERT INTO fechamento_linha VALUES (?,?,?,?,?,?,?,?,?,?)",
                         (aprovado.id, "L99", AURORA, "x", "vidas", "1", "1", "1", "[]", "{}"))
    with pytest.raises(sqlite3.IntegrityError, match="proposto"):
        repo.con.execute("INSERT INTO memoria_linha VALUES (?,?,?,?,?,?,?,?)",
                         (aprovado.id, "L1", "opaca:x", "P1", "x", "1", "vida", "[]"))


def test_5_aprovacao_nao_se_apaga_nem_se_forja(repo, aprovado, fech, base_real):
    with pytest.raises(sqlite3.IntegrityError, match="não se apaga"):
        repo.con.execute("DELETE FROM aprovacao")
    f = fech.propor("CT-DELTA", 1, "2026-10", EMIS, base_real, "ana")
    with pytest.raises(sqlite3.IntegrityError, match="proponente"):      # solicitante diferente do proponente
        repo.con.execute("INSERT INTO aprovacao VALUES (?,?,?,?,?,?,?,?)",
                         ("APR-X", "aprovar_fechamento", f.ref, "outro", "bia", "2026-12-02", "aprovado", None))
    with pytest.raises(sqlite3.IntegrityError, match="proponente"):      # entidade já aprovada
        repo.con.execute("INSERT INTO aprovacao VALUES (?,?,?,?,?,?,?,?)",
                         ("APR-Y", "aprovar_fechamento", aprovado.ref, "ana", "carla", "2026-12-02", "aprovado", None))


def test_5_fechamento_nao_nasce_nem_vira_aprovado_por_fora(repo, fech, base_real):
    f = fech.propor("CT-DELTA", 1, "2026-10", EMIS, base_real, "ana")
    with pytest.raises(sqlite3.IntegrityError, match="registro de aprovação"):
        repo.con.execute("UPDATE fechamento SET status='aprovado', aprovado_por='bia', congelado_em='x' WHERE id=?",
                         (f.id,))
    with pytest.raises(sqlite3.IntegrityError, match="não mudam"):
        repo.con.execute("UPDATE fechamento SET proposto_por='bia' WHERE id=?", (f.id,))
    row = dict(repo.um("SELECT * FROM fechamento WHERE id=?", f.id))
    row.update(id="FCH-FORJADO", versao=99, status="aprovado", aprovado_por="bia", congelado_em="x")
    with pytest.raises(sqlite3.IntegrityError):
        repo.con.execute(f"INSERT INTO fechamento VALUES ({','.join('?' * len(row))})", tuple(row.values()))


def test_5_ajuste_so_anda_pelo_caminho_certo(repo, aj, conciliacao_real):
    l = _linha(conciliacao_real, "NF-01201")
    a = aj.propor_da_conciliacao(l, "D_retro", "operacao")
    for sql in ("UPDATE ajuste SET status='aprovado' WHERE id=?",              # sem registro de aprovação
                "UPDATE ajuste SET status='aplicado', nota_destino='N', aplicado_em='x', competencia_destino='2026-12' "
                "WHERE id=?",                                                  # pulando a aprovação
                "UPDATE ajuste SET nota_destino='N' WHERE id=?",               # nota sem aplicar
                "UPDATE ajuste SET proposto_por='financeiro' WHERE id=?"):     # trocar o autor
        with pytest.raises(sqlite3.IntegrityError):
            repo.con.execute(sql, (a.id,))
    row = dict(repo.um("SELECT * FROM ajuste WHERE id=?", a.id))
    row.update(id="AJ-FORJADO", idempotency_key="forjado", status="aprovado")
    with pytest.raises(sqlite3.IntegrityError, match="nasce proposto"):
        repo.con.execute(f"INSERT INTO ajuste VALUES ({','.join('?' * len(row))})", tuple(row.values()))
    assert aj.obter(a.id).status == "proposto"


# ======================= 6. identidade do cálculo =======================
def test_6_mesmo_resultado_com_memorias_diferentes_sao_calculos_diferentes(contratos, base_real, notas):
    c = contratos["Aurora Logística"]
    det = calcular(c, "2026-10", EXTRACAO, base_real, detalhar=True)
    res = calcular(c, "2026-10", EXTRACAO, base_real, detalhar=False)
    assert det.hash_resultado == res.hash_resultado and det.hash_memoria != res.hash_memoria
    assert det.ref != res.ref and len(det.identidade) == 32
    r = Rastreador(contratos, base_real, notas)
    r.registrar(det)
    r.registrar(res)
    v = r.visao(escopo_total(contratos))
    assert v.resolver(det.ref)["hash_memoria"] == det.hash_memoria
    assert v.resolver(res.ref)["hash_memoria"] == res.hash_memoria
    assert v.resolver(det.ref_linha("L1"))["fundamentos"]["total"] > 0


# ======================= 7. saída para o agente por lista de campos =======================
def test_7_nenhum_cnpj_nem_pessoa_nem_evento_sai_para_o_agente(rast_base, contratos, base_real):
    v = rast_base.visao(escopo_total(contratos, sessao="agente"))
    c = rast_base.calc_aurora
    ev = next(e for e in base_real.eventos if e.cnpj == AURORA)
    cargas = [v.caminho(c.ref_linha("L1"), max_vidas=3), v.resolver(c.ref_linha("L1"), limite=5),
              v.resolver("contrato:CT-AURORA@v1"), v.resolver("nota:NF-01187"),
              v.resolver(f"pessoa:{ev.pessoa_id}"), v.resolver(f"evento:{ev.evento_id}")]
    for carga in cargas:
        texto = json.dumps(v.para_agente(carga), ensure_ascii=False)
        assert "cnpj" not in texto and AURORA not in texto and BRAVO not in texto, carga["tipo"]
        assert "pessoa:" not in texto and "evento:" not in texto and ev.pessoa_id not in texto
    vinc = v.para_agente(v.resolver(c.ref_linha("L1"), limite=1))["fundamentos"]["itens"][0]["vinculos"][0]
    assert set(vinc) <= {"inicio", "fim", "plano", "evento_inicio", "evento_fim"}
    assert str(vinc["evento_inicio"]).startswith("opaca:")


def test_7_campo_novo_ou_tipo_desconhecido_nao_passa(rast_base, contratos):
    v = rast_base.visao(escopo_total(contratos))
    carga = {**v.resolver("contrato:CT-AURORA@v1"), "campo_novo_sensivel": "x", "aprovado_por": "fulana"}
    out = v.para_agente(carga)
    assert "campo_novo_sensivel" not in out and "aprovado_por" not in out and out["cliente"] == "Aurora Logística"
    assert v.para_agente({"ref": "coisa:1", "tipo": "coisa", "segredo": "x"}) == {"ref": "coisa:1", "tipo": "coisa"}


def test_7_referencia_citada_em_texto_livre_vira_opaca_e_varredura_barra_o_resto(rast_base, contratos, base_real):
    v = rast_base.visao(escopo_total(contratos))
    ev = next(e for e in base_real.eventos if e.cnpj == AURORA)
    out = v.para_agente({"ref": "contrato:CT-AURORA@v1", "tipo": "nota", "observacao": f"ver pessoa:{ev.pessoa_id}"})
    assert ev.pessoa_id not in out["observacao"] and "opaca:" in out["observacao"]
    with pytest.raises(VazamentoNaSaida):                    # chave de dicionário não é transformada: a varredura pega
        v.para_agente({"ref": "parametro:x", "tipo": "parametro", "valor": {f"pessoa:{ev.pessoa_id}": 1}})


# ======================= 8. sal e segredos vindos de configuração =======================
@pytest.fixture
def sem_cache():
    config._sorteado.cache_clear()
    yield
    config._sorteado.cache_clear()


def test_8_producao_sem_segredo_nao_sobe(monkeypatch, sem_cache):
    monkeypatch.setenv("MEDIPRECO_AMBIENTE", "producao")
    monkeypatch.delenv("MEDIPRECO_SAL_OPACO", raising=False)
    with pytest.raises(config.ConfiguracaoAusente):
        config.sal_opaco()
    monkeypatch.setenv("MEDIPRECO_SAL_OPACO", "curto")
    with pytest.raises(config.ConfiguracaoAusente):
        config.sal_opaco()
    monkeypatch.setenv("MEDIPRECO_SAL_OPACO", "x" * 40)
    assert config.sal_opaco() == b"x" * 40


def test_8_dev_sorteia_e_teste_e_fixo(monkeypatch, sem_cache):
    monkeypatch.setenv("MEDIPRECO_AMBIENTE", "dev")
    monkeypatch.delenv("MEDIPRECO_SAL_OPACO", raising=False)
    dev = config.sal_opaco()
    assert len(dev) == 32 and dev != b"segredo-de-teste-sal_opaco"
    monkeypatch.setenv("MEDIPRECO_AMBIENTE", "teste")
    assert config.sal_opaco() == b"segredo-de-teste-sal_opaco"
    monkeypatch.setenv("MEDIPRECO_AMBIENTE", "qualquer")
    with pytest.raises(config.ConfiguracaoAusente):
        config.ambiente()


def test_8_nao_ha_sal_fixo_no_codigo_e_o_rastreador_usa_a_configuracao(monkeypatch, contratos, base_real, notas):
    from pathlib import Path
    fonte = "".join(p.read_text() for p in (Path(config.__file__).parent).rglob("*.py"))
    assert "troque-em-producao" not in fonte
    ref = "contrato:CT-AURORA@v1"
    esc = escopo_total(contratos)
    a = Rastreador(contratos, base_real, notas).visao(esc).opaca(ref)
    monkeypatch.setenv("MEDIPRECO_SAL_OPACO", "outro-sal-com-mais-de-trinta-e-dois-bytes")
    b = Rastreador(contratos, base_real, notas).visao(esc).opaca(ref)
    assert a != b


# ======================= 9. retroativo atômico e concorrente =======================
def _base_com_entradas(base_real):
    quando = datetime(2026, 11, 20, 10)
    ev = [Evento(21_000_000 + i, f"PZ{i}", DELTA, "entrada", "Base", quando, date(2026, 10, 5), "carga_rh",
                 f"carga_rh:teste:{quando.date()}") for i in range(3)]
    b = base_real.com_eventos(ev)
    for i in range(3):
        b.pessoas[f"PZ{i}"] = Pessoa(f"PZ{i}", "titular", None)
    return b


def _servicos(caminho, contratos):
    repo = Repositorio(caminho)
    fech = ServicoFechamento(repo, list(contratos.values()))
    return fech, ServicoAjustes(repo, contratos, fech)


def _em_paralelo(*fns):
    barreira = threading.Barrier(len(fns))
    saida: list = [None] * len(fns)

    def rodar(i, fn):
        barreira.wait()
        try:
            saida[i] = fn()
        except Exception as e:          # noqa: BLE001 — o teste confere o tipo
            saida[i] = e

    ts = [threading.Thread(target=rodar, args=(i, fn)) for i, fn in enumerate(fns)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    return saida


@pytest.fixture
def delta_aprovado(tmp_path, contratos, base_real):
    caminho = tmp_path / "conc.sqlite"
    fech, _ = _servicos(caminho, contratos)
    f = fech.propor("CT-DELTA", 1, "2026-10", EMIS, base_real, "ana")
    return caminho, fech.aprovar(f.id, "bia", f.params_hipotese_assinados)


def test_9_retroativos_concorrentes_com_conhecimentos_diferentes_somam_o_ultimo(delta_aprovado, contratos, base_real):
    caminho, f = delta_aprovado
    base2 = _base_com_entradas(base_real)
    K1, K2 = EXTRACAO, datetime(2026, 11, 25)
    (_, a1), (_, a2) = _servicos(caminho, contratos), _servicos(caminho, contratos)
    r = _em_paralelo(lambda: a1.propor_retroativo(f.id, K1, base2, "operacao"),
                     lambda: a2.propor_retroativo(f.id, K2, base2, "operacao"))
    assert all(x is None or not isinstance(x, Exception) or isinstance(x, ValueError) for x in r), r
    novo_K2 = calcular(contratos["Delta Benefícios"], "2026-10", K2, base2, detalhar=False).total
    _, leitor = _servicos(caminho, contratos)
    assert leitor.saldo("CT-DELTA", "2026-10") == novo_K2 - f.total


def test_9_mesmo_retroativo_em_paralelo_grava_uma_vez(delta_aprovado, contratos, base_real):
    caminho, f = delta_aprovado
    servs = [_servicos(caminho, contratos)[1] for _ in range(4)]
    r = _em_paralelo(*[(lambda s=s: s.propor_retroativo(f.id, EXTRACAO, base_real, "operacao")) for s in servs])
    assert not any(isinstance(x, Exception) for x in r), r
    assert len({x.id for x in r}) == 1
    assert len(servs[0].listar("CT-DELTA", "2026-10")) == 1 and servs[0].saldo("CT-DELTA", "2026-10") == D("-3635.00")


def test_9_conciliacao_e_fechamento_em_paralelo_nao_devolvem_duas_vezes(delta_aprovado, contratos, base_real,
                                                                       conciliacao_real):
    caminho, f = delta_aprovado
    (_, a1), (_, a2) = _servicos(caminho, contratos), _servicos(caminho, contratos)
    l = _linha(conciliacao_real, "NF-01313")
    r = _em_paralelo(lambda: a1.propor_da_conciliacao(l, "D_retro", "operacao"),
                     lambda: a2.propor_retroativo(f.id, EXTRACAO, base_real, "operacao"))
    assert all(not isinstance(x, Exception) or isinstance(x, ConflitoIdempotencia) for x in r), r
    assert a1.saldo("CT-DELTA", "2026-10") == D("-3635.00")


def test_9_conhecimento_mais_antigo_depois_de_um_mais_novo_e_recusado(delta_aprovado, contratos, base_real):
    caminho, f = delta_aprovado
    _, a = _servicos(caminho, contratos)
    base2 = _base_com_entradas(base_real)
    novo = a.propor_retroativo(f.id, datetime(2026, 11, 25), base2, "operacao")
    with pytest.raises(ValueError, match="mais antigo"):
        a.propor_retroativo(f.id, EXTRACAO, base2, "operacao")
    assert a.saldo("CT-DELTA", "2026-10") == novo.valor
