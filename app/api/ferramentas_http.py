"""Ferramentas de leitura do agente expostas por HTTP para o AgentCore Gateway (D6).

O Gateway transforma este OpenAPI em ferramentas MCP (`<alvo>___<operationId>`). O Runtime chama o Gateway; o
Gateway chama estas rotas com a chave de API guardada no AgentCore Identity. Duas travas, independentes:

1. `X-Medipreco-Chave-Ferramentas`: prova que quem chama é o Gateway. Sem `MEDIPRECO_CHAVE_FERRAMENTAS` no ambiente
   as rotas nem existem (404): no modo local elas ficam desligadas.
2. `bilhete`: a FastAPI emite um por turno (HMAC, 5 minutos) com a organização e a conversa. A organização vem SÓ
   do bilhete; o Runtime não consegue pedir dados de outra org trocando um argumento.

Só leitura e só agregados: as mesmas quatro ferramentas do D4, a mesma varredura de pseudônimos na saída
(LGPD: pseudônimo é dado pessoal) e, a mais, CNPJ. Cada chamada fica no registro operacional (workflow
`aws_agentcore_gateway`), com latência e fatos devolvidos.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
from datetime import datetime, timedelta
from typing import Any

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from billing import config
from billing.saida_agente import _EM_CLARO, _PSEUDONIMO, VazamentoNaSaida

from .turno import saida_json

VALIDADE_BILHETE = timedelta(minutes=5)
CABECALHO_CHAVE = "X-Medipreco-Chave-Ferramentas"
_CNPJ = re.compile(r"\b\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2}\b")
COMPETENCIA = r"^20\d\d-(0[1-9]|1[0-2])$"


class BilheteInvalido(PermissionError):
    pass


class Bilhetes:
    """Bilhete de turno: base64url(json) + "." + HMAC-SHA256. Sem estado no servidor; expira em 5 minutos."""

    def __init__(self, segredo: bytes | None = None):
        self._segredo = segredo

    @property
    def segredo(self) -> bytes:
        return self._segredo or config.segredo("segredo_bilhete")

    def _assinar(self, corpo: bytes) -> str:
        return hmac.new(self.segredo, corpo, hashlib.sha256).hexdigest()

    def emitir(self, org: str, conversa: str, agora: datetime) -> str:
        corpo = json.dumps({"org": org, "conversa": conversa, "exp": (agora + VALIDADE_BILHETE).isoformat(),
                            "nonce": secrets.token_hex(8)}, separators=(",", ":")).encode()
        b = base64.urlsafe_b64encode(corpo).decode().rstrip("=")
        return f"{b}.{self._assinar(corpo)}"

    def conferir(self, bilhete: str, agora: datetime) -> dict:
        try:
            b, assinatura = bilhete.split(".", 1)
            corpo = base64.urlsafe_b64decode(b + "=" * (-len(b) % 4))
        except (ValueError, TypeError) as ex:
            raise BilheteInvalido("bilhete malformado") from ex
        if not hmac.compare_digest(self._assinar(corpo), assinatura):
            raise BilheteInvalido("assinatura")
        d = json.loads(corpo)
        if datetime.fromisoformat(d["exp"]) < agora:
            raise BilheteInvalido("expirado")
        return d


# --------------------------------------------------------------------------------------------- corpos (extra=forbid)
class _Base(BaseModel):
    model_config = ConfigDict(extra="forbid")
    bilhete: str = Field(min_length=20, max_length=600)


class PedidoPrevia(_Base):
    pass


class PedidoPendencias(_Base):
    pass


class PedidoStatusLote(_Base):
    lote_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_.\-]{1,80}$")


class PedidoExplicar(_Base):
    nota_id: str | None = Field(default=None, pattern=r"^NF-[0-9]{1,12}$")
    competencia: str | None = Field(default=None, pattern=COMPETENCIA)
    contagem_cliente: int | None = Field(default=None, ge=0, le=10_000_000)


def varrer(carga: dict) -> dict:
    """Última barreira antes de sair para a nuvem: nada de pseudônimo de pessoa/evento nem CNPJ."""
    texto = json.dumps(carga, ensure_ascii=False, default=str)
    if _PSEUDONIMO.search(texto) or _EM_CLARO.search(texto) or _CNPJ.search(texto):
        raise VazamentoNaSaida("dado identificável na saída de ferramenta para o AgentCore")
    return carga


def chave_configurada() -> str | None:
    return os.environ.get("MEDIPRECO_CHAVE_FERRAMENTAS") or None


def registrar(app: FastAPI, est: Any, ag: Any, bilhetes: Bilhetes) -> bool:
    """Liga as rotas só se a chave estiver no ambiente na criação da app. Sem ela (modo local), elas não existem."""
    if chave_configurada() is None:
        return False

    def autorizar(chave: str | None, bilhete: str) -> dict:
        esperada = chave_configurada()
        if esperada is None:
            raise HTTPException(404, "não encontrado")              # modo local: as rotas não existem
        if not chave or not hmac.compare_digest(chave.encode(), esperada.encode()):
            raise HTTPException(401, "chave de ferramentas inválida")
        try:
            return bilhetes.conferir(bilhete, est.agora())
        except BilheteInvalido as ex:
            raise HTTPException(401, f"bilhete inválido: {ex}") from None

    def executar(nome: str, b: dict, entrada: dict, fn) -> dict:
        s = ag._ferramenta(b["org"], nome, fn, entrada, b["conversa"], "aws_agentcore_gateway")
        return varrer(saida_json(s.dados, s.fatos, s.relacoes))

    cab = Header(default=None, alias=CABECALHO_CHAVE)

    @app.post("/api/ferramentas/previa", operation_id="previa", include_in_schema=False)
    def previa(p: PedidoPrevia, chave: str | None = cab) -> dict:
        b = autorizar(chave, p.bilhete)
        return executar("previa", b, {}, lambda: ag.f.previa(b["org"]))

    @app.post("/api/ferramentas/pendencias", operation_id="pendencias", include_in_schema=False)
    def pendencias(p: PedidoPendencias, chave: str | None = cab) -> dict:
        b = autorizar(chave, p.bilhete)
        return executar("pendencias", b, {}, lambda: ag.f.pendencias(b["org"]))

    @app.post("/api/ferramentas/status_lote", operation_id="status_lote", include_in_schema=False)
    def status_lote(p: PedidoStatusLote, chave: str | None = cab) -> dict:
        b = autorizar(chave, p.bilhete)
        return executar("status_lote", b, {"lote": p.lote_id}, lambda: ag.f.status_lote(b["org"], p.lote_id))

    @app.post("/api/ferramentas/explicar_contagem", operation_id="explicar_contagem", include_in_schema=False)
    def explicar_contagem(p: PedidoExplicar, chave: str | None = cab) -> dict:
        b = autorizar(chave, p.bilhete)
        args = p.model_dump(exclude={"bilhete"}, exclude_none=True)
        return executar("explicar_contagem", b, args, lambda: ag.f.explicar_contagem(b["org"], **args))

    return True


# --------------------------------------------------------------------------------------------- OpenAPI do alvo
def _op(op_id: str, resumo: str, props: dict, obrigatorios: list[str]) -> dict:
    corpo = {"type": "object", "additionalProperties": False,
             "properties": {"bilhete": {"type": "string", "description": "Bilhete do turno, repassado sem mudança."},
                            **props},
             "required": ["bilhete", *obrigatorios]}
    return {"post": {"operationId": op_id, "summary": resumo,
                     "requestBody": {"required": True, "content": {"application/json": {"schema": corpo}}},
                     "responses": {"200": {"description": "Dados agregados, fatos e relações.",
                                           "content": {"application/json": {"schema": {"type": "object"}}}},
                                   "401": {"description": "Chave ou bilhete inválido."},
                                   "404": {"description": "Não encontrado."}}}}


def openapi_ferramentas(url_publica: str) -> dict:
    """Esquema que o GatewayTarget recebe (OpenAPI 3.0, sem oneOf/anyOf/allOf, só application/json).

    Escrito à mão, e não gerado pela FastAPI, para controlar exatamente o que vira ferramenta. Um teste confere
    que cada operação aponta para uma rota que existe e que os campos batem com os modelos pydantic."""
    comp = {"type": "string", "pattern": COMPETENCIA, "description": "Competência AAAA-MM. Sem ela, a última nota."}
    return {
        "openapi": "3.0.3",
        "info": {"title": "Medipreço: ferramentas de leitura do agente", "version": "1.0.0"},
        "servers": [{"url": url_publica.rstrip("/")}],
        "paths": {
            "/api/ferramentas/previa": _op("previa", "Prévia da competência aberta: total e vidas confirmados.", {}, []),
            "/api/ferramentas/pendencias": _op("pendencias", "Pendências que bloqueiam o fechamento.", {}, []),
            "/api/ferramentas/status_lote": _op(
                "status_lote", "Situação de um lote recebido e o impacto dele na prévia.",
                {"lote_id": {"type": "string", "pattern": r"^[A-Za-z0-9_.\-]{1,80}$"}}, []),
            "/api/ferramentas/explicar_contagem": _op(
                "explicar_contagem", "Por que a nota cobrou N vidas, comparando com a contagem que o RH informou.",
                {"nota_id": {"type": "string", "pattern": "^NF-[0-9]{1,12}$"}, "competencia": comp, "contagem_cliente": {"type": "integer", "minimum": 0, "maximum": 10000000}}, []),
        },
    }
