"""Configuração vinda de fora do código (variáveis de ambiente).

MEDIPRECO_AMBIENTE: teste | dev | producao (padrão: dev).
- teste: segredos fixos e conhecidos, para os testes serem reproduzíveis. Nunca fora da suíte de testes.
- dev: sem segredo configurado, cada processo sorteia o seu (referências opacas e tokens não sobrevivem a um restart).
- producao: segredo ausente ou curto (< 32 bytes) é erro na subida, não um padrão silencioso.

MEDIPRECO_SAL_OPACO: sal do HMAC das referências opacas (D2-3).
MEDIPRECO_SEGREDO_TOKENS: chave que assina os tokens de sessão da API (D3).
MEDIPRECO_SEGREDO_SELO: chave que sela os resultados do Billing Core antes de virarem ajuste.
"""
from __future__ import annotations

import os
import secrets
from functools import lru_cache


class ConfiguracaoAusente(RuntimeError):
    pass


AMBIENTES = ("teste", "dev", "producao")


def ambiente() -> str:
    a = os.environ.get("MEDIPRECO_AMBIENTE", "dev")
    if a not in AMBIENTES:
        raise ConfiguracaoAusente(f"MEDIPRECO_AMBIENTE={a!r}; use um de {AMBIENTES}")
    return a


@lru_cache(maxsize=None)
def _sorteado(nome: str) -> bytes:
    return secrets.token_bytes(32)


def segredo(nome: str) -> bytes:
    """Lê `MEDIPRECO_<NOME>`. Só o ambiente de teste tem valor fixo."""
    var = f"MEDIPRECO_{nome.upper()}"
    v = os.environ.get(var)
    amb = ambiente()
    if v:
        b = v.encode()
        if amb == "producao" and len(b) < 32:
            raise ConfiguracaoAusente(f"{var} precisa de pelo menos 32 bytes em produção")
        return b
    if amb == "teste":
        return f"segredo-de-teste-{nome}".encode()
    if amb == "dev":
        return _sorteado(nome)
    raise ConfiguracaoAusente(f"{var} não configurado (obrigatório em {amb})")


def sal_opaco() -> bytes:
    return segredo("sal_opaco")
