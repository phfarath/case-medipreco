"""Regras de dinheiro (DA-16): Decimal sempre, arredondamento meio para cima, rateio pelo maior resto."""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

CENTAVO = Decimal("0.01")


def r2(x) -> Decimal:
    return Decimal(x).quantize(CENTAVO, rounding=ROUND_HALF_UP)


def ratear(total: Decimal, pesos: dict[str, int | Decimal]) -> dict[str, Decimal]:
    """Divide `total` na proporção dos pesos, em centavos, sem perder nem sobrar centavo.
    Maior resto; empate de resto desempata pela ordem das chaves (determinístico)."""
    cents = int((r2(total) * 100).to_integral_value())
    chaves = sorted(pesos)
    soma = sum(Decimal(pesos[k]) for k in chaves)
    if soma == 0:
        return {k: Decimal("0.00") for k in chaves}
    base, restos = {}, {}
    for k in chaves:
        exato = Decimal(cents) * Decimal(pesos[k]) / soma
        base[k] = int(exato)              # pesos >= 0: int() trunca para baixo
        restos[k] = exato - base[k]
    falta = cents - sum(base.values())
    for k in sorted(chaves, key=lambda c: (-restos[c], chaves.index(c)))[:falta]:
        base[k] += 1
    return {k: r2(Decimal(base[k]) / 100) for k in chaves}


def brl(x: Decimal) -> str:
    s = f"{r2(x):,.2f}"
    return "R$ " + s.replace(",", "X").replace(".", ",").replace("X", ".")
