"""Memória de cálculo estruturada (D2).

Cada valor cobrado precisa ser navegável até o que o fundamenta:

    linha da cobrança → passos → cláusulas e parâmetros (com status confirmado/hipótese)
                      → fundamentos (as vidas contadas) → vínculos → eventos → lotes

Tudo é referenciado por strings estáveis no formato `tipo:id` (ver `Ref`). O portal (D3) e as ferramentas do
agente (D4) navegam por essas referências com `billing.rastreio.Rastreador`; nenhum deles recalcula nada.

Os textos de `Calculo.memoria` (D1) continuam existindo e saem destes passos, palavra por palavra.
"""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

TipoRef = Literal["contrato", "clausula", "parametro", "pessoa", "evento", "lote", "calculo", "linha",
                  "nota", "fechamento", "ajuste", "componente"]

_CLAUSULA = re.compile(r"\b(\d+\.\d+)\b")


class Ref:
    """Fábrica de referências. Formato: `tipo:id`. O tipo vem antes do primeiro ':' (ids de lote têm ':')."""

    @staticmethod
    def contrato(contrato_id: str, versao: int) -> str:
        return f"contrato:{contrato_id}@v{versao}"

    @staticmethod
    def clausula(contrato_id: str, versao: int, numero: str) -> str:
        return f"clausula:{contrato_id}@v{versao}#{numero}"

    @staticmethod
    def parametro(contrato_id: str, versao: int, nome: str) -> str:
        return f"parametro:{contrato_id}@v{versao}/{nome}"

    @staticmethod
    def pessoa(pessoa_id: str) -> str:
        return f"pessoa:{pessoa_id}"

    @staticmethod
    def evento(evento_id: int) -> str:
        return f"evento:{evento_id}"

    @staticmethod
    def lote(lote_id: str) -> str:
        return f"lote:{lote_id}"

    @staticmethod
    def nota(nota_id: str) -> str:
        return f"nota:{nota_id}"

    @staticmethod
    def separar(ref: str) -> tuple[str, str]:
        tipo, _, ident = ref.partition(":")
        if not ident:
            raise ValueError(f"referência sem tipo: {ref!r}")
        return tipo, ident


def clausulas_da_fonte(fonte: str) -> list[str]:
    """'cl. 4.1 e 4.2 (...)' → ['4.1', '4.2']. Fonte sem 'cl.' ('nenhuma cláusula define') → []."""
    if "cl." not in fonte:
        return []
    return _CLAUSULA.findall(fonte.split("cl.", 1)[1].split("'")[0])


class ParamUsado(BaseModel):
    """Retrato do parâmetro no momento do cálculo (já com a hipótese escolhida aplicada)."""
    model_config = ConfigDict(frozen=True)
    ref: str
    nome: str
    valor: Any
    status: Literal["confirmado", "hipotese"]
    fonte: str
    clausulas: list[str]             # refs de cláusula; vazio = parâmetro sem cláusula que o sustente
    alternativas: list[Any] | None = None
    nota: str | None = None


class Vinculo(BaseModel):
    """Um intervalo de vigência (pessoa, CNPJ) e os eventos que o abriram e fecharam."""
    model_config = ConfigDict(frozen=True)
    cnpj: str
    inicio: date
    fim: date | None
    plano: str
    evento_inicio: int
    evento_fim: int | None


class Fundamento(BaseModel):
    """Uma vida que entrou na quantidade de uma linha. `peso` é quanto ela soma na quantidade
    (1 vida, ou N vidas-dia no pró-rata)."""
    model_config = ConfigDict(frozen=True)
    pessoa_id: str
    tipo_pessoa: Literal["titular", "dependente"]
    peso: Decimal
    vinculos: tuple[Vinculo, ...]
    motivo: str

    @property
    def eventos(self) -> list[int]:
        return sorted({e for v in self.vinculos for e in (v.evento_inicio, v.evento_fim) if e is not None})


class Passo(BaseModel):
    """Um passo da memória: o texto legível e as referências que o sustentam."""
    model_config = ConfigDict(frozen=True)
    id: str
    texto: str
    clausulas: tuple[str, ...] = ()
    parametros: tuple[str, ...] = ()
    linhas: tuple[str, ...] = ()           # ids locais de linha (L1, L2...) que este passo explica
    quantidade: Decimal | None = None
    valor: Decimal | None = None


class Memoria:
    """Acumulador usado pelas regras do motor. Uma instância por cálculo."""

    def __init__(self, contrato, detalhar: bool = True):
        self.c = contrato
        self.detalhar = detalhar
        self.passos: list[Passo] = []

    def vidas(self, gerar) -> list[Fundamento]:
        """Fundamentos só são montados quando o cálculo é detalhado (grades de hipóteses pulam esta parte)."""
        return gerar() if self.detalhar else []

    def cl(self, *nomes_ou_numeros: str) -> tuple[str, ...]:
        """Refs de cláusula a partir de números ('4.3') ou de parâmetros (usa a fonte do parâmetro)."""
        out: list[str] = []
        for x in nomes_ou_numeros:
            nums = [x] if _CLAUSULA.fullmatch(x) else clausulas_da_fonte(self.c.params[x].fonte)
            out += [Ref.clausula(self.c.contrato_id, self.c.versao, n) for n in nums]
        return tuple(dict.fromkeys(out))

    def pr(self, *nomes: str) -> tuple[str, ...]:
        return tuple(Ref.parametro(self.c.contrato_id, self.c.versao, n) for n in nomes)

    def add(self, texto: str, clausulas: tuple[str, ...] = (), parametros: tuple[str, ...] = (),
            linhas: tuple[str, ...] = (), quantidade: Decimal | int | None = None,
            valor: Decimal | None = None) -> None:
        q = None if quantidade is None else Decimal(quantidade)
        self.passos.append(Passo(id=f"P{len(self.passos) + 1}", texto=texto, clausulas=clausulas,
                                 parametros=parametros, linhas=linhas, quantidade=q, valor=valor))


def parametros_usados(contrato) -> dict[str, ParamUsado]:
    c = contrato
    out = {}
    for nome, p in sorted(c.params.items()):
        out[nome] = ParamUsado(
            ref=Ref.parametro(c.contrato_id, c.versao, nome), nome=nome, valor=p.valor, status=p.status,
            fonte=p.fonte, alternativas=p.alternativas, nota=p.nota,
            clausulas=[Ref.clausula(c.contrato_id, c.versao, n) for n in clausulas_da_fonte(p.fonte)])
    return out


def vinculo(cnpj: str, iv) -> Vinculo:
    return Vinculo(cnpj=cnpj, inicio=iv.inicio, fim=iv.fim, plano=iv.plano,
                   evento_inicio=iv.evento_inicio, evento_fim=iv.evento_fim)
