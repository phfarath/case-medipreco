"""Modelo do 'jeito de hoje': foto do sistema no instante da contagem, sem anulação explícita.
Serve para o teste de regressão (reproduzir as notas emitidas) e para separar erro de execução de diferença de método."""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from ..base.base_vidas import BaseVidas
from .contratos import ContratoVersao
from .dinheiro import r2


def reproduzir_nota(nota: dict, contrato: ContratoVersao, base: BaseVidas) -> dict:
    K = datetime.fromisoformat(nota["contagem_em"])
    escopo = [nota["cnpj_tomador"]] if contrato.faturamento == "nota_por_cnpj" else contrato.cnpjs
    foto = base.foto(K, escopo)
    plano = "Base" if "Plano Base" in nota["item"] else "Plus" if "Plano Plus" in nota["item"] else None
    q = 0
    for (p, _), pl in foto.items():
        if plano and pl != plano:
            continue
        if nota["base_calculo"] == "titulares" and base.pessoas[p].tipo != "titular":
            continue
        q += 1
    unit = Decimal(str(nota["valor_unitario"]))
    valor = r2(q * unit)
    cobrado = r2(Decimal(str(nota["valor_item"])))
    return {"nota_id": nota["nota_id"], "item": nota["item"], "cobrado_q": nota["quantidade"], "reproduzido_q": q,
            "cobrado": cobrado, "reproduzido": valor, "diferenca": valor - cobrado}
