"""Portão da demonstração na nuvem (D6).

Em `dev` o login é só escolher um usuário de demonstração (decisão D3-1) e em `producao` não há login nenhum
(SSO do cliente é hipótese em aberto). Para publicar a demo numa URL pública sem abrir os dados pseudonimizados
(LGPD: pseudônimo é dado pessoal) para quem achar a URL, a API ganha um portão opcional, ligado só quando
`MEDIPRECO_PORTAO_SENHA` está no ambiente. Sem a variável (local, testes, CI), nada muda.

Como funciona:
- Páginas do portal: HTTP Basic (usuário `MEDIPRECO_PORTAO_USUARIO`, padrão `medipreco`). Quem passa recebe um
  cookie HttpOnly com um HMAC da senha (não a senha), porque o portal manda o próprio token em
  `Authorization: Bearer` e o navegador não repete o Basic nessas chamadas.
- Rotas `/api/*`: exigem o cookie, ou o cabeçalho `X-Medipreco-Portao` com a senha (scripts de contrato).
- Fora do portão: `/api/saude` (verificação de saúde da hospedagem) e `/api/ferramentas/*`, que já exigem a
  chave do Gateway e o bilhete do turno.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response

COOKIE = "medipreco_portao"
CABECALHO = "x-medipreco-portao"
LIVRES = ("/api/saude", "/api/ferramentas/")
TAMANHO_MINIMO = 16


class PortaoMalConfigurado(RuntimeError):
    pass


def _senha() -> str | None:
    s = os.environ.get("MEDIPRECO_PORTAO_SENHA") or None
    if s is not None and len(s) < TAMANHO_MINIMO:
        raise PortaoMalConfigurado(f"MEDIPRECO_PORTAO_SENHA precisa de pelo menos {TAMANHO_MINIMO} caracteres")
    return s


def valor_do_cookie(senha: str) -> str:
    return hmac.new(senha.encode(), b"medipreco-portao-v1", hashlib.sha256).hexdigest()


def _basic_ok(cabecalho: str, usuario: str, senha: str) -> bool:
    if not cabecalho.lower().startswith("basic "):
        return False
    try:
        u, _, s = base64.b64decode(cabecalho[6:].strip()).decode().partition(":")
    except (ValueError, UnicodeDecodeError):
        return False
    return _igual(u, usuario) & _igual(s, senha)


def _igual(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode("utf-8", "surrogateescape"), b.encode("utf-8", "surrogateescape"))


def registrar(app: FastAPI) -> bool:
    senha = _senha()
    if senha is None:
        return False
    usuario = os.environ.get("MEDIPRECO_PORTAO_USUARIO", "medipreco")
    cookie_ok = valor_do_cookie(senha)

    @app.middleware("http")
    async def portao(req: Request, seguir):
        caminho = req.url.path
        if caminho == LIVRES[0] or caminho.startswith(LIVRES[1]):
            return await seguir(req)
        if _igual(req.cookies.get(COOKIE, ""), cookie_ok) or _igual(req.headers.get(CABECALHO, ""), senha):
            return await seguir(req)
        if caminho.startswith("/api/"):
            return JSONResponse({"detail": "portão da demonstração: abra o portal primeiro"}, status_code=401)
        if not _basic_ok(req.headers.get("authorization", ""), usuario, senha):
            return Response("Demonstração protegida.", status_code=401,
                            headers={"WWW-Authenticate": 'Basic realm="Medipreco demo", charset="UTF-8"'})
        resp = await seguir(req)
        resp.set_cookie(COOKIE, cookie_ok, httponly=True, secure=req.url.scheme == "https"
                        or req.headers.get("x-forwarded-proto") == "https", samesite="strict", max_age=12 * 3600)
        return resp

    return True
