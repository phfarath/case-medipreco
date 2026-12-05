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
from dataclasses import dataclass, field
from datetime import date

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


def validar(linhas: list[dict[str, str]], cnpjs: set[str], planos: set[str], ativos: dict[tuple[str, str], str],
            pessoas: dict) -> list[LinhaValidada]:
    """`ativos`: (pessoa, cnpj) → plano, o estado atual (foto com anulações). `pessoas`: pessoa_id → Pessoa.
    As linhas são avaliadas em ordem, e uma linha aceita muda o estado para as seguintes (entrada e saída
    da mesma pessoa no mesmo arquivo funcionam)."""
    estado = dict(ativos)
    tipos = {p: v.tipo for p, v in pessoas.items()}
    vistos: set[tuple] = set()
    out = []
    for i, d in enumerate(linhas, start=2):
        motivo, campo = _checar(d, cnpjs, planos, estado, tipos, vistos)
        if motivo is None:
            k = (d["pessoa_id"], d["cnpj"])
            if d["tipo_evento"] == "saida":
                estado.pop(k, None)
            else:
                estado[k] = d["plano"]
            tipos.setdefault(d["pessoa_id"], d["tipo_pessoa"])
            vistos.add(_assinatura(d))
        out.append(LinhaValidada(i, d, motivo is None, motivo, campo))
    return out


def _assinatura(d):
    return (d["pessoa_id"], d["cnpj"], d["tipo_evento"], d["plano"], d["data_informada"])


def _checar(d, cnpjs, planos, estado, tipos, vistos) -> tuple[str | None, str | None]:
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
        date.fromisoformat(d["data_informada"])
    except ValueError:
        return "data_informada deve estar no formato AAAA-MM-DD", "data_informada"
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
    if d["tipo_evento"] == "entrada" and k in estado:
        return "pessoa já está ativa neste CNPJ (para mudar de plano use troca_plano)", "tipo_evento"
    if d["tipo_evento"] == "saida" and k not in estado:
        return "saída de quem não está ativo neste CNPJ", "tipo_evento"
    if d["tipo_evento"] == "troca_plano":
        if k not in estado:
            return "troca de plano de quem não está ativo neste CNPJ", "tipo_evento"
        if estado[k] == d["plano"]:
            return "troca para o mesmo plano", "plano"
    return None, None


def redigir(d: dict[str, str]) -> dict[str, str]:
    """O que fica guardado da linha. As colunas fora do modelo já não chegam aqui (ler_csv)."""
    return {c: d.get(c, "") for c in COLUNAS}
