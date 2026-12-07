"""Fatos, redação por template e verificação (D4; refinamento v2, 1.8).

O texto que chega ao RH nunca traz um número digitado por LLM. Toda resposta é montada assim:
1. As ferramentas (código, Billing Core) devolvem FATOS: valor, unidade, conceito de um vocabulário fechado,
   competência, organização e a ref de onde saiu.
2. O texto tem marcadores `{f:<id>}`; o número é renderizado a partir do fato, com a unidade junto ("737 vidas",
   "R$ 6.378,00"), então o LLM não consegue trocar vidas por reais nem uma competência por outra.
3. O verificador recusa texto com algarismo fora de marcador, marcador sem fato, mês de outra competência,
   promessa de ação que ninguém aprovou e qualquer coisa que pareça pessoa (pseudônimo).
   Contexto semântico (revisão do D4): número certo com explicação errada também é recusado, nos limites abaixo:
   - unidade: cada conceito tem uma unidade só; palavra de unidade colada ao marcador ("{f:total} vidas") é recusada;
   - rótulo: o rótulo mais próximo à esquerda do número (cobrou, sua contagem, confirmado, projeção, regra de
     hoje, diferença) precisa ser de um conceito compatível; "de {a} para {b}" e "{a} em vez de {b}" só valem
     para pares declarados; saída antes/no dia/depois do corte precisa estar descrita com o momento certo;
   - competência: todos os fatos de um texto são da mesma competência;
   - organização: fato de outra organização e nome de outra organização são recusados;
   - relação: diferença só pode ser explicada pelos termos de uma relação declarada pela ferramenta, e a
     relação é conferida em código com os valores (se não fecha, o texto não sai).
   O que isto NÃO garante: o sentido do texto inteiro (uma negação trocada, uma frase vaga). Por isso o template é
   o padrão e o LLM só entra quando pedido; ver a auditoria de cada mensagem.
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
# Uma unidade por conceito: o LLM não consegue apresentar uma contagem como dinheiro nem uma data como contagem.
CONCEITO_UNIDADE = {
    **{c: "vidas" for c in ("vidas_cobradas", "vidas_pela_regra_hoje", "contagem_informada_cliente", "diferenca_vidas",
                            "saidas_antes_do_corte_informadas_depois", "saidas_no_dia_do_corte",
                            "saidas_depois_do_corte", "vidas_confirmadas", "vidas_na_projecao", "entradas", "saidas")},
    **{c: "reais" for c in ("valor_cobrado", "valor_pela_regra_hoje", "diferenca_valor", "total_confirmado",
                            "total_projecao", "diferenca_projecao")},
    "eventos_no_lote": "eventos", "pendencias_bloqueantes": "quantidade", "lotes_em_quarentena": "quantidade",
    "fracao_retroativa": "percentual", "contagem_em": "datahora", "corte": "data", "janela_fechamento": "data",
    "competencia": "competencia", "clausula": "texto", "lote": "texto", "nota": "texto", "faixa_atravessada": "texto",
}
CONCEITO_UNIDADE.update({"titulares_confirmados": "titulares", "vidas_dia_confirmadas": "vidas-dia",
                         "titulares_cobrados": "titulares", "titulares_no_corte": "titulares", "vidas_no_corte": "vidas",
                         **{c: "reais" for c in ("valor_corte", "processo", "emissao", "preco_unitario")}})
CONCEITOS.update(CONCEITO_UNIDADE)
QUANTIDADES = {"vidas-dia", "titulares", "vidas", "reais", "eventos", "quantidade", "percentual"}
UNIDADE = {"vidas-dia", "titulares", "vidas", "eventos", "reais", "data", "datahora", "competencia", "percentual", "texto", "quantidade"}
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
        if CONCEITO_UNIDADE[self.conceito] != self.unidade:
            raise ValueError(f"{self.conceito} é medido em {CONCEITO_UNIDADE[self.conceito]}, não em {self.unidade}")


@dataclass(frozen=True)
class Relacao:
    """resultado = soma(sinal * termo). Declarada pela ferramenta (código), conferida com os valores no verificador."""
    nome: str
    resultado: str
    termos: tuple[tuple[str, int], ...]

    def ids(self) -> set[str]:
        return {self.resultado, *(t for t, _ in self.termos)}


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
    if f.unidade in ("vidas-dia", "titulares", "vidas", "eventos"):
        n = int(v)
        sing = {"vidas-dia": "vida-dia", "titulares": "titular", "vidas": "vida", "eventos": "evento"}[f.unidade]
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


# Palavra de unidade colada ao marcador: a unidade já vem renderizada com o fato.
UNIDADE_ESCRITA = r"(vidas?|reais|real|eventos?|por ?cento|%|pessoas?|beneficiarios?|titulares?|vezes|meses|dias)"
# Rótulo à esquerda do número → conceitos que ele pode nomear (texto já normalizado, sem acento).
ROTULOS: list[tuple[str, set[str]]] = [
    (r"\bcobr\w*", {"vidas_cobradas", "titulares_cobrados", "valor_cobrado"}),
    (r"\bsua contagem\b|\bcontagem de voces\b|\bvoces (contaram|informaram|tem|tinham)\b|\binformad\w*|"
     r"\bsegundo voces\b", {"contagem_informada_cliente"}),
    (r"\bconfirmad\w*", {"vidas_confirmadas", "titulares_confirmados", "vidas_dia_confirmadas", "total_confirmado"}),
    (r"\bproje\w*", {"vidas_na_projecao", "total_projecao", "diferenca_projecao"}),
    (r"\bcorret[ao]\b|\bpela regra\b|\bcom o que se sabe hoje\b",
     {"vidas_pela_regra_hoje", "valor_pela_regra_hoje"}),
    (r"\bdiferen\w*\b(?!\s+entre)", {"diferenca_vidas", "diferenca_valor", "diferenca_projecao"}),
]
# "de {a} para {b}" (o valor muda de a para b) e "{a} em vez de {b}" (a é o certo, b o que foi cobrado).
TRANSICOES = {("vidas_confirmadas", "vidas_na_projecao"), ("total_confirmado", "total_projecao")}
EM_VEZ_DE = {("valor_pela_regra_hoje", "valor_cobrado"), ("vidas_pela_regra_hoje", "vidas_cobradas")}
# Saídas separadas pelo dia em que aconteceram em relação ao corte: o texto precisa dizer o momento certo.
MOMENTO = {"saidas_antes_do_corte_informadas_depois": "antes", "saidas_no_dia_do_corte": "no dia",
           "saidas_depois_do_corte": "depois"}
FIM_DE_FRASE = re.compile(r"[.!?;\n]|(?<!\{f):")       # o ":" de {f:id} não termina frase


def _valor(f: Fato) -> Decimal:
    return Decimal(str(f.valor))


def _semantica(n: str, fatos: dict[str, Fato], relacoes: tuple[Relacao, ...]) -> list[str]:
    """Contexto de cada número no texto normalizado `n` (marcadores intactos)."""
    motivos = []
    marcas = [(m.start(), m.end(), m.group(1)) for m in MARCADOR.finditer(n) if m.group(1) in fatos]
    qtd = [x for x in marcas if fatos[x[2]].unidade in QUANTIDADES]
    for i in (x[2] for x in marcas):
        if re.search(rf"\{{f:{i}\}}\s*{UNIDADE_ESCRITA}(?!\w)", n) or re.search(rf"(r\$|reais)\s*\{{f:{i}\}}", n):
            motivos.append(f"unidade escrita junto de {{f:{i}}}: a unidade vem do fato ({fatos[i].unidade})")
    for k, (ini, fim, i) in enumerate(qtd):
        f = fatos[i]
        frase = max((m.end() for m in FIM_DE_FRASE.finditer(n, 0, ini)), default=0)
        antes = qtd[k - 1][1] if k else 0
        janela = MARCADOR.sub(" ", n[max(frase, antes):ini])
        achados = [(m.end(), conc, m.group(0)) for pad, conc in ROTULOS for m in re.finditer(pad, janela)]
        if achados:
            _, conc, palavra = max(achados)
            if f.conceito not in conc:
                motivos.append(f"rótulo '{palavra}' não descreve {{f:{i}}} ({f.conceito})")
        if f.conceito in MOMENTO:
            prox = next((m.start() for m in FIM_DE_FRASE.finditer(n, fim)), len(n))
            if k + 1 < len(qtd):
                prox = min(prox, qtd[k + 1][0])
            m = re.search(r"\b(antes|no (?:proprio )?dia|depois)\b", MARCADOR.sub(" ", n[fim:prox]))
            dito = None if m is None else ("no dia" if m.group(1).startswith("no") else m.group(1))
            if dito != MOMENTO[f.conceito]:
                motivos.append(f"{{f:{i}}} é saída {MOMENTO[f.conceito]} do corte, mas o texto diz "
                               f"'{dito or 'nada sobre quando'}'")
    for padrao, pares, nome in ((r"\bde\s*\{f:(\w+)\}\s*para\s*\{f:(\w+)\}", TRANSICOES, "de ... para"),
                                (r"\{f:(\w+)\}\s*\)?\s*em vez de\s*\{f:(\w+)\}", EM_VEZ_DE, "em vez de")):
        for m in re.finditer(padrao, n):
            a, b = m.group(1), m.group(2)
            if a in fatos and b in fatos and (fatos[a].conceito, fatos[b].conceito) not in pares:
                motivos.append(f"'{nome}' liga {{f:{a}}} e {{f:{b}}} numa relação que não existe")
    # relações: conferidas com os valores e usadas para limitar o que uma frase pode ligar
    validas = [r for r in relacoes if r.ids() <= set(fatos)]
    for r in validas:
        if sum(s * _valor(fatos[t]) for t, s in r.termos) != _valor(fatos[r.resultado]):
            motivos.append(f"relação declarada não fecha com os valores: {r.nome}")
    usados = {x[2] for x in qtd}
    for i in usados:
        if fatos[i].conceito.startswith("diferenca_") and not any(r.resultado == i for r in validas):
            motivos.append(f"diferença sem relação declarada: {{f:{i}}}")
    inicio = 0
    for m in [*FIM_DE_FRASE.finditer(n), None]:
        fim = m.start() if m else len(n)
        frase, na_frase = n[inicio:fim], {x[2] for x in qtd if inicio <= x[0] < fim}
        inicio = fim + 1
        res = {i for i in na_frase if any(r.resultado == i for r in validas)}
        for i in res:
            permitido = set().union(*(r.ids() for r in validas if r.resultado == i))
            mesma = {j for j in na_frase if fatos[j].unidade == fatos[i].unidade}
            if not mesma <= permitido:
                motivos.append(f"{{f:{i}}} explicado por números fora da relação: {', '.join(sorted(mesma - permitido))}")
        if not res and re.search(r"\bdiferen", frase):
            for u in {fatos[j].unidade for j in na_frase}:
                mesma = {j for j in na_frase if fatos[j].unidade == u}
                if len(mesma) >= 2 and not any(mesma <= r.ids() for r in validas):
                    motivos.append(f"diferença entre números sem relação declarada: {', '.join(sorted(mesma))}")
    return motivos


@dataclass
class Verificacao:
    ok: bool
    motivos: list[str] = field(default_factory=list)
    usados: list[str] = field(default_factory=list)


def verificar(texto: str, fatos: dict[str, Fato], org_id: str, acoes_permitidas: set[str] = frozenset(),
              obrigatorios: set[str] = frozenset(), relacoes: tuple[Relacao, ...] = (),
              outras_orgs: set[str] = frozenset()) -> Verificacao:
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
    if len(comps) > 1:
        motivos.append(f"fatos de competências diferentes no mesmo texto: {', '.join(sorted(comps))}")
    for nome in outras_orgs:
        if re.search(rf"\b{re.escape(normalizar(nome))}\b", n):
            motivos.append(f"nome de outra organização no texto: {nome}")
    motivos += _semantica(normalizar(texto), fatos, relacoes)
    return Verificacao(not motivos, motivos, usados)


def montar(texto: str, fatos: dict[str, Fato]) -> str:
    return MARCADOR.sub(lambda m: renderizar(fatos[m.group(1)]), texto)
