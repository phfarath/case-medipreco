"""Fechamento congelado, versionado e reproduzível (refinamento v2, seções 5 e 6.1).

    proposto ──(nova proposta antes de aprovar)──> substituido
        └──(aprovado por outra pessoa)──> aprovado   (imutável; diferenças depois disso viram ajuste)

O que congela: o cálculo inteiro (linhas, passos, parâmetros, vidas), o instante de conhecimento K, a versão do
contrato e as hipóteses usadas (assinadas por quem aprova). Três hashes:

    hash_entrada    contrato com as hipóteses aplicadas + competência + K + hash do conhecimento da base
    hash_resultado  linhas e valores (o mesmo do D1)
    hash_memoria    a explicação inteira, até as vidas

Reproduzir = recalcular com a mesma versão de contrato, o mesmo K e as mesmas hipóteses e comparar os três
hashes. Como a base é bitemporal, eventos que chegam depois de K não mudam nada (propriedade testada).
"""
from __future__ import annotations

import hashlib
import hmac
import json
from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel

from .. import config
from ..base.base_vidas import BaseVidas
from ..core.contratos import ContratoVersao
from ..core.memoria import Ref
from ..core.motor import Calculo, calcular
from .janela import conferir_janela
from .repositorio import Repositorio


class CompetenciaFechada(RuntimeError):
    """Já existe fechamento aprovado: diferença nova vira ajuste, não nova versão."""


class FechamentoBloqueado(RuntimeError):
    """Há pendência bloqueante (lote em quarentena, contestação aberta) para o contrato."""


class FechamentoImutavel(RuntimeError):
    pass


def hash_entrada(contrato: ContratoVersao, competencia: str, K: datetime, base: BaseVidas) -> str:
    corpo = {"contrato": contrato.model_dump(mode="json"), "competencia": competencia, "K": K.isoformat(),
             "conhecimento": base.hash_conhecimento(K, contrato.cnpjs)}
    return hashlib.sha256(json.dumps(corpo, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


class Fechamento(BaseModel):
    id: str
    contrato_id: str
    versao_contrato: int
    cliente: str
    competencia: str
    versao: int
    conhecimento_ate: datetime
    params_hipotese_assinados: dict[str, Any]
    hash_entrada: str
    hash_resultado: str
    hash_memoria: str
    total: Decimal
    status: str
    proposto_por: str
    proposto_em: datetime
    aprovado_por: str | None = None
    congelado_em: datetime | None = None
    substitui: str | None = None
    motivo: str | None = None

    @property
    def ref(self) -> str:
        return f"fechamento:{self.id}"

    @property
    def definitivo(self) -> bool:
        return not self.params_hipotese_assinados


class Reproducao(BaseModel):
    fechamento_id: str
    ok: bool
    hash_entrada: tuple[str, str]
    hash_resultado: tuple[str, str]
    hash_memoria: tuple[str, str]
    diferenca_total: Decimal


def _row(r) -> Fechamento:
    d = dict(r)
    d.pop("calculo_json")
    d["params_hipotese_assinados"] = json.loads(d["params_hipotese_assinados"])
    return Fechamento(**d)


class ServicoFechamento:
    """Única porta de escrita de fechamentos. Ninguém (nem o agente) grava valor por fora daqui."""

    def __init__(self, repo: Repositorio, versoes_contrato: list[ContratoVersao], sal_opaco: bytes | None = None,
                 relogio=datetime.now, bloqueios=None):
        self.repo = repo
        # Revisão do D3, ponto 5: quem conhece as pendências (o workspace) diz o que bloqueia o contrato.
        self._bloqueios = bloqueios or (lambda contrato_id, competencia: [])
        self.versoes = {(c.contrato_id, c.versao): c for c in versoes_contrato}
        self._sal = sal_opaco if sal_opaco is not None else config.sal_opaco()   # revisão, ponto 8
        self._agora = relogio

    # ---------------- consulta ----------------
    def obter(self, fid: str) -> Fechamento:
        r = self.repo.um("SELECT * FROM fechamento WHERE id = ?", fid)
        if r is None:
            raise LookupError(fid)
        return _row(r)

    def calculo(self, fid: str) -> Calculo:
        r = self.repo.um("SELECT calculo_json FROM fechamento WHERE id = ?", fid)
        return Calculo.model_validate_json(r["calculo_json"])

    def vigente(self, contrato_id: str, competencia: str) -> Fechamento | None:
        r = self.repo.um("SELECT * FROM fechamento WHERE contrato_id=? AND competencia=? AND status IN "
                         "('aprovado','proposto') ORDER BY status='aprovado' DESC, versao DESC LIMIT 1",
                         contrato_id, competencia)
        return _row(r) if r else None

    def historico(self, contrato_id: str, competencia: str) -> list[Fechamento]:
        return [_row(r) for r in self.repo.todos(
            "SELECT * FROM fechamento WHERE contrato_id=? AND competencia=? ORDER BY versao", contrato_id, competencia)]

    def memoria_opaca(self, fid: str) -> list[dict]:
        """O que pode ir para o agente: sem pessoa_id, só a referência opaca e os agregados por vida."""
        return [{k: r[k] for k in ("linha_id", "ref_opaca", "conceito", "quantidade", "unidade")}
                for r in self.repo.todos("SELECT * FROM memoria_linha WHERE fechamento_id=? ORDER BY linha_id, ref_opaca",
                                         fid)]

    # ---------------- escrita ----------------
    def propor(self, contrato_id: str, versao_contrato: int, competencia: str, K: datetime, base: BaseVidas,
               proposto_por: str, hipoteses: dict[str, Any] | None = None, motivo: str | None = None) -> Fechamento:
        c0 = self.versoes[(contrato_id, versao_contrato)]
        conferir_janela(c0, competencia, K)
        self._conferir_bloqueios(contrato_id, competencia)
        c = c0.com_hipoteses(hipoteses)
        calc = calcular(c0, competencia, K, base, hipoteses, detalhar=True)
        he = hash_entrada(c, competencia, K, base)
        agora = self._agora()
        with self.repo.transacao() as con:
            ex = con.execute("SELECT * FROM fechamento WHERE contrato_id=? AND competencia=? ORDER BY versao DESC",
                             (contrato_id, competencia)).fetchall()
            if any(r["status"] == "aprovado" for r in ex):
                raise CompetenciaFechada(f"{contrato_id} {competencia} já tem fechamento aprovado; proponha ajuste")
            anterior = next((r for r in ex if r["status"] == "proposto"), None)
            if anterior is not None and anterior["hash_entrada"] == he:
                return _row(anterior)                     # idempotente: mesma entrada, mesmo fechamento
            if anterior is not None and not motivo:
                raise ValueError("nova versão de fechamento precisa de motivo")
            versao = (ex[0]["versao"] + 1) if ex else 1
            fid = f"FCH-{contrato_id}-{competencia}-v{versao}"
            if anterior is not None:
                con.execute("UPDATE fechamento SET status='substituido' WHERE id=?", (anterior["id"],))
            con.execute(
                "INSERT INTO fechamento VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (fid, contrato_id, versao_contrato, c.cliente, competencia, versao, K.isoformat(),
                 json.dumps(calc.hipoteses_usadas, sort_keys=True, ensure_ascii=False), he, calc.hash_resultado,
                 calc.hash_memoria, str(calc.total), "proposto", proposto_por, agora.isoformat(), None, None,
                 anterior["id"] if anterior is not None else None, motivo, calc.model_dump_json()))
            for l in calc.linhas:
                con.execute("INSERT INTO fechamento_linha VALUES (?,?,?,?,?,?,?,?,?,?)",
                            (fid, l.id, l.cnpj_tomador, l.item, l.base_calculo, str(l.quantidade),
                             None if l.valor_unitario is None else str(l.valor_unitario), str(l.valor),
                             json.dumps(l.clausulas), json.dumps(l.hipoteses)))
                unidade = "vida-dia" if l.base_calculo == "vidas-dia" else "vida"
                for f in l.fundamentos:
                    con.execute("INSERT INTO memoria_linha VALUES (?,?,?,?,?,?,?,?)",
                                (fid, l.id, self._opaca(fid, f.pessoa_id, l.id, f.vinculos[0].cnpj), f.pessoa_id,
                                 f.motivo, str(f.peso), unidade, json.dumps([Ref.evento(e) for e in f.eventos])))
        return self.obter(fid)

    def aprovar(self, fid: str, aprovado_por: str, hipoteses_assinadas: dict[str, Any]) -> Fechamento:
        """Quem aprova assina as hipóteses que viu. Se a lista não bate com a usada, não aprova."""
        f = self.obter(fid)
        if f.status != "proposto":
            raise FechamentoImutavel(f"{fid} está {f.status}")
        if f.proposto_por.strip().lower() == aprovado_por.strip().lower():
            raise PermissionError("fechamento exige aprovador diferente de quem propôs")
        if hipoteses_assinadas != f.params_hipotese_assinados:
            raise ValueError(f"hipóteses assinadas {hipoteses_assinadas} ≠ usadas {f.params_hipotese_assinados}")
        self._conferir_bloqueios(f.contrato_id, f.competencia)     # pode ter surgido entre propor e aprovar
        agora = self._agora().isoformat()
        with self.repo.transacao() as con:
            # registro da aprovação primeiro: o banco só aceita status 'aprovado' se ele existir (trigger)
            con.execute("INSERT INTO aprovacao VALUES (?,?,?,?,?,?,?,?)",
                        (f"APR-{fid}", "aprovar_fechamento", f.ref, f.proposto_por, aprovado_por, agora, "aprovado",
                         None))
            cur = con.execute("UPDATE fechamento SET status='aprovado', aprovado_por=?, congelado_em=? WHERE id=? AND "
                              "status='proposto'", (aprovado_por, agora, fid))
            if cur.rowcount != 1:
                raise FechamentoImutavel(f"{fid} mudou de estado durante a aprovação")
        return self.obter(fid)

    def _conferir_bloqueios(self, contrato_id: str, competencia: str) -> None:
        b = self._bloqueios(contrato_id, competencia)
        if b:
            raise FechamentoBloqueado(f"{contrato_id} {competencia} tem pendência bloqueante: " + "; ".join(b))

    # ---------------- reprodução ----------------
    def reproduzir(self, fid: str, base: BaseVidas) -> Reproducao:
        f = self.obter(fid)
        c0 = self.versoes[(f.contrato_id, f.versao_contrato)]
        troca = {k: v for k, v in f.params_hipotese_assinados.items() if c0.params[k].valor != v}
        calc = calcular(c0, f.competencia, f.conhecimento_ate, base, troca or None, detalhar=True)
        he = hash_entrada(c0.com_hipoteses(troca or None), f.competencia, f.conhecimento_ate, base)
        ok = (he, calc.hash_resultado, calc.hash_memoria) == (f.hash_entrada, f.hash_resultado, f.hash_memoria)
        return Reproducao(fechamento_id=fid, ok=ok, hash_entrada=(f.hash_entrada, he),
                          hash_resultado=(f.hash_resultado, calc.hash_resultado),
                          hash_memoria=(f.hash_memoria, calc.hash_memoria), diferenca_total=calc.total - f.total)

    def _opaca(self, fid: str, pessoa_id: str, linha_id: str, cnpj: str) -> str:
        msg = f"{fid}|{linha_id}|{pessoa_id}|{cnpj}".encode()
        return "opaca:" + hmac.new(self._sal, msg, hashlib.sha256).hexdigest()[:16]
