"""Identidade e papéis (revisão do D2, ponto 3).

Quem propõe, aprova ou envia vem SEMPRE do token assinado, nunca do corpo da requisição. O token carrega só o
usuário e a validade; organizações e papéis vêm do cadastro do servidor, então um token não se promove sozinho.

DECISÃO D3-1: em dev e teste o login é por nome de usuário do cadastro de demonstração (sem senha), para a
banca navegar como cada papel. Em produção essa rota não existe; o login viria de SSO (HIPÓTESE: a Medipreço
tem um provedor de identidade). O formato do token (HMAC-SHA256 sobre JSON) é o mesmo nos dois casos.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta

from billing import config
from billing.acesso import ORG_MEDIPRECO, Escopo

PAPEIS_CLIENTE = {"rh", "financeiro"}
PAPEIS_MEDIPRECO = {"operacao", "aprovador"}


@dataclass(frozen=True)
class Usuario:
    usuario_id: str
    nome: str
    org_id: str                     # organização a que a pessoa pertence
    papeis: frozenset[str]
    atende: frozenset[str]          # organizações que pode ler (cliente: só a própria; Medipreço: lista explícita)

    @property
    def interno(self) -> bool:
        return self.org_id == ORG_MEDIPRECO

    def escopo(self, sessao: str = "") -> Escopo:
        return Escopo(self.usuario_id, self.atende, sessao=sessao, papeis=self.papeis)


def cadastro_demo(orgs: dict) -> dict[str, Usuario]:
    """Usuários de demonstração. Nomes fictícios; nenhum dado real."""
    u: dict[str, Usuario] = {}
    for oid, o in orgs.items():
        slug = oid.removeprefix("ORG-").lower()
        u[f"rh.{slug}"] = Usuario(f"rh.{slug}", f"RH {o.nome}", oid, frozenset({"rh"}), frozenset({oid}))
        u[f"fin.{slug}"] = Usuario(f"fin.{slug}", f"Financeiro {o.nome}", oid, frozenset({"financeiro"}), frozenset({oid}))
    todas = frozenset(orgs)
    u["op.ana"] = Usuario("op.ana", "Ana (operação)", ORG_MEDIPRECO, frozenset({"operacao"}), todas)
    u["aprov.bia"] = Usuario("aprov.bia", "Bia (aprovação)", ORG_MEDIPRECO, frozenset({"aprovador"}), todas)
    u["op.caio"] = Usuario("op.caio", "Caio (operação, carteira parcial)", ORG_MEDIPRECO, frozenset({"operacao"}),
                           frozenset(o for o in ("ORG-AURORA", "ORG-BRAVO") if o in orgs))
    return u


class TokenInvalido(PermissionError):
    pass


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def emitir(usuario_id: str, agora: datetime, validade: timedelta = timedelta(hours=8)) -> str:
    corpo = _b64(json.dumps({"sub": usuario_id, "exp": (agora + validade).isoformat(), "sid": secrets.token_hex(8)},
                            separators=(",", ":")).encode())
    sig = hmac.new(config.segredo("segredo_tokens"), corpo.encode(), hashlib.sha256).digest()
    return f"{corpo}.{_b64(sig)}"


def conferir(token: str, agora: datetime) -> dict:
    try:
        corpo, sig = token.split(".")
        esperado = hmac.new(config.segredo("segredo_tokens"), corpo.encode(), hashlib.sha256).digest()
        if not hmac.compare_digest(esperado, _unb64(sig)):
            raise TokenInvalido("assinatura inválida")
        dados = json.loads(_unb64(corpo))
    except TokenInvalido:
        raise
    except Exception:  # noqa: BLE001
        raise TokenInvalido("token malformado") from None
    if datetime.fromisoformat(dados["exp"]) <= agora:
        raise TokenInvalido("token expirado")
    return dados
