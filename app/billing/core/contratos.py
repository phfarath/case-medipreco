"""Contrato como configuração versionada (DA-5), com status de cada parâmetro (DA-3).

Cada parâmetro diz de onde veio (`fonte`: cláusula do PDF) e se está `confirmado` (texto do contrato não deixa
dúvida) ou é `hipotese` (leitura nossa, pendente de confirmação). Só parâmetros `hipotese` podem ser trocados
na hora do cálculo, e só por valores listados em `alternativas`. Assim a grade de hipóteses do v2 vira
configuração auditável, e um cálculo com hipótese pendente nunca passa por definitivo.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field, model_validator

TipoRegra = Literal["foto_dia", "prepago_titulares", "presenca_mes_faixa", "pro_rata", "maximo_mes_rateio"]
StatusParam = Literal["confirmado", "hipotese"]

PASTA_CONTRATOS = Path(__file__).resolve().parents[2] / "contratos"

# parâmetros exigidos por tipo de regra (os comuns: saida)
EXIGIDOS: dict[str, set[str]] = {
    "foto_dia": {"precos", "dia_apuracao", "corte", "minimo_vidas", "saida"},
    "prepago_titulares": {"preco", "dia_apuracao", "corte", "base", "criterio_efetivo", "saida"},
    "presenca_mes_faixa": {"faixas", "faixa", "presenca_minima_dias", "saida"},
    "pro_rata": {"preco", "divisor", "arredondamento", "saida"},
    "maximo_mes_rateio": {"preco", "contagem", "rateio", "desempate_transferencia", "saida"},
}


class Param(BaseModel):
    valor: Any
    status: StatusParam
    fonte: str
    alternativas: list[Any] | None = None
    nota: str | None = None

    @model_validator(mode="after")
    def _coerente(self):
        if self.status == "hipotese" and not self.alternativas:
            raise ValueError("parâmetro em hipótese precisa listar as alternativas consideradas")
        if self.alternativas and self.valor not in self.alternativas:
            raise ValueError(f"valor {self.valor!r} fora das alternativas {self.alternativas!r}")
        return self


class Tomador(BaseModel):
    cnpj: str
    papel: str = "unico"


class ContratoVersao(BaseModel):
    contrato_id: str
    cliente: str
    versao: int = Field(ge=1)
    vigente_desde: date | None = None     # None = desde antes do início da base (FATO: o kit não traz a data)
    tipo_regra: TipoRegra
    cnpjs: list[str]
    faturamento: Literal["nota_unica", "nota_por_cnpj"]
    tomadores: list[Tomador]
    emissao: Param
    params: dict[str, Param]

    @model_validator(mode="after")
    def _completo(self):
        faltando = EXIGIDOS[self.tipo_regra] - set(self.params)
        if faltando:
            raise ValueError(f"{self.contrato_id}: faltam parâmetros {sorted(faltando)} para {self.tipo_regra}")
        for t in self.tomadores:
            if t.cnpj not in self.cnpjs:
                raise ValueError(f"{self.contrato_id}: tomador {t.cnpj} fora dos CNPJs do contrato")
        if self.faturamento == "nota_unica" and len(self.tomadores) != 1:
            raise ValueError(f"{self.contrato_id}: nota única exige um tomador")
        if self.faturamento == "nota_por_cnpj" and {t.cnpj for t in self.tomadores} != set(self.cnpjs):
            raise ValueError(f"{self.contrato_id}: nota por CNPJ exige um tomador por CNPJ")
        return self

    # ---------- leitura ----------
    def p(self, nome: str) -> Any:
        return self.params[nome].valor

    def hipoteses(self) -> dict[str, Any]:
        return {k: v.valor for k, v in sorted(self.params.items()) if v.status == "hipotese"}

    def com_hipoteses(self, troca: dict[str, Any] | None) -> "ContratoVersao":
        """Mesma versão, com parâmetros em hipótese trocados. Recusa trocar o que é confirmado."""
        if not troca:
            return self
        novos = dict(self.params)
        for k, v in troca.items():
            if k not in self.params:
                raise KeyError(f"{self.contrato_id}: parâmetro desconhecido {k!r}")
            prm = self.params[k]
            if prm.status != "hipotese":
                raise ValueError(f"{self.contrato_id}: {k} é confirmado ({prm.fonte}) e não pode ser trocado")
            if v not in prm.alternativas:
                raise ValueError(f"{self.contrato_id}: {k}={v!r} fora das alternativas {prm.alternativas}")
            novos[k] = prm.model_copy(update={"valor": v})
        return self.model_copy(update={"params": novos})


def dec(x: Any) -> Decimal:
    return Decimal(str(x))


def carregar_contratos(pasta: Path = PASTA_CONTRATOS) -> dict[str, ContratoVersao]:
    """Devolve a versão mais recente de cada contrato (o histórico de versões fica nos arquivos)."""
    todos: dict[str, list[ContratoVersao]] = {}
    for arq in sorted(pasta.glob("*.yaml")):
        c = ContratoVersao(**yaml.safe_load(arq.read_text(encoding="utf-8")))
        todos.setdefault(c.cliente, []).append(c)
    return {cli: max(vs, key=lambda c: c.versao) for cli, vs in todos.items()}


def contrato_vigente(versoes: list[ContratoVersao], dia: date) -> ContratoVersao:
    validas = [c for c in versoes if c.vigente_desde is None or c.vigente_desde <= dia]
    if not validas:
        raise LookupError("nenhuma versão vigente na data")
    return max(validas, key=lambda c: c.versao)


PASTA_CLAUSULAS = PASTA_CONTRATOS / "clausulas"


def carregar_clausulas(pasta: Path = PASTA_CLAUSULAS) -> dict[tuple[str, int], dict]:
    """Catálogo com o texto literal das cláusulas (extraído do PDF por ferramentas/extrair_clausulas.py).
    Chave: (contrato_id, versao)."""
    out = {}
    for arq in sorted(pasta.glob("*.yaml")):
        d = yaml.safe_load(arq.read_text(encoding="utf-8"))
        out[(d["contrato_id"], int(d.get("versao", 1)))] = d
    return out
