"""Fatos, redação por template e verificação (D4; refinamento v2, 1.8).

O texto que chega ao RH nunca traz um número digitado por LLM. Toda resposta é montada assim:
1. As ferramentas (código, Billing Core) devolvem FATOS: valor, unidade, conceito de um vocabulário fechado,
   competência, organização e a ref de onde saiu.
2. O texto tem marcadores `{f:<id>}`; o número é renderizado a partir do fato, com a unidade junto ("737 vidas",
   "R$ 6.378,00"), então o LLM não consegue trocar vidas por reais nem uma competência por outra.
3. O verificador recusa texto com algarismo fora de marcador, marcador sem fato, mês de outra competência,
   promessa de ação que ninguém aprovou e qualquer coisa que pareça pessoa (pseudônimo).
4. Se o LLM falhar na verificação (ou não houver LLM), vai o texto do template, com os mesmos fatos.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal

from .classificador import normalizar

CONCEITOS = {
    # contagens
    "vidas_cobradas", "vidas_pela_regra_hoje", "contagem_informada_cliente", "diferenca_vidas",
    "saidas_antes_do_corte_informadas_depois", "saidas_no_dia_do_corte", "saidas_depois_do_corte",
    "eventos_no_lote", "vidas_confirmadas", "vidas_na_projecao", "pendencias_bloqueantes", "lotes_em_quarentena",
    "fracao_retroativa", "entradas", "saidas",
    # dinheiro
    "valor_cobrado", "valor_pela_regra_hoje", "diferenca_valor", "total_confirmado", "total_projecao",
    "diferenca_projecao",
    # datas
    "contagem_em", "corte", "janela_fechamento", "competencia",
    # texto controlado
    "clausula", "lote", "nota", "faixa_atravessada",
}
UNIDADE = {"vidas", "eventos", "reais", "data", "datahora", "competencia", "percentual", "texto", "quantidade"}
MESES = ["janeiro", "fevereiro", "marco", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro",
         "novembro", "dezembro"]


@dataclass(frozen=True)
class Fato:
    id: str
    conceito: str
    valor: str | int | Decimal
    unidade: str
    org_id: str
    fonte: str                       # ref ou descrição da origem (ferramenta + ref do Core)
    competencia: str | None = None

    def __post_init__(self):
        if self.conceito not in CONCEITOS:
            raise ValueError(f"conceito fora do vocabulário: {self.conceito}")
        if self.unidade not in UNIDADE:
            raise ValueError(f"unidade desconhecida: {self.unidade}")


def _milhar(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def reais(v: Decimal | str) -> str:
    d = Decimal(str(v)).quantize(Decimal("0.01"))
    sinal = "-" if d < 0 else ""
    inteiro, cent = f"{abs(d):.2f}".split(".")
    return f"{sinal}R$ {_milhar(int(inteiro))},{cent}"


def nome_mes(comp: str) -> str:
    a, m = comp.split("-")
    return f"{['janeiro', 'fevereiro', 'março', 'abril', 'maio', 'junho', 'julho', 'agosto', 'setembro', 'outubro', 'novembro', 'dezembro'][int(m) - 1]} de {a}"


def renderizar(f: Fato) -> str:
    v = f.valor
    if f.unidade == "reais":
        return reais(v)
    if f.unidade in ("vidas", "eventos"):
        n = int(v)
        sing = {"vidas": "vida", "eventos": "evento"}[f.unidade]
        return f"{_milhar(n)} {sing if abs(n) == 1 else f.unidade}"
    if f.unidade == "quantidade":
        return _milhar(int(v))
    if f.unidade == "percentual":
        return f"{float(v):.0%}".replace(".", ",")
    if f.unidade == "data":
        return date.fromisoformat(str(v)).strftime("%d/%m/%Y")
    if f.unidade == "datahora":
        return datetime.fromisoformat(str(v)).strftime("%d/%m/%Y às %Hh%M").replace("h00", "h")
    if f.unidade == "competencia":
        return nome_mes(str(v))
    return str(v)


MARCADOR = re.compile(r"\{f:([a-z0-9_]+)\}")
PROMESSA = [r"\b(vamos|iremos|vou|irei|ja|foi|foram|sera|serao)\b.{0,20}\b(anul|estorn|devolv|reembols|cancel|"
            r"descont|corrig|ajust|liber|aprov)\w*", r"\bgarant\w*", r"\bsem custo\b", r"\bnao (sera|vai ser) cobrad"]
PSEUDONIMO = re.compile(r"\b(?:pessoa|evento|opaca):|\bP\d{5,}\b|\d{2}\.\d{3}\.\d{3}/\d{4}")


@dataclass
class Verificacao:
    ok: bool
    motivos: list[str] = field(default_factory=list)
    usados: list[str] = field(default_factory=list)


def verificar(texto: str, fatos: dict[str, Fato], org_id: str, acoes_permitidas: set[str] = frozenset(),
              obrigatorios: set[str] = frozenset()) -> Verificacao:
    motivos = []
    usados = MARCADOR.findall(texto)
    for i in usados:
        f = fatos.get(i)
        if f is None:
            motivos.append(f"marcador sem fato: {i}")
        elif f.org_id != org_id:
            motivos.append(f"fato de outra organização: {i}")
    faltam = obrigatorios - set(usados)
    if faltam:
        motivos.append(f"faltam fatos obrigatórios: {', '.join(sorted(faltam))}")
    sem_marcador = MARCADOR.sub(" ", texto)
    if re.search(r"\d", sem_marcador):
        motivos.append("algarismo fora de marcador: número que não veio de ferramenta")
    n = normalizar(sem_marcador)
    comps = {f.competencia for i, f in fatos.items() if i in usados and f.competencia}
    meses_ok = {MESES[int(c.split("-")[1]) - 1] for c in comps}
    for m in MESES:
        if re.search(rf"\b{m}\b", n) and m not in meses_ok:
            motivos.append(f"mês fora das competências dos fatos usados: {m}")
    for p in PROMESSA:
        achou = re.search(p, n)
        if achou and not any(a in achou.group(0) for a in acoes_permitidas):
            motivos.append(f"promessa ou ação não aprovada: '{achou.group(0)}'")
    if PSEUDONIMO.search(texto):
        motivos.append("referência de pessoa, evento ou CNPJ no texto")
    return Verificacao(not motivos, motivos, usados)


def montar(texto: str, fatos: dict[str, Fato]) -> str:
    return MARCADOR.sub(lambda m: renderizar(fatos[m.group(1)]), texto)
