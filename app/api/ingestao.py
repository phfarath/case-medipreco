"""Ingestão de planilha do RH (workflow W1 do refinamento v2: ingestão → validar → aceitar/rejeitar → resumo →
pendência por rejeição).

Modelo da planilha (CSV, UTF-8, separador vírgula ou ponto e vírgula):
    pessoa_id, tipo_pessoa, titular_id, cnpj, tipo_evento, plano, data_informada

DECISÃO D3-2 (redação): só as colunas do modelo são lidas e guardadas. Qualquer outra coluna (nome, CPF,
e-mail...) é descartada antes de gravar e aparece no resumo como "ignorada", para o RH saber.

As validações abaixo são de INTEGRIDADE do dado, não regras de cobrança (a cobrança continua no Core):
cada uma diz ao RH o que está errado e qual campo corrigir. Todas viram FATOS/DECISÕES no diário.
"""
from __future__ import annotations

import csv
import io
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from typing import Iterable

COLUNAS = ("pessoa_id", "tipo_pessoa", "titular_id", "cnpj", "tipo_evento", "plano", "data_informada")
OBRIGATORIAS = ("pessoa_id", "tipo_pessoa", "cnpj", "tipo_evento", "plano", "data_informada")
TIPOS_EVENTO = ("entrada", "saida", "troca_plano")
TIPOS_PESSOA = ("titular", "dependente")
MAX_LINHAS = 20_000


class PlanilhaInvalida(ValueError):
    pass


@dataclass
class LinhaValidada:
    numero: int                      # linha do arquivo (o cabeçalho é a linha 1)
    dados: dict[str, str]
    ok: bool
    motivo: str | None = None
    campo: str | None = None
    aviso: str | None = None         # aceita, mas o RH precisa saber (ex.: cai em competência anterior)


@dataclass
class Leitura:
    linhas: list[LinhaValidada]
    ignoradas: list[str] = field(default_factory=list)


def ler_csv(conteudo: bytes) -> tuple[list[dict[str, str]], list[str]]:
    try:
        texto = conteudo.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise PlanilhaInvalida("arquivo não está em UTF-8") from None
    if not texto.strip():
        raise PlanilhaInvalida("arquivo vazio")
    primeira = texto.splitlines()[0]
    sep = ";" if primeira.count(";") > primeira.count(",") else ","
    leitor = csv.DictReader(io.StringIO(texto), delimiter=sep)
    cab = [c.strip() for c in (leitor.fieldnames or [])]
    faltando = [c for c in OBRIGATORIAS if c not in cab]
    if faltando:
        raise PlanilhaInvalida(f"faltam colunas: {', '.join(faltando)} (modelo: {', '.join(COLUNAS)})")
    ignoradas = [c for c in cab if c not in COLUNAS]
    linhas = []
    for i, bruta in enumerate(leitor):
        if i >= MAX_LINHAS:
            raise PlanilhaInvalida(f"mais de {MAX_LINHAS} linhas: divida o arquivo")
        linhas.append({c: (bruta.get(c) or "").strip() for c in COLUNAS})   # redação: só as colunas do modelo
    return linhas, ignoradas


class LinhaDoTempo:
    """Revisão do D3, ponto 6: o histórico de cada (pessoa, CNPJ) em ordem de DATA INFORMADA.

    Antes validávamos só contra o estado atual (a foto de hoje). Isso aceitava, por exemplo, uma entrada
    retroativa de 2025 para quem entrou de novo em 2026 sem sair no meio, ou uma saída com data anterior à
    entrada: o estado de hoje ficava certo e o histórico ficava impossível, e é o histórico que o motor usa para
    contar cada competência. Agora cada linha é conferida na data que ela informa e contra o que vem depois dela.
    """

    def __init__(self, eventos: Iterable = ()):
        self._ev: dict[tuple[str, str], list[tuple[date, int, str, str]]] = defaultdict(list)
        self._n = 0
        for e in eventos:
            self.somar(e.pessoa_id, e.cnpj, e.informado_em, e.tipo, e.plano)

    def somar(self, pessoa: str, cnpj: str, d: date, tipo: str, plano: str) -> None:
        self._n += 1
        self._ev[(pessoa, cnpj)].append((d, self._n, tipo, plano))
        self._ev[(pessoa, cnpj)].sort()

    def plano_em(self, k: tuple[str, str], d: date) -> str | None:
        plano = None
        for dd, _, tipo, pl in self._ev.get(k, []):
            if dd > d:
                break
            plano = None if tipo == "saida" else pl
        return plano

    def depois(self, k: tuple[str, str], d: date) -> tuple[date, str] | None:
        for dd, _, tipo, _ in self._ev.get(k, []):
            if dd > d:
                return dd, tipo
        return None

    def ultima_entrada(self, k: tuple[str, str]) -> date | None:
        ds = [dd for dd, _, tipo, _ in self._ev.get(k, []) if tipo == "entrada"]
        return max(ds) if ds else None


def validar(linhas: list[dict[str, str]], cnpjs: set[str], planos: set[str], historico: LinhaDoTempo,
            pessoas: dict, hoje: date, inicio_aberta: date | None = None) -> list[LinhaValidada]:
    """`historico`: linha do tempo das pessoas da organização (com anulações). `pessoas`: pessoa_id → Pessoa.
    `hoje`: data de negócio (data futura é recusada). `inicio_aberta`: 1º dia da competência em aberto; linha
    aceita com data anterior leva um aviso de retroativo. As linhas são avaliadas em ordem, e uma linha aceita
    entra na linha do tempo para as seguintes (entrada e saída da mesma pessoa no mesmo arquivo funcionam)."""
    tipos = {p: v.tipo for p, v in pessoas.items()}
    vistos: set[tuple] = set()
    out = []
    for i, d in enumerate(linhas, start=2):
        motivo, campo = _checar(d, cnpjs, planos, historico, tipos, vistos, hoje)
        aviso = None
        if motivo is None:
            dt = date.fromisoformat(d["data_informada"])
            historico.somar(d["pessoa_id"], d["cnpj"], dt, d["tipo_evento"], d["plano"])
            tipos.setdefault(d["pessoa_id"], d["tipo_pessoa"])
            vistos.add(_assinatura(d))
            if inicio_aberta and dt < inicio_aberta:
                aviso = (f"retroativo: {dt:%d/%m/%Y} é anterior à competência em aberto "
                         f"({inicio_aberta:%m/%Y}); se a competência já foi faturada, vira ajuste")
        out.append(LinhaValidada(i, d, motivo is None, motivo, campo, aviso))
    return out


def _assinatura(d):
    return (d["pessoa_id"], d["cnpj"], d["tipo_evento"], d["plano"], d["data_informada"])


def _checar(d, cnpjs, planos, hist: LinhaDoTempo, tipos, vistos, hoje: date) -> tuple[str | None, str | None]:
    for c in OBRIGATORIAS:
        if not d[c]:
            return f"campo obrigatório vazio: {c}", c
    if d["tipo_pessoa"] not in TIPOS_PESSOA:
        return f"tipo_pessoa deve ser {' ou '.join(TIPOS_PESSOA)}", "tipo_pessoa"
    if d["tipo_evento"] not in TIPOS_EVENTO:
        return f"tipo_evento deve ser {', '.join(TIPOS_EVENTO)}", "tipo_evento"
    if d["cnpj"] not in cnpjs:
        # não diz de quem é o CNPJ: a mensagem não pode revelar outra empresa
        return "CNPJ não pertence à sua empresa", "cnpj"
    if d["plano"] not in planos:
        return f"plano desconhecido para a sua empresa (use: {', '.join(sorted(planos))})", "plano"
    try:
        dt = date.fromisoformat(d["data_informada"])
    except ValueError:
        return "data_informada deve estar no formato AAAA-MM-DD", "data_informada"
    if dt > hoje:
        return (f"data_informada {dt:%d/%m/%Y} está no futuro; informe o movimento quando ele acontecer",
                "data_informada")
    if d["tipo_pessoa"] == "dependente":
        if not d["titular_id"]:
            return "dependente precisa do titular_id", "titular_id"
        if tipos.get(d["titular_id"]) != "titular":
            return "titular_id não é um titular conhecido (envie o titular antes, no mesmo arquivo ou em outro)", "titular_id"
    elif d["titular_id"]:
        return "titular não leva titular_id", "titular_id"
    conhecido = tipos.get(d["pessoa_id"])
    if conhecido is not None and conhecido != d["tipo_pessoa"]:
        return f"pessoa já cadastrada como {conhecido}", "tipo_pessoa"
    if _assinatura(d) in vistos:
        return "linha repetida no arquivo", "pessoa_id"
    k = (d["pessoa_id"], d["cnpj"])
    plano = hist.plano_em(k, dt)
    seguinte = hist.depois(k, dt)
    if d["tipo_evento"] == "entrada":
        if plano is not None:
            return (f"pessoa já estava ativa neste CNPJ em {dt:%d/%m/%Y} (para mudar de plano use troca_plano)",
                    "tipo_evento")
        if seguinte and seguinte[1] in ("entrada", "troca_plano"):
            return (f"já existe {seguinte[1]} em {seguinte[0]:%d/%m/%Y}, depois desta data, sem saída no meio; "
                    "informe a saída do período anterior", "data_informada")
    if d["tipo_evento"] == "saida":
        if plano is None:
            ent = hist.ultima_entrada(k)
            if ent and ent > dt:
                return f"saída em {dt:%d/%m/%Y} é anterior à entrada em {ent:%d/%m/%Y}", "data_informada"
            return f"saída de quem não estava ativo neste CNPJ em {dt:%d/%m/%Y}", "tipo_evento"
        if seguinte and seguinte[1] in ("saida", "troca_plano"):
            return (f"já existe {seguinte[1]} em {seguinte[0]:%d/%m/%Y}, depois desta data; a linha do tempo "
                    "ficaria com duas saídas para uma entrada", "data_informada")
    if d["tipo_evento"] == "troca_plano":
        if plano is None:
            return f"troca de plano de quem não estava ativo neste CNPJ em {dt:%d/%m/%Y}", "tipo_evento"
        if plano == d["plano"]:
            return "troca para o mesmo plano", "plano"
        if seguinte and seguinte[1] == "entrada":
            return f"já existe entrada em {seguinte[0]:%d/%m/%Y}, depois desta data", "data_informada"
    return None, None


def redigir(d: dict[str, str]) -> dict[str, str]:
    """O que fica guardado da linha. As colunas fora do modelo já não chegam aqui (ler_csv)."""
    return {c: d.get(c, "") for c in COLUNAS}
