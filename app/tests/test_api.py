"""D3: API e jornada do RH ponta a ponta, mais o ponto 3 da revisão do D2 (identidade vem do token).

Cada teste monta um app novo (estado em memória) sobre as fixtures de sessão, então um não vê as escritas do outro.
"""
from __future__ import annotations

import io
import json
from datetime import datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from api.app import criar_app
from api.auth import Usuario, emitir
from api.servicos import Estado
from billing.acesso import ORG_MEDIPRECO
from billing.base.repositorio import EXTRACAO

from conftest import nota_futura

AURORA, BRAVO = "ORG-AURORA", "ORG-BRAVO"
CNPJ_AURORA, CNPJ_BRAVO = "41.220.871/0001-16", "52.907.316/0001-75"
ATIVO_PLUS = "P634668"                       # titular ativo no Plus da Aurora na extração
CAB = "pessoa_id,tipo_pessoa,titular_id,cnpj,tipo_evento,plano,data_informada"


class Relogio:
    def __init__(self, t: datetime):
        self.t = t

    def __call__(self) -> datetime:
        return self.t


@pytest.fixture
def estado(base_real, contratos, notas, conciliacao_real):
    extra = [nota_futura("NF-dez-aurora", "Aurora Logística", CNPJ_AURORA, "2026-12")]
    e = Estado(base=base_real, contratos=contratos, notas=[*notas, *extra], conciliacao=conciliacao_real,
               relogio=Relogio(EXTRACAO), relogio_real=Relogio(datetime(2026, 12, 5, 12)))
    # alguém com os dois papéis, para provar que a regra de quatro olhos vem do token e não de um nome
    e.usuarios["op.duplo"] = Usuario("op.duplo", "Duplo (teste)", ORG_MEDIPRECO, frozenset({"operacao", "aprovador"}),
                                     frozenset(e.orgs))
    return e


@pytest.fixture
def api(estado):
    return TestClient(criar_app(estado))


_n = iter(range(10**6))


def entrar(api, usuario: str) -> dict:
    r = api.post("/api/sessao", json={"usuario": usuario})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def escrita(h: dict, chave: str | None = None) -> dict:
    return {**h, "Idempotency-Key": chave or f"k-{next(_n)}"}


def csv(*linhas: str, cab: str = CAB) -> bytes:
    return ("\n".join([cab, *linhas]) + "\n").encode()


def enviar(api, h, conteudo: bytes, org=AURORA, chave=None, nome="movimento.csv"):
    return api.post(f"/api/orgs/{org}/lotes", headers=escrita(h, chave),
                    files={"arquivo": (nome, io.BytesIO(conteudo), "text/csv")})


def qtd(previa: list[dict], item_contem: str) -> int:
    [p] = previa
    return int(next(l["quantidade"] for l in p["apurado_ate_hoje"]["linhas"] if item_contem in l["item"]))


LOTE_MISTO = csv(
    f"PN-001,titular,,{CNPJ_AURORA},entrada,Plus,2026-11-10",          # ok
    f"PN-002,dependente,PN-001,{CNPJ_AURORA},entrada,Plus,2026-11-10",  # ok: titular veio na linha de cima
    f"{ATIVO_PLUS},titular,,{CNPJ_AURORA},saida,Plus,2026-11-12",       # ok
    f"PN-003,titular,,{CNPJ_AURORA},entrada,Ouro,2026-11-10",           # plano que a Aurora não tem
    f"PN-004,titular,,{CNPJ_BRAVO},entrada,Plus,2026-11-10",            # CNPJ de outro cliente
    f"PN-005,dependente,PN-999,{CNPJ_AURORA},entrada,Plus,2026-11-10",  # titular desconhecido
)


# ---------------------------------------------------------------- jornada do RH
def test_jornada_do_rh_ponta_a_ponta(api, estado):
    rh = entrar(api, "rh.aurora")
    antes = api.get(f"/api/orgs/{AURORA}/previa", headers=rh).json()
    plus0, base0 = qtd(antes, "Plus"), qtd(antes, "Base")
    assert antes[0]["prazo"]["corte"] == "2026-11-26" and antes[0]["prazo"]["dias_restantes"] == 13

    # 1. upload: resumo imediato e tabela de rejeições
    r = enviar(api, rh, LOTE_MISTO)
    assert r.status_code == 201, r.text
    lote = r.json()
    assert lote["mensagem"] == "Recebi 6 linhas, 3 aceitas, 3 rejeitadas"
    assert lote["status"] == "parcialmente_aceito"
    motivos = {x["numero"]: x["motivo"] for x in lote["rejeicoes"]}
    assert motivos == {5: "plano desconhecido para a sua empresa (use: Base, Plus)",
                       6: "CNPJ não pertence à sua empresa",
                       7: "titular_id não é um titular conhecido (envie o titular antes, no mesmo arquivo ou em outro)"}
    assert "Bravo" not in json.dumps(lote, ensure_ascii=False)          # não revela de quem é o CNPJ
    assert all(x["pendencia"]["status"] == "aberta" for x in lote["rejeicoes"])

    # 2. cada rejeição virou pendência do RH
    pend = api.get("/api/pendencias", headers=rh).json()
    assert len(pend) == 3 and {p["para"] for p in pend} == {"cliente"}
    p_plano = next(p for p in pend if p["campos"]["campo"] == "plano")

    # 3. corrigir pelo formulário: primeiro errado (422 com o motivo), depois certo
    corr = {"pessoa_id": "PN-003", "tipo_pessoa": "titular", "titular_id": "", "cnpj": CNPJ_AURORA,
            "tipo_evento": "entrada", "plano": "Ouro", "data_informada": "2026-11-10"}
    r = api.post(f"/api/pendencias/{p_plano['id']}/corrigir", headers=escrita(rh), json=corr)
    assert r.status_code == 422 and r.json()["campo"] == "plano"
    r = api.post(f"/api/pendencias/{p_plano['id']}/corrigir", headers=escrita(rh), json={**corr, "plano": "Base"})
    assert r.status_code == 200 and r.json()["ok"]
    assert r.json()["lote"]["corrigidas"] == 1
    assert len(api.get("/api/pendencias", headers=rh).json()) == 2
    evento_novo = r.json()["evento"]

    # 4. a prévia mudou pelo que foi aceito: Plus +2 entradas -1 saída, Base +1 entrada corrigida
    depois = api.get(f"/api/orgs/{AURORA}/previa", headers=rh).json()
    assert qtd(depois, "Plus") == plus0 + 1 and qtd(depois, "Base") == base0 + 1
    assert Decimal(depois[0]["apurado_ate_hoje"]["total"]) == Decimal(antes[0]["apurado_ate_hoje"]["total"]) \
        + Decimal("12.00") + Decimal("7.50")
    assert depois[0]["o_que_pode_mudar"]["pendencias_abertas"] == 2

    # 5. memória: da linha da prévia até o evento que o RH acabou de enviar
    linha = next(l for l in depois[0]["apurado_ate_hoje"]["linhas"] if "Base" in l["item"])
    cam = api.get(f"/api/caminho/{linha['ref']}", headers=rh)
    assert cam.status_code == 200 and cam.json()["passos"]
    ev = api.get(f"/api/ref/{evento_novo}", headers=rh)
    assert ev.status_code == 200 and ev.json()["origem"] == "portal_rh"

    # 6. divergências das notas já emitidas, com link para a memória
    div = api.get(f"/api/orgs/{AURORA}/divergencias", headers=rh).json()
    assert div and all(d["ref"].startswith("componente:") for d in div)
    comp = div[0]["componentes"][0]["ref"]
    assert api.get(f"/api/ref/{comp}", headers=rh).status_code == 200

    # 7. contestar uma linha: vira pendência da operação, não do RH
    r = api.post("/api/contestacoes", headers=escrita(rh), json={"ref": linha["ref"], "motivo": "não reconheço 1 vida"})
    assert r.status_code == 201, r.text
    assert len(api.get("/api/pendencias", headers=rh).json()) == 2
    op = entrar(api, "op.ana")
    tipos = {p["tipo"] for p in api.get("/api/pendencias", headers=op).json()}
    assert "contestacao" in tipos
    assert api.get(f"/api/orgs/{AURORA}/contestacoes", headers=rh).json()[0]["situacao"] == "aberta"

    # 8. notas da empresa (só as dela) e a observação de que o kit não tem pagamentos
    nt = api.get(f"/api/orgs/{AURORA}/notas", headers=rh).json()
    assert nt["notas"] and all(n["ref"].startswith("nota:") for n in nt["notas"])
    assert nt["pagamentos"] is None
    clientes = {n["cliente"] for n in estado.notas if n["nota_id"] in {x["nota_id"] for x in nt["notas"]}}
    assert clientes == {"Aurora Logística"}


def test_lote_inteiro_rejeitado_e_colunas_extras_descartadas(api):
    rh = entrar(api, "rh.aurora")
    r = enviar(api, rh, csv(f"PN-010,titular,,{CNPJ_BRAVO},entrada,Plus,2026-11-10,Fulano de Tal",
                            cab=CAB + ",nome"))
    lote = r.json()
    assert lote["status"] == "rejeitado" and lote["colunas_ignoradas"] == ["nome"]
    assert "Fulano" not in json.dumps(lote)


def test_planilha_sem_colunas_obrigatorias(api):
    rh = entrar(api, "rh.aurora")
    r = enviar(api, rh, b"a,b\n1,2\n")
    assert r.status_code == 422


def test_lote_suspeito_vai_para_quarentena_e_vira_pendencia_da_operacao(api):
    """Revisão do D3, pontos 3 e 4. Antes este teste trocava o detector por um sinal falso; agora o upload
    produz o sinal sozinho: 25 entradas de pessoas novas com data de quase dois anos atrás, num cliente cujos
    lotes costumam ter poucas linhas (retroatividade + tamanho). O lote vai para quarentena: some da prévia
    confirmada, aparece na projeção e vira pendência da operação. Nada é anulado."""
    rh = entrar(api, "rh.aurora")
    antes = api.get(f"/api/orgs/{AURORA}/previa", headers=rh).json()
    lote = enviar(api, rh, csv(*[f"PX-{i:03d},titular,,{CNPJ_AURORA},entrada,Base,2025-01-10"
                                 for i in range(25)])).json()
    assert lote["status"] == "suspeito", lote
    assert any("dias antes do envio" in m for m in lote["motivos_suspeita"])
    op = entrar(api, "op.ana")
    assert any(p["tipo"] == "lote_suspeito" and p["ref"] == f"lote:{lote['id']}"
               for p in api.get("/api/pendencias", headers=op).json())
    assert not api.get("/api/pendencias", headers=rh).json()            # a pendência é da operação
    previa = api.get(f"/api/orgs/{AURORA}/previa", headers=rh).json()
    assert previa[0]["o_que_pode_mudar"]["lotes_suspeitos"][0]["id"] == lote["id"]
    assert qtd(previa, "Base") == qtd(antes, "Base")                     # quarentena: fora da confirmada
    proj = previa[0]["projecao_com_quarentena"]
    assert proj["lotes"] == [f"lote:{lote['id']}"] and Decimal(proj["diferenca"]) > 0


# ---------------------------------------------------------------- organização (ponto 2 na API)
def test_outra_empresa_recebe_404_igual_a_inexistente(api):
    rh_a, rh_b = entrar(api, "rh.aurora"), entrar(api, "rh.bravo")
    lote = enviar(api, rh_a, LOTE_MISTO).json()
    pend = api.get("/api/pendencias", headers=rh_a).json()[0]["id"]
    linha = api.get(f"/api/orgs/{AURORA}/previa", headers=rh_a).json()[0]["apurado_ate_hoje"]["linhas"][0]["ref"]
    ev = api.get(f"/api/lotes/{lote['id']}", headers=rh_a).json()
    assert ev["id"] == lote["id"]

    inexistente = api.get("/api/lotes/LT-NAO-EXISTE", headers=rh_b)
    for r in (api.get(f"/api/orgs/{AURORA}/previa", headers=rh_b),
              api.get(f"/api/orgs/{AURORA}/notas", headers=rh_b),
              api.get(f"/api/lotes/{lote['id']}", headers=rh_b),
              api.get(f"/api/ref/{linha}", headers=rh_b),
              api.get(f"/api/agente/ref/{linha}", headers=rh_b),
              enviar(api, rh_b, LOTE_MISTO, org=AURORA),
              api.post(f"/api/pendencias/{pend}/corrigir", headers=escrita(rh_b), json={}),
              api.post("/api/contestacoes", headers=escrita(rh_b), json={"ref": linha, "motivo": "teste"})):
        assert r.status_code == 404, r.text
        assert r.json() == inexistente.json()
    assert api.get("/api/pendencias", headers=rh_b).json() == []


def test_dashboard_preserva_unidades_da_previa_e_das_notas(api):
    faro = entrar(api, "rh.faro")
    [previa] = api.get("/api/orgs/ORG-FARO/previa", headers=faro).json()
    assert {l["base_calculo"] for l in previa["apurado_ate_hoje"]["linhas"]} == {"vidas-dia"}
    notas = api.get("/api/orgs/ORG-FARO/notas", headers=faro).json()["notas"]
    assert {n["base_calculo"] for n in notas} == {"vidas"}
    cedro = entrar(api, "rh.cedro")
    notas = api.get("/api/orgs/ORG-CEDRO/notas", headers=cedro).json()["notas"]
    assert len({n["tomador"] for n in notas if n["competencia"] == "2026-10"}) == 3


def test_cliente_nao_ve_o_studio(api):
    rh = entrar(api, "rh.aurora")
    assert api.get("/api/studio/conciliacao", headers=rh).status_code == 404
    assert api.get("/api/studio/ajustes", headers=rh).status_code == 404
    r = api.post("/api/studio/fechamentos", headers=escrita(rh), json={"contrato_id": "CT-AURORA",
                                                                        "competencia": "2026-10"})
    assert r.status_code == 403


def test_operador_de_carteira_parcial(api):
    caio = entrar(api, "op.caio")
    assert set(api.get("/api/studio/conciliacao", headers=caio).json()) == {AURORA, BRAVO}
    assert api.get("/api/studio/conciliacao?org_id=ORG-DELTA", headers=caio).status_code == 404
    r = api.post("/api/studio/fechamentos", headers=escrita(caio), json={"contrato_id": "CT-DELTA",
                                                                          "competencia": "2026-10"})
    assert r.status_code == 404


def test_papeis(api):
    fin = entrar(api, "fin.aurora")
    assert enviar(api, fin, LOTE_MISTO).status_code == 403            # financeiro lê e contesta, não envia lote
    op = entrar(api, "op.ana")
    assert enviar(api, op, LOTE_MISTO).status_code == 403             # a operação não envia lote em nome do RH


def test_token_adulterado_ou_vencido(api, estado):
    assert api.get("/api/eu").status_code == 401
    h = entrar(api, "rh.aurora")
    corpo, sig = h["Authorization"].removeprefix("Bearer ").split(".")
    falso = emitir("op.ana", estado.agora_real()).split(".")[0] + "." + sig
    assert api.get("/api/eu", headers={"Authorization": f"Bearer {falso}"}).status_code == 401
    estado.agora_real.t += timedelta(hours=9)
    assert api.get("/api/eu", headers=h).status_code == 401


def test_login_nao_existe_em_producao(base_real, contratos, notas, conciliacao_real, monkeypatch):
    import api.app as modulo
    e = Estado(base=base_real, contratos=contratos, notas=notas, conciliacao=conciliacao_real)
    monkeypatch.setattr(modulo.config, "ambiente", lambda: "producao")
    c = TestClient(criar_app(e))
    assert c.post("/api/sessao", json={"usuario": "op.ana"}).status_code in (404, 405)


# ---------------------------------------------------------------- idempotência
def test_mesmo_arquivo_devolve_o_mesmo_lote(api):
    rh = entrar(api, "rh.aurora")
    a = enviar(api, rh, LOTE_MISTO).json()
    b = enviar(api, rh, LOTE_MISTO).json()                            # outra chave, mesmo conteúdo
    assert a["id"] == b["id"] and b["repetido"] is True
    assert len(api.get(f"/api/orgs/{AURORA}/lotes", headers=rh).json()) == 1


def test_idempotency_key(api):
    rh = entrar(api, "rh.aurora")
    enviar(api, rh, LOTE_MISTO)
    pend = next(p for p in api.get("/api/pendencias", headers=rh).json() if p["campos"]["campo"] == "plano")
    corpo = {"pessoa_id": "PN-003", "tipo_pessoa": "titular", "cnpj": CNPJ_AURORA, "tipo_evento": "entrada",
             "plano": "Base", "data_informada": "2026-11-10"}
    r1 = api.post(f"/api/pendencias/{pend['id']}/corrigir", headers=escrita(rh, "chave-1"), json=corpo)
    r2 = api.post(f"/api/pendencias/{pend['id']}/corrigir", headers=escrita(rh, "chave-1"), json=corpo)
    assert r1.status_code == r2.status_code == 200 and r1.json() == r2.json()
    assert r2.headers.get("Idempotent-Replay") == "true"
    r3 = api.post(f"/api/pendencias/{pend['id']}/corrigir", headers=escrita(rh, "chave-1"),
                  json={**corpo, "plano": "Plus"})
    assert r3.status_code == 409
    sem = api.post(f"/api/pendencias/{pend['id']}/corrigir", headers=rh, json=corpo)
    assert sem.status_code == 400
    # outra chave, pendência já resolvida: não cria evento de novo
    r4 = api.post(f"/api/pendencias/{pend['id']}/corrigir", headers=escrita(rh), json=corpo)
    assert r4.status_code == 422


# ---------------------------------------------------------------- ponto 3: identidade vem do token
def test_corpo_nao_aceita_quem_propoe_nem_quem_aprova(api):
    op = entrar(api, "op.ana")
    r = api.post("/api/studio/fechamentos", headers=escrita(op),
                 json={"contrato_id": "CT-AURORA", "competencia": "2026-10", "proposto_por": "aprov.bia"})
    assert r.status_code == 422
    f = api.post("/api/studio/fechamentos", headers=escrita(op),
                 json={"contrato_id": "CT-AURORA", "competencia": "2026-10"}).json()
    assert f["proposto_por"] == "op.ana"
    bia = entrar(api, "aprov.bia")
    r = api.post(f"/api/studio/fechamentos/{f['id']}/aprovar", headers=escrita(bia),
                 json={"hipoteses_assinadas": f["params_hipotese_assinados"], "aprovado_por": "outra.pessoa"})
    assert r.status_code == 422


def test_nenhuma_rota_aceita_valor(api):
    """Ponto 1 na API: valor em dinheiro não entra por corpo nenhum (extra='forbid')."""
    op = entrar(api, "op.ana")
    for rota, corpo in (("/api/studio/fechamentos", {"contrato_id": "CT-AURORA", "competencia": "2026-10"}),
                        ("/api/studio/ajustes/conciliacao", {"nota_id": "x", "chave": "y", "componente": "z"}),
                        ("/api/studio/ajustes/retroativo", {"fechamento_id": "x"})):
        r = api.post(rota, headers=escrita(op), json={**corpo, "valor": "-999.00"})
        assert r.status_code == 422, rota
    import api.app as m                                             # nenhum modelo de corpo tem campo de valor
    for nome in dir(m):
        obj = getattr(m, nome)
        if isinstance(obj, type) and issubclass(obj, m.Corpo):
            assert not {"valor", "total", "valor_item"} & set(obj.model_fields), nome


def test_hipotese_so_por_alternativa_documentada(api):
    op = entrar(api, "op.ana")
    r = api.post("/api/studio/fechamentos", headers=escrita(op),
                 json={"contrato_id": "CT-AURORA", "competencia": "2026-10", "hipoteses": {"preco_plus": 1}})
    assert r.status_code == 422


def test_quem_propos_nao_aprova_mesmo_com_os_dois_papeis(api):
    duplo = entrar(api, "op.duplo")
    f = api.post("/api/studio/fechamentos", headers=escrita(duplo),
                 json={"contrato_id": "CT-AURORA", "competencia": "2026-10"}).json()
    r = api.post(f"/api/studio/fechamentos/{f['id']}/aprovar", headers=escrita(duplo),
                 json={"hipoteses_assinadas": f["params_hipotese_assinados"]})
    assert r.status_code == 403
    r = api.post(f"/api/studio/fechamentos/{f['id']}/aprovar", headers=escrita(entrar(api, "aprov.bia")),
                 json={"hipoteses_assinadas": f["params_hipotese_assinados"]})
    assert r.status_code == 200 and r.json()["aprovado_por"] == "aprov.bia"


# ---------------------------------------------------------------- Studio: fechamento, retroativo e ajuste
def test_fechar_movimento_tardio_vira_retroativo_aprovado_e_aplicado(api, estado):
    op, bia, rh = entrar(api, "op.ana"), entrar(api, "aprov.bia"), entrar(api, "rh.aurora")
    # revisão do D3, ponto 5: novembro da Aurora só fecha depois da foto do dia 26
    r = api.post("/api/studio/fechamentos", headers=escrita(op), json={"contrato_id": "CT-AURORA", "competencia": "2026-11"})
    assert r.status_code == 409 and "26/11/2026" in r.json()["detail"]
    T0 = datetime(2026, 11, 26, 10)
    estado.agora.t = T0
    previa = api.get(f"/api/orgs/{AURORA}/previa", headers=rh).json()[0]
    f = api.post("/api/studio/fechamentos", headers=escrita(op),
                 json={"contrato_id": "CT-AURORA", "competencia": "2026-11"}).json()
    assert f["total"] == previa["apurado_ate_hoje"]["total"]
    f = api.post(f"/api/studio/fechamentos/{f['id']}/aprovar", headers=escrita(bia),
                 json={"hipoteses_assinadas": f["params_hipotese_assinados"]}).json()
    assert f["status"] == "aprovado"
    vista = api.get(f"/api/orgs/{AURORA}/previa", headers=rh).json()[0]
    assert vista["situacao"] == "fechada"
    assert "proposto_por" not in json.dumps(api.get(f"/api/ref/fechamento:{f['id']}", headers=rh).json())

    # mesmo instante do fechamento: recusa; um dia depois, sem nada novo: nada a propor
    r = api.post("/api/studio/ajustes/retroativo", headers=escrita(op), json={"fechamento_id": f["id"]})
    assert r.status_code == 422 and "posterior" in r.json()["detail"]
    estado.agora.t = T0 + timedelta(days=1)
    r = api.post("/api/studio/ajustes/retroativo", headers=escrita(op), json={"fechamento_id": f["id"]})
    assert r.status_code == 200 and r.json()["ajuste"] is None

    # o RH informa depois uma entrada de 10/11: vira retroativo de +1 Plus
    estado.agora.t = T0 + timedelta(days=1, hours=1)
    enviar(api, rh, csv(f"PN-020,titular,,{CNPJ_AURORA},entrada,Plus,2026-11-20"))
    r = api.post("/api/studio/ajustes/retroativo", headers=escrita(op), json={"fechamento_id": f["id"]})
    assert r.status_code == 201, r.text
    aj = r.json()["ajuste"]
    assert Decimal(aj["valor"]) == Decimal("12.00") and aj["proposto_por"] == "op.ana"

    # cliente ainda não vê a proposta; depois de aprovada e aplicada, vê na nota de destino
    def ajustes_na_nota():
        nts = api.get(f"/api/orgs/{AURORA}/notas", headers=rh).json()["notas"]
        return next(n for n in nts if n["nota_id"] == "NF-dez-aurora")["ajustes_aplicados"]
    assert all(a["status"] != "proposto" for n in api.get(f"/api/orgs/{AURORA}/notas", headers=rh).json()["notas"]
               for a in n["ajustes_da_competencia"])
    assert api.post(f"/api/studio/ajustes/{aj['id']}/aprovar", headers=escrita(op),
                    json={"hipoteses_assinadas": aj["hipoteses"]}).status_code == 403     # operação não aprova
    r = api.post(f"/api/studio/ajustes/{aj['id']}/aprovar", headers=escrita(bia),
                 json={"hipoteses_assinadas": aj["hipoteses"]})
    assert r.status_code == 200, r.text
    r = api.post(f"/api/studio/ajustes/{aj['id']}/aplicar", headers=escrita(op), json={"nota_id": "NF-nao-existe"})
    assert r.status_code == 422
    r = api.post(f"/api/studio/ajustes/{aj['id']}/aplicar", headers=escrita(op), json={"nota_id": "NF-dez-aurora"})
    assert r.status_code == 200 and r.json()["status"] == "aplicado"
    [visto] = ajustes_na_nota()
    assert visto["valor"] == "12.00" and visto["ref"] == f"ajuste:{aj['id']}"
    assert "aprov.bia" not in json.dumps(api.get(f"/api/ref/ajuste:{aj['id']}", headers=rh).json())


def test_ajuste_da_conciliacao_so_por_identificadores(api, estado):
    op = entrar(api, "op.ana")
    div = api.get("/api/studio/conciliacao?org_id=ORG-AURORA", headers=op).json()[AURORA]
    alvo = next((d, c) for d in div for c in d["componentes"] if c["nome"] != "D_retro" and Decimal(c["valor"]) != 0)
    d, c = alvo
    nota_id = d["nota_id"]
    r = api.post("/api/studio/ajustes/conciliacao", headers=escrita(op),
                 json={"nota_id": nota_id, "chave": d["linha"], "componente": c["nome"]})
    assert r.status_code == 201, r.text
    assert r.json()["valor"] == c["valor"]                           # o valor é o do componente, vindo do Core
    # op.caio não atende a Delta: a mesma chamada numa nota da Delta dá 404
    caio = entrar(api, "op.caio")
    delta = api.get("/api/studio/conciliacao?org_id=ORG-DELTA", headers=op).json()["ORG-DELTA"][0]
    r = api.post("/api/studio/ajustes/conciliacao", headers=escrita(caio),
                 json={"nota_id": delta["nota_id"], "chave": delta["linha"],
                       "componente": delta["componentes"][0]["nome"]})
    assert r.status_code == 404


# ---------------------------------------------------------------- saída para o agente
def test_rota_do_agente_nao_tem_cnpj_nem_pessoa_em_claro(api):
    rh = entrar(api, "rh.aurora")
    enviar(api, rh, LOTE_MISTO)
    linha = api.get(f"/api/orgs/{AURORA}/previa", headers=rh).json()[0]["apurado_ate_hoje"]["linhas"][0]["ref"]
    r = api.get(f"/api/agente/ref/{linha}", headers=rh)
    assert r.status_code == 200
    txt = json.dumps(r.json(), ensure_ascii=False)
    assert CNPJ_AURORA not in txt and "pessoa:" not in txt and "evento:" not in txt
    # Revisão do D3, ponto 12 (teste alterado de propósito): antes as vidas saíam com ref opaca; agora o agente
    # recebe só a contagem, porque pseudônimo também é dado pessoal.
    assert "opaca:" not in txt and "itens" not in r.json()["fundamentos"]
    assert r.json()["fundamentos"]["total"] > 0
    pessoa = api.get(f"/api/ref/{linha}?limite=1", headers=rh).json()["fundamentos"]["itens"][0]["pessoa"]
    assert api.get(f"/api/agente/ref/{pessoa}", headers=rh).status_code == 403   # nem pedindo direto


def test_nota_de_varias_linhas_resolve_inteira_e_por_linha(api):
    """Achado no D3: a Aurora tem Base e Plus na mesma nota; antes só a última linha aparecia e
    `nota:NF#Base` (a ref da linha conciliada) não resolvia."""
    rh = entrar(api, "rh.aurora")
    div = api.get(f"/api/orgs/{AURORA}/divergencias", headers=rh).json()
    d = div[0]
    from urllib.parse import quote
    linha = api.get(f"/api/ref/{quote(d['nota'], safe=':/@')}", headers=rh)      # '#' precisa ir codificado
    assert linha.status_code == 200 and d["linha"] in linha.json()["item"]
    inteira = api.get(f"/api/ref/nota:{d['nota_id']}", headers=rh).json()
    assert {i["item"] for i in inteira["itens"]} >= {linha.json()["item"]} and len(inteira["itens"]) == 2
    ag = api.get(f"/api/agente/ref/nota:{d['nota_id']}", headers=rh).json()
    assert len(ag["itens"]) == 2 and "cnpj" not in json.dumps(ag)
