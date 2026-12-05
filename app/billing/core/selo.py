"""Selo de origem dos resultados do Billing Core (revisão do PH, ponto 1).

Valores financeiros só viram ajuste se vierem do Core. O Core sela o objeto que devolve (HMAC sobre o conteúdo);
o serviço de ajustes confere o selo antes de gravar. Um objeto montado à mão, ou alterado depois de sair do Core,
não passa. O segredo vem de MEDIPRECO_SEGREDO_SELO (ou é sorteado por processo em dev).
"""
from __future__ import annotations

import hashlib
import hmac

from pydantic import BaseModel

from ..config import segredo


class SeloInvalido(PermissionError):
    pass


def _corpo(obj: BaseModel) -> bytes:
    return obj.model_dump_json(exclude={"selo"}).encode()


def selar(obj: BaseModel) -> BaseModel:
    obj.selo = hmac.new(segredo("segredo_selo"), _corpo(obj), hashlib.sha256).hexdigest()
    return obj


def conferir(obj: BaseModel) -> None:
    esperado = hmac.new(segredo("segredo_selo"), _corpo(obj), hashlib.sha256).hexdigest()
    if not getattr(obj, "selo", "") or not hmac.compare_digest(esperado, obj.selo):
        raise SeloInvalido(f"{type(obj).__name__} não saiu do Billing Core ou foi alterado depois")
