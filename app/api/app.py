"""API do D3 (FastAPI). Rodar: `uvicorn api.app:app --reload` dentro de app/.

Regras que valem para todas as rotas (revisão do D2, pontos 1 a 3):
- Quem é a pessoa vem só do token (Authorization: Bearer). Nenhum corpo aceita proposto_por, aprovado_por
  ou campo desconhecido: os modelos têm extra="forbid", então um campo a mais dá 422.
- Nenhuma rota recebe valor em dinheiro. Fechamento e ajuste são propostos por identificadores
  (contrato e competência, nota e componente, fechamento) e o valor sai do Billing Core.
- Toda leitura confere a organização. Objeto de outra organização responde 404, igual a objeto inexistente,
  para não confirmar que ele existe.
- Toda escrita leva o cabeçalho Idempotency-Key. Repetir a chave com o mesmo corpo devolve a mesma resposta;
  com outro corpo, 409.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import sqlite3
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal

from fastapi import Depends, FastAPI, File, Header, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from billing import config
from billing.acesso import org_id_do_contrato
from billing.ajustes import ConflitoIdempotencia
from billing.core.simulador import SemFaixa, simular
from billing.fechamento import CompetenciaFechada, FechamentoBloqueado, FechamentoImutavel, ForaDaJanela, janela
from billing.rastreio import RefDesconhecida
from billing.saida_agente import VazamentoNaSaida

from billing.operacao.llm import cliente_do_ambiente

from .agendador import Agendador
from .agente import Agente
from .executor_agente import executor_do_ambiente
from .ferramentas_http import Bilhetes
from .ferramentas_http import registrar as registrar_ferramentas
from .portao import registrar as registrar_portao
from .auth import TokenInvalido, Usuario, conferir, emitir
from .ingestao import PlanilhaInvalida
from .servicos import Estado

PORTAL = Path(__file__).resolve().parents[1] / "portal" / "out"
SO_INTERNOS = {"proposto_por", "aprovado_por", "rejeitado_por", "solicitado_por", "decisao", "resolvida_por",
               "recebido_por", "criada_por"}


class Corpo(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Login(Corpo):
    usuario: str


class Correcao(Corpo):
    pessoa_id: str = ""
    tipo_pessoa: str = ""
    titular_id: str = ""
    cnpj: str = ""
    tipo_evento: str = ""
    plano: str = ""
    data_informada: str = ""


class Contestacao(Corpo):
    ref: str = Field(min_length=3, max_length=300)
    motivo: str = Field(min_length=3, max_length=2000)


class EmissaoFatura(Corpo):
    fechamento_id: str


class PagamentoSimulado(Corpo):
    cenario: Literal["integral", "parcial_metade", "duplicado", "nao_pago"]


class Liberacao(Corpo):
    motivo: str = Field(min_length=3, max_length=500)


class PropostaFechamento(Corpo):
    contrato_id: str
    competencia: str = Field(pattern=r"^\d{4}-\d{2}$")
    hipoteses: dict[str, Any] | None = None       # só alternativas documentadas no contrato (conferido abaixo)
    motivo: str | None = Field(default=None, max_length=500)


class Aprovacao(Corpo):
    hipoteses_assinadas: dict[str, Any]


class AjusteDaConciliacao(Corpo):
    nota_id: str
    chave: str
    componente: str


class AjusteRetroativo(Corpo):
    fechamento_id: str


class Rejeicao(Corpo):
    motivo: str = Field(min_length=3, max_length=1000)


class MensagemRH(Corpo):
    texto: str = Field(min_length=1, max_length=4000)


class RespostaOperacao(Corpo):
    texto: str = Field(min_length=1, max_length=4000)
    encerrar: bool = False


class Decisao(Corpo):
    motivo: str = Field(min_length=3, max_length=1000)


class Aplicacao(Corpo):
    nota_id: str
    competencia_destino: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}$")


def _sem_internos(x: Any) -> Any:
    if isinstance(x, dict):
        return {k: _sem_internos(v) for k, v in x.items() if k not in SO_INTERNOS}
    if isinstance(x, list):
        return [_sem_internos(v) for v in x]
    return x


def _json(x: Any) -> Any:
    return json.loads(json.dumps(x, default=str, ensure_ascii=False))


def criar_app(estado: Estado | None = None, agendador_segundos: float | None = None, **kw) -> FastAPI:
    est = estado or Estado(**kw)
    # D4: o agente operacional vive junto do estado. LLM só se houver chave no ambiente; sem chave, tudo funciona
    # com templates (a redação por LLM é opcional e verificada).
    # D6: MEDIPRECO_MODO_AGENTE=aws_agentcore manda o turno ao AgentCore Runtime (com volta para o local se ele
    # falhar); o padrão `local` é o comportamento do D5, sem nenhuma dependência de AWS.
    bilhetes = Bilhetes()
    ag = getattr(est, "agente", None) or Agente(est, llm=cliente_do_ambiente(), executor=executor_do_ambiente(),
                                                 bilhetes=bilhetes)
    bilhetes = ag.bilhetes or bilhetes
    est.agente = ag
    # Revisão do D4, ponto 3: o relógio do agente roda sozinho (api/agendador.py). Nos testes fica desligado.
    if agendador_segundos is None:
        agendador_segundos = float(os.environ.get("MEDIPRECO_AGENDADOR_SEGUNDOS") or 0)
    agendador = Agendador(ag, agendador_segundos)

    @asynccontextmanager
    async def ciclo(_app):
        tarefa = asyncio.create_task(agendador.laco()) if agendador.ativo else None
        yield
        if tarefa:
            tarefa.cancel()

    app = FastAPI(title="Medipreço — faturamento contínuo (D3)", version="0.3.0", lifespan=ciclo)
    app.state.estado = est
    app.state.agente = ag
    app.state.agendador = agendador

    # ---------------- erros ----------------
    def _handler(status: int):
        async def h(_req, exc):
            msg = str(exc) if status != 404 else "não encontrado"
            return JSONResponse({"detail": msg}, status_code=status)
        return h

    app.add_exception_handler(RefDesconhecida, _handler(404))     # inclui AcessoNegado: mesma resposta
    app.add_exception_handler(LookupError, _handler(404))
    app.add_exception_handler(PermissionError, _handler(403))
    app.add_exception_handler(PlanilhaInvalida, _handler(422))
    app.add_exception_handler(ValueError, _handler(422))
    app.add_exception_handler(CompetenciaFechada, _handler(409))
    app.add_exception_handler(FechamentoImutavel, _handler(409))
    app.add_exception_handler(FechamentoBloqueado, _handler(409))
    app.add_exception_handler(ForaDaJanela, _handler(409))
    app.add_exception_handler(ConflitoIdempotencia, _handler(409))
    app.add_exception_handler(sqlite3.IntegrityError, _handler(409))
    app.add_exception_handler(VazamentoNaSaida, _handler(500))

    # ---------------- D6: ferramentas de leitura para o AgentCore Gateway (só com MEDIPRECO_CHAVE_FERRAMENTAS) ----
    app.state.ferramentas_gateway = registrar_ferramentas(app, est, ag, bilhetes)

    # ---------------- D6: portão da demo publicada (só com MEDIPRECO_PORTAO_SENHA) e verificação de saúde ----------
    app.state.portao = registrar_portao(app)

    @app.get("/api/saude", include_in_schema=False)
    def saude():
        return {"ok": True}

    # ---------------- identidade ----------------
    def usuario(authorization: str = Header(default="")) -> tuple[Usuario, str]:
        if not authorization.startswith("Bearer "):
            raise HTTPException(401, "faça login")
        try:
            dados = conferir(authorization.removeprefix("Bearer "), est.agora_real())
        except TokenInvalido as e:
            raise HTTPException(401, str(e)) from None
        u = est.usuarios.get(dados["sub"])
        if u is None:
            raise HTTPException(401, "usuário desconhecido")
        return u, dados["sid"]

    def exige(*papeis: str):
        def dep(us=Depends(usuario)):
            if not set(papeis) & us[0].papeis:
                raise HTTPException(403, f"precisa do papel: {' ou '.join(papeis)}")
            return us
        return dep

    def org_visivel(u: Usuario, org_id: str) -> str:
        if org_id not in est.orgs or org_id not in u.atende:
            raise HTTPException(404, "não encontrado")
        return org_id

    def interno(us=Depends(usuario)):
        if not us[0].interno:
            raise HTTPException(404, "não encontrado")
        return us

    # D6: no modo aws_agentcore uma mensagem do RH espera a rede (Runtime -> Gateway -> /api/ferramentas desta mesma
    # API). Rodar a escrita dentro do laço de eventos travaria o próprio pedido de ferramenta (achado no teste de
    # contrato com processos reais). Então, só nesse modo, a escrita vai para uma thread; a trava mantém as
    # escritas uma de cada vez, como eram quando todas rodavam no laço. No modo local nada muda.
    trava_escrita = asyncio.Lock()
    agendador.trava = trava_escrita

    async def _rodar(faz):
        async with trava_escrita:
            return await run_in_threadpool(faz) if ag.executor is not None else faz()

    async def idempotente(request: Request, u: Usuario, chave: str | None, faz, h: str | None = None) -> JSONResponse:
        if not chave or len(chave) > 200:
            raise HTTPException(400, "escrita sem cabeçalho Idempotency-Key")
        if h is None:                      # multipart já foi lido pelo FastAPI: quem chama passa o hash
            h = hashlib.sha256(await request.body()).hexdigest()
        rota = request.url.path
        situacao, antes = est.loja.reservar(u.usuario_id, rota, chave, h, est.agora_real().isoformat())
        if situacao == "repetida":
            return JSONResponse(antes[1], status_code=antes[0], headers={"Idempotent-Replay": "true"})
        try:
            status, resp = await _rodar(faz)
        except BaseException:
            est.loja.liberar(u.usuario_id, rota, chave)      # sem efeito: a chave pode ser usada de novo
            raise
        resp = _json(resp)
        if status < 500:
            est.loja.concluir(u.usuario_id, rota, chave, status, resp)
        else:
            est.loja.liberar(u.usuario_id, rota, chave)
        return JSONResponse(resp, status_code=status)

    # ---------------- sessão ----------------
    if config.ambiente() != "producao":
        @app.post("/api/sessao")
        def login(corpo: Login):
            """DECISÃO D3-1: em dev e teste o login é só pelo usuário de demonstração. Em produção esta rota não
            existe (SSO do cliente é hipótese em aberto)."""
            u = est.usuarios.get(corpo.usuario)
            if u is None:
                raise HTTPException(401, "usuário desconhecido")
            return {"token": emitir(u.usuario_id, est.agora_real()), "usuario": _quem(u)}

        @app.get("/api/usuarios-demo")
        def usuarios_demo():
            return [_quem(u) for u in est.usuarios.values()]

    def _quem(u: Usuario) -> dict:
        return {"usuario_id": u.usuario_id, "nome": u.nome, "org_id": u.org_id, "papeis": sorted(u.papeis),
                "interno": u.interno,
                "orgs": [{"org_id": o, "nome": est.orgs[o].nome,
                          "contratos": [c.contrato_id for c in est.contratos_da_org(o)]} for o in sorted(u.atende)]}

    @app.get("/api/eu")
    def eu(us=Depends(usuario)):
        return {**_quem(us[0]), "hoje": est.agora().isoformat()}

    # ---------------- workspace do cliente ----------------
    @app.get("/api/orgs/{org_id}/previa")
    def previa(org_id: str, competencia: str | None = None, us=Depends(usuario)):
        return _json(est.previa(us[0], org_visivel(us[0], org_id), competencia))

    @app.get("/api/orgs/{org_id}/lotes")
    def lotes(org_id: str, us=Depends(usuario)):
        org_visivel(us[0], org_id)
        rs = est.loja.todos("SELECT id, arquivo_nome, recebido_em, status, linhas_total, aceitas, rejeitadas, corrigidas,"
                            " placar_suspeita FROM lote WHERE org_id=? ORDER BY recebido_em DESC, id DESC", org_id)
        return [dict(r) for r in rs]

    @app.post("/api/orgs/{org_id}/lotes", status_code=201)
    async def enviar_lote(org_id: str, request: Request, arquivo: UploadFile = File(...),
                          idempotency_key: str | None = Header(default=None), us=Depends(exige("rh"))):
        u = us[0]
        if u.org_id != org_visivel(u, org_id):
            raise HTTPException(404, "não encontrado")
        conteudo = await arquivo.read()
        if len(conteudo) > 5_000_000:
            raise HTTPException(413, "arquivo maior que 5 MB")
        nome = arquivo.filename or "arquivo.csv"
        return await idempotente(request, u, idempotency_key, lambda: (201, est.receber_lote(u, nome, conteudo)),
                                 h=hashlib.sha256(nome.encode() + b"\0" + conteudo).hexdigest())

    @app.get("/api/lotes/{lote_id}")
    def lote(lote_id: str, us=Depends(usuario)):
        r = est.loja.um("SELECT org_id FROM lote WHERE id=?", lote_id)
        if r is None:
            raise HTTPException(404, "não encontrado")
        org_visivel(us[0], r["org_id"])
        out = est.resumo_lote(lote_id)
        return out if us[0].interno else _sem_internos(out)

    @app.get("/api/pendencias")
    def pendencias(status: Literal["aberta", "resolvida"] = "aberta", us=Depends(usuario)):
        out = est.pendencias(us[0], status)
        return out if us[0].interno else _sem_internos(out)

    @app.post("/api/pendencias/{pid}/corrigir")
    async def corrigir(pid: str, corpo: Correcao, request: Request,
                       idempotency_key: str | None = Header(default=None), us=Depends(exige("rh"))):
        def faz():
            r = est.corrigir(us[0], pid, corpo.model_dump())
            return (200 if r["ok"] else 422), (r if us[0].interno else _sem_internos(r))
        return await idempotente(request, us[0], idempotency_key, faz)

    @app.get("/api/orgs/{org_id}/divergencias")
    def divergencias(org_id: str, us=Depends(usuario)):
        return est.divergencias(org_visivel(us[0], org_id))

    @app.get("/api/orgs/{org_id}/notas")
    def notas(org_id: str, us=Depends(usuario)):
        out = est.notas_da_org(org_visivel(us[0], org_id))
        if not us[0].interno:      # proposta ainda não decidida é assunto interno
            for n in out:
                for k in ("ajustes_aplicados", "ajustes_da_competencia"):
                    n[k] = [a for a in n[k] if a["status"] in ("aprovado", "aplicado")]
        return {"notas": out, "pagamentos": None,
                "pagamentos_observacao": "FATO: o kit do case não traz pagamentos; a tela mostra só notas e ajustes"}

    @app.get("/api/orgs/{org_id}/contestacoes")
    def contestacoes(org_id: str, us=Depends(usuario)):
        org_visivel(us[0], org_id)
        rs = est.loja.todos("SELECT c.*, p.status AS situacao FROM contestacao c JOIN pendencia p ON p.id = c.pendencia_id"
                            " WHERE c.org_id=? ORDER BY c.criada_em DESC, c.id DESC", org_id)
        out = [dict(r) for r in rs]
        return out if us[0].interno else _sem_internos(out)

    @app.post("/api/contestacoes", status_code=201)
    async def contestar(corpo: Contestacao, request: Request, idempotency_key: str | None = Header(default=None),
                        us=Depends(exige("rh", "financeiro"))):
        u = us[0]

        def faz():
            v = est.visao(u, us[1])
            v.resolver(corpo.ref)                     # 404 se não existe ou não é da organização
            ref = v._de_opaca(corpo.ref) if corpo.ref.startswith("opaca:") else corpo.ref
            org = u.org_id
            if org not in est.rastreador().org_de(ref):
                raise LookupError(corpo.ref)
            agora = est.agora().isoformat()
            with est.loja.transacao() as con:
                pid = est.loja.proximo("pendencia", "PEN", con)
                cid = est.loja.proximo("contestacao", "CTS", con)
                con.execute("INSERT INTO pendencia VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                            (pid, org, "operacao", "contestacao", ref, f"Contestação de {est.orgs[org].nome}",
                             corpo.motivo, json.dumps({"contestacao": cid}), "aberta", agora, None, None))
                con.execute("INSERT INTO contestacao VALUES (?,?,?,?,?,?,?)",
                            (cid, org, ref, corpo.motivo, u.usuario_id, agora, pid))
            return 201, {"id": cid, "pendencia": pid, "ref": ref, "situacao": "aberta"}
        return await idempotente(request, u, idempotency_key, faz)

    # ---------------- memória de cálculo ----------------
    @app.get("/api/ref/{ref:path}")
    def resolver(ref: str, limite: int = 50, deslocamento: int = 0, us=Depends(usuario)):
        out = _json(est.visao(us[0], us[1]).resolver(ref, min(max(limite, 1), 200), max(deslocamento, 0)))
        if "R_corte" in out:
            linha = next(l for l in est.conciliacao.linhas if l.ref == ref)
            out["quantidades"] = est.quantidades_conciliadas(linha)
        return out if us[0].interno else _sem_internos(out)

    @app.get("/api/caminho/{ref:path}")
    def caminho(ref: str, vidas: int = 5, us=Depends(usuario)):
        out = _json(est.visao(us[0], us[1]).caminho(ref, min(max(vidas, 1), 50)))
        return out if us[0].interno else _sem_internos(out)

    @app.get("/api/agente/ref/{ref:path}")
    def para_agente(ref: str, us=Depends(usuario)):
        """O que o agente vê de uma ref (revisão do D3, ponto 12): allowlist por tipo, sem CNPJ e SEM vidas.
        Antes as vidas saíam com referência opaca; pseudônimo ainda é dado pessoal, então agora saem só as
        contagens. Pessoa e evento não saem nem opacos (403)."""
        from billing.saida_agente import TipoNaoAgregado, filtrar_agregado
        v = est.visao(us[0], us[1])
        try:
            return _json(filtrar_agregado(_json(v.resolver(ref, limite=1))))
        except TipoNaoAgregado as e:
            raise HTTPException(403, str(e))

    # ---------------- Studio (Medipreço) ----------------
    def _contrato_visivel(u: Usuario, contrato_id: str):
        c = est.por_contrato.get(contrato_id)
        if c is None or org_id_do_contrato(contrato_id) not in u.atende:
            raise HTTPException(404, "não encontrado")
        return c

    def _fechamento_dict(f) -> dict:
        d = f.model_dump(mode="json")
        d["ref"] = f.ref
        return d

    def _ajuste_dict(a) -> dict:
        d = a.model_dump(mode="json")
        d["ref"] = a.ref
        return d

    @app.get("/api/studio/fechamentos/janela/{contrato_id}/{competencia}")
    def studio_janela(contrato_id: str, competencia: str, us=Depends(interno)):
        c = _contrato_visivel(us[0], contrato_id)
        j = janela(c, competencia)
        return {**j.model_dump(mode="json"), "aberta": est.agora() >= j.abre_em,
                "bloqueios": est.bloqueios_de_fechamento(contrato_id, competencia)}

    @app.post("/api/studio/lotes/{lid}/liberar")
    async def liberar_lote(lid: str, corpo: Liberacao, request: Request,
                           idempotency_key: str | None = Header(default=None), us=Depends(exige("operacao"))):
        l = est.loja.um("SELECT org_id FROM lote WHERE id=?", lid)
        if l is None or l["org_id"] not in us[0].atende:
            raise HTTPException(404, "não encontrado")

        def faz():
            try:
                return 200, est.liberar_quarentena(us[0], lid, corpo.motivo)
            except ValueError as e:
                return 409, {"detail": str(e)}
        return await idempotente(request, us[0], idempotency_key, faz)

    # ---------------- faturamento (revisão do D3, ponto 2) ----------------
    def _fatura_visivel(u: Usuario, fid: str) -> dict:
        if est.fat is None:
            raise HTTPException(404, "não encontrado")
        fa = est.fat.obter(fid)
        if org_id_do_contrato(fa["contrato_id"]) not in u.atende:
            raise LookupError(fid)
        return fa

    @app.get("/api/orgs/{org_id}/faturas")
    def faturas_org(org_id: str, us=Depends(usuario)):
        out = est.faturas_da_org(org_visivel(us[0], org_id))
        return out if us[0].interno else [_sem_internos({k: v for k, v in f.items() if k != "emitida_por"}) for f in out]

    @app.get("/api/studio/faturas")
    def studio_faturas(us=Depends(interno)):
        return [f for o in sorted(us[0].atende) for f in est.faturas_da_org(o)]

    @app.post("/api/studio/faturas", status_code=201)
    async def emitir_faturas(corpo: EmissaoFatura, request: Request,
                             idempotency_key: str | None = Header(default=None), us=Depends(exige("operacao"))):
        _fechamento_visivel(us[0], corpo.fechamento_id)
        if est.fat is None:
            raise HTTPException(503, "emissão sem adaptador real configurado")

        def faz():
            try:
                return 201, est.emitir_faturas(us[0], corpo.fechamento_id)
            except ValueError as e:
                return 409, {"detail": str(e)}
        return await idempotente(request, us[0], idempotency_key, faz)

    @app.post("/api/studio/faturas/{fid}/simular-pagamento")
    async def simular_pagamento(fid: str, corpo: PagamentoSimulado, request: Request,
                                idempotency_key: str | None = Header(default=None), us=Depends(exige("operacao"))):
        _fatura_visivel(us[0], fid)
        return await idempotente(request, us[0], idempotency_key,
                                 lambda: (200, est.simular_pagamento(us[0], fid, corpo.cenario)))

    @app.get("/api/studio/simulador/{contrato_id}")
    def studio_simulador(contrato_id: str, de: int = 4900, ate: int = 6000, passo: int = 50,
                         extras: str = "", us=Depends(interno)):
        """Simulação comercial (revisão do D3, ponto 1): só quantidades; preços e leituras vêm do contrato."""
        c = est.por_contrato.get(contrato_id)
        if c is None or org_id_do_contrato(contrato_id) not in us[0].atende:
            raise HTTPException(404, "não encontrado")
        try:
            qs = [int(x) for x in extras.split(",") if x.strip()]
            return simular(c, de, ate, passo, qs).model_dump(mode="json")
        except SemFaixa as e:
            raise HTTPException(422, str(e))
        except ValueError as e:
            raise HTTPException(422, str(e))

    @app.get("/api/studio/conciliacao")
    def studio_conciliacao(org_id: str | None = None, us=Depends(interno)):
        orgs = [org_visivel(us[0], org_id)] if org_id else sorted(us[0].atende)
        return {o: est.divergencias(o) for o in orgs}

    @app.get("/api/studio/fechamentos")
    def studio_fechamentos(contrato_id: str | None = None, us=Depends(interno)):
        rs = est.repo.todos("SELECT id FROM fechamento ORDER BY contrato_id, competencia, versao")
        out = []
        for r in rs:
            f = est.fech.obter(r["id"])
            if org_id_do_contrato(f.contrato_id) in us[0].atende and contrato_id in (None, f.contrato_id):
                out.append(_fechamento_dict(f))
        return out

    @app.post("/api/studio/fechamentos", status_code=201)
    async def propor_fechamento(corpo: PropostaFechamento, request: Request,
                                idempotency_key: str | None = Header(default=None), us=Depends(exige("operacao"))):
        u = us[0]
        c = _contrato_visivel(u, corpo.contrato_id)
        for nome, valor in (corpo.hipoteses or {}).items():
            prm = c.params.get(nome)
            if prm is None or prm.status != "hipotese" or (valor != prm.valor and valor not in (prm.alternativas or [])):
                raise HTTPException(422, f"{nome}: só vale trocar hipótese por alternativa documentada no contrato")

        def faz():
            f = est.fech.propor(c.contrato_id, c.versao, corpo.competencia, est.agora(), est.base(), u.usuario_id,
                                corpo.hipoteses or None, corpo.motivo)
            return 201, _fechamento_dict(f)
        return await idempotente(request, u, idempotency_key, faz)

    def _fechamento_visivel(u: Usuario, fid: str):
        f = est.fech.obter(fid)
        if org_id_do_contrato(f.contrato_id) not in u.atende:
            raise LookupError(fid)
        return f

    @app.post("/api/studio/fechamentos/{fid}/aprovar")
    async def aprovar_fechamento(fid: str, corpo: Aprovacao, request: Request,
                                 idempotency_key: str | None = Header(default=None), us=Depends(exige("aprovador"))):
        _fechamento_visivel(us[0], fid)
        return await idempotente(request, us[0], idempotency_key, lambda: (
            200, _fechamento_dict(est.fech.aprovar(fid, us[0].usuario_id, corpo.hipoteses_assinadas))))

    @app.get("/api/studio/ajustes")
    def studio_ajustes(contrato_id: str | None = None, us=Depends(interno)):
        out = []
        for a in est.aj.listar(contrato_id, status=("proposto", "aprovado", "aplicado", "rejeitado")):
            if org_id_do_contrato(a.contrato_id) in us[0].atende:
                out.append(_ajuste_dict(a))
        return out

    @app.post("/api/studio/ajustes/conciliacao", status_code=201)
    async def ajuste_conciliacao(corpo: AjusteDaConciliacao, request: Request,
                                 idempotency_key: str | None = Header(default=None), us=Depends(exige("operacao"))):
        u = us[0]
        linha = next((l for l in est.conciliacao.linhas
                      if l.nota.nota_id == corpo.nota_id and l.nota.chave == corpo.chave
                      and est.indice.por_cliente.get(l.nota.cliente) in u.atende), None)
        if linha is None:
            raise HTTPException(404, "não encontrado")
        return await idempotente(request, u, idempotency_key, lambda: (
            201, _ajuste_dict(est.aj.propor_da_conciliacao(linha, corpo.componente, u.usuario_id))))

    @app.post("/api/studio/ajustes/retroativo", status_code=201)
    async def ajuste_retroativo(corpo: AjusteRetroativo, request: Request,
                                idempotency_key: str | None = Header(default=None), us=Depends(exige("operacao"))):
        u = us[0]
        _fechamento_visivel(u, corpo.fechamento_id)

        def faz():
            a = est.aj.propor_retroativo(corpo.fechamento_id, est.agora(), est.base(), u.usuario_id)
            if a is None:
                return 200, {"ajuste": None, "mensagem": "nada novo desde o fechamento: nenhum ajuste a propor"}
            return 201, {"ajuste": _ajuste_dict(a)}
        return await idempotente(request, u, idempotency_key, faz)

    def _ajuste_visivel(u: Usuario, aid: str):
        a = est.aj.obter(aid)
        if org_id_do_contrato(a.contrato_id) not in u.atende:
            raise LookupError(aid)
        return a

    @app.post("/api/studio/ajustes/{aid}/aprovar")
    async def aprovar_ajuste(aid: str, corpo: Aprovacao, request: Request,
                             idempotency_key: str | None = Header(default=None), us=Depends(exige("aprovador"))):
        _ajuste_visivel(us[0], aid)
        return await idempotente(request, us[0], idempotency_key, lambda: (
            200, _ajuste_dict(est.aj.aprovar(aid, us[0].usuario_id, corpo.hipoteses_assinadas))))

    @app.post("/api/studio/ajustes/{aid}/rejeitar")
    async def rejeitar_ajuste(aid: str, corpo: Rejeicao, request: Request,
                              idempotency_key: str | None = Header(default=None), us=Depends(exige("aprovador"))):
        _ajuste_visivel(us[0], aid)
        return await idempotente(request, us[0], idempotency_key, lambda: (
            200, _ajuste_dict(est.aj.rejeitar(aid, us[0].usuario_id, corpo.motivo))))

    @app.post("/api/studio/ajustes/{aid}/aplicar")
    async def aplicar_ajuste(aid: str, corpo: Aplicacao, request: Request,
                             idempotency_key: str | None = Header(default=None), us=Depends(exige("operacao"))):
        _ajuste_visivel(us[0], aid)
        return await idempotente(request, us[0], idempotency_key, lambda: (
            200, _ajuste_dict(est.aj.aplicar(aid, corpo.nota_id, corpo.competencia_destino))))

    # ---------------- agente operacional (D4) ----------------
    def _conflito(fn):
        def faz():
            try:
                return fn()
            except ValueError as e:
                return 409, {"detail": str(e)}
        return faz

    @app.get("/api/conversas")
    def conversas(org_id: str | None = None, us=Depends(usuario)):
        if org_id is not None:
            org_visivel(us[0], org_id)
        return ag.conversas(us[0], org_id)

    @app.get("/api/conversas/{cid}")
    def conversa(cid: str, us=Depends(usuario)):
        return _json(ag.conversa(us[0], cid))

    @app.post("/api/conversas", status_code=201)
    async def nova_conversa(corpo: MensagemRH, request: Request, idempotency_key: str | None = Header(default=None),
                            us=Depends(exige("rh", "financeiro"))):
        return await idempotente(request, us[0], idempotency_key, _conflito(lambda: (201, ag.nova_conversa(us[0], corpo.texto))))

    @app.post("/api/conversas/{cid}/mensagens")
    async def mensagem_rh(cid: str, corpo: MensagemRH, request: Request,
                          idempotency_key: str | None = Header(default=None), us=Depends(exige("rh", "financeiro"))):
        ag.conversa_visivel(us[0], cid)
        return await idempotente(request, us[0], idempotency_key,
                                 _conflito(lambda: (200, ag.receber_mensagem(us[0], cid, corpo.texto))))

    @app.post("/api/studio/conversas/{cid}/responder")
    async def responder(cid: str, corpo: RespostaOperacao, request: Request,
                        idempotency_key: str | None = Header(default=None), us=Depends(exige("operacao"))):
        ag.conversa_visivel(us[0], cid)
        return await idempotente(request, us[0], idempotency_key,
                                 _conflito(lambda: (200, ag.responder(us[0], cid, corpo.texto, corpo.encerrar))))

    @app.get("/api/atividades")
    def atividades(status: Literal["aberta", "concluida", "cancelada"] = "aberta", us=Depends(usuario)):
        return ag.atividades(us[0], status)

    @app.get("/api/trilha/{cadeia:path}")
    def trilha(cadeia: str, us=Depends(usuario)):
        return ag.trilha(us[0], cadeia)

    @app.get("/api/studio/operacoes")
    def operacoes(status: str | None = None, us=Depends(interno)):
        return ag.r.propostas(set(us[0].atende), tuple(status.split(",")) if status else None)

    @app.get("/api/studio/operacoes/{pid}")
    def operacao(pid: str, us=Depends(interno)):
        return ag.proposta(us[0], pid)

    @app.post("/api/studio/operacoes/{pid}/solicitar")
    async def solicitar(pid: str, request: Request, idempotency_key: str | None = Header(default=None),
                        us=Depends(exige("operacao"))):
        ag._proposta(us[0], pid)
        return await idempotente(request, us[0], idempotency_key, _conflito(lambda: (200, ag.solicitar(us[0], pid))))

    @app.post("/api/studio/operacoes/{pid}/aprovar")
    async def aprovar_operacao(pid: str, corpo: Decisao, request: Request,
                               idempotency_key: str | None = Header(default=None), us=Depends(exige("aprovador"))):
        ag._proposta(us[0], pid)
        return await idempotente(request, us[0], idempotency_key,
                                 _conflito(lambda: (200, ag.decidir(us[0], pid, True, corpo.motivo))))

    @app.post("/api/studio/operacoes/{pid}/rejeitar")
    async def rejeitar_operacao(pid: str, corpo: Decisao, request: Request,
                                idempotency_key: str | None = Header(default=None), us=Depends(exige("aprovador"))):
        ag._proposta(us[0], pid)
        return await idempotente(request, us[0], idempotency_key,
                                 _conflito(lambda: (200, ag.decidir(us[0], pid, False, corpo.motivo))))

    @app.get("/api/studio/agente/metricas")
    def metricas(us=Depends(interno)):
        return ag.r.metricas(set(us[0].atende))

    @app.get("/api/studio/agente/chamadas")
    def chamadas(limite: int = 100, us=Depends(interno)):
        rs = [r for r in ag.r.todos("SELECT * FROM agente_chamada ORDER BY id DESC") if r["org_id"] in us[0].atende]
        for r in rs[:limite]:
            r["entrada"], r["resultado"] = json.loads(r["entrada"]), json.loads(r["resultado"])
            if r["resultado"].get("tokens_indisponiveis"):
                r["tokens_entrada"] = r["tokens_saida"] = None
            r["custo_usd"] = r["custo_usd"] or None
        return rs[:limite]

    @app.post("/api/studio/agente/tick")
    async def tick(request: Request, idempotency_key: str | None = Header(default=None), us=Depends(exige("operacao"))):
        """O agendador chama o tick sozinho; aqui a operação pode disparar o relógio à mão (mesmo arrendamento)."""
        return await idempotente(request, us[0], idempotency_key, lambda: (200, agendador.uma_vez("manual")))

    @app.get("/api/studio/agente/agendador")
    def agendador_status(us=Depends(interno)):
        return agendador.status()

    # ---------------- portal (export estático do Next.js) ----------------
    if PORTAL.is_dir():
        app.mount("/_next", StaticFiles(directory=PORTAL / "_next"), name="next")

        @app.get("/{caminho:path}", include_in_schema=False)
        def portal(caminho: str):
            if caminho.startswith("api/"):
                raise HTTPException(404, "não encontrado")
            alvo = (PORTAL / caminho).resolve()
            if PORTAL.resolve() not in alvo.parents and alvo != PORTAL.resolve():
                raise HTTPException(404, "não encontrado")
            for c in (alvo, alvo.with_suffix(".html"), alvo / "index.html"):
                if c.is_file():
                    return FileResponse(c)
            return FileResponse(PORTAL / "index.html")

    return app


def __getattr__(nome: str):
    # `uvicorn api.app:app` cria o app só quando pedido (os testes usam criar_app com fixtures)
    if nome == "app":
        global app
        # MEDIPRECO_DADOS aponta para outra pasta de estado (o CI usa uma pasta temporária, limpa e isolada)
        pasta = os.environ.get("MEDIPRECO_DADOS") or Path(__file__).resolve().parents[1] / "dados" / "workspace"
        # o agendador do agente liga por padrão quando a API sobe de verdade (0 desliga)
        app = criar_app(pasta=Path(pasta), agendador_segundos=float(os.environ.get("MEDIPRECO_AGENDADOR_SEGUNDOS", "60")))
        return app
    raise AttributeError(nome)
