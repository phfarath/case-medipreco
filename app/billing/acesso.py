"""Organizações e escopo de acesso (revisão do PH, ponto 2).

Uma organização é um cliente: os CNPJs e os contratos dele. A equipe da Medipreço recebe a lista explícita das
organizações que atende; não existe "acesso a tudo" implícito. Toda leitura de referência passa por um Escopo.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from pydantic import BaseModel

from .core.contratos import ContratoVersao

ORG_MEDIPRECO = "ORG-MEDIPRECO"


class Organizacao(BaseModel):
    org_id: str
    nome: str
    cnpjs: list[str]
    contratos: list[str]


def org_id_do_contrato(contrato_id: str) -> str:
    return "ORG-" + contrato_id.removeprefix("CT-")


def organizacoes(contratos) -> dict[str, Organizacao]:
    vs = contratos.values() if isinstance(contratos, dict) else contratos
    out: dict[str, Organizacao] = {}
    for c in vs:
        oid = org_id_do_contrato(c.contrato_id)
        o = out.setdefault(oid, Organizacao(org_id=oid, nome=c.cliente, cnpjs=[], contratos=[]))
        o.cnpjs = sorted(set(o.cnpjs) | set(c.cnpjs))
        if c.contrato_id not in o.contratos:
            o.contratos.append(c.contrato_id)
    return out


class Indice:
    """De qualquer chave de negócio (cliente, CNPJ, contrato) para a organização dona."""

    def __init__(self, contratos):
        self.orgs = organizacoes(contratos)
        self.por_cnpj = {cn: o.org_id for o in self.orgs.values() for cn in o.cnpjs}
        self.por_cliente = {o.nome: o.org_id for o in self.orgs.values()}
        self.por_contrato = {ct: o.org_id for o in self.orgs.values() for ct in o.contratos}


@dataclass(frozen=True)
class Escopo:
    """Quem está lendo e o que pode ver. `sessao` delimita as referências opacas (ex.: uma conversa do agente)."""
    usuario_id: str
    orgs: frozenset[str]
    sessao: str = ""
    papeis: frozenset[str] = field(default_factory=frozenset)

    def permite(self, org_id: str | None) -> bool:
        return org_id is not None and org_id in self.orgs

    @property
    def chave_opaca(self) -> str:
        return ",".join(sorted(self.orgs)) + "#" + self.sessao
