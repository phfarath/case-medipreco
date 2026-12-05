"""Ajustes com aprovação humana e idempotência (refinamento v2, seções 1.3, 3.6, 3.7 e 6.1).

    proposto ──(outra pessoa aprova e assina as hipóteses)──> aprovado ──(entra numa nota)──> aplicado
        └──────────────────────(rejeitado, com motivo)──────────────────────> rejeitado

Regras que o código garante (e o banco reforça):
- Ninguém aprova o que propôs. O agente nunca chama `aprovar` nem `aplicar`: propõe, no máximo.
- Chave de idempotência por (contrato, competência de origem, componente, motivo). Repetir a mesma proposta
  devolve o ajuste existente; a mesma chave com outro valor é conflito, não um segundo ajuste.
- Retroativo sobre fechamento congelado: valor = regra com o conhecimento novo − total congelado − retroativos
  já ativos na competência (de qualquer origem). A chave inclui o hash do conhecimento novo, então o mesmo
  retroativo nunca entra duas vezes, e o D_retro da conciliação não se soma ao do fechamento.
- Bravo (pré-pago, cl. 4.3/4.4): só dois componentes, `exec` (devido − cobrado) e `4.4` (efetivo − devido).
  Retroativo e janela na foto do dia 26 são absorvidos por essas duas parcelas e não geram ajuste separado.
  Por construção, exec + 4.4 = efetivo − cobrado: os R$ 2.505 de setembro não voltam duas vezes.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel

from ..base.base_vidas import BaseVidas
from ..conciliacao.decomposicao import LinhaConciliada
from ..core.bravo import CompensacaoBravo
from ..core.contratos import ContratoVersao
from ..core.memoria import Ref
from ..core.motor import calcular
from ..fechamento.fechamento import ServicoFechamento
from ..fechamento.repositorio import Repositorio

ComponenteAjuste = Literal["exec", "metodo", "janela", "retro", "4.4"]
DE_CONCILIACAO = {"E_exec": "exec", "D_metodo": "metodo", "D_janela": "janela", "D_retro": "retro"}
CHAVES_BRAVO = {"exec": "correcao_adiantamento", "4.4": "compensacao_4.4"}
Z = Decimal("0.00")


class ConflitoIdempotencia(RuntimeError):
    pass


class Ajuste(BaseModel):
    id: str
    contrato_id: str
    cliente: str
    competencia_origem: str
    competencia_destino: str | None
    componente: ComponenteAjuste
    motivo: str
    valor: Decimal
    status: str
    idempotency_key: str
    fechamento_origem: str | None
    evidencias: dict
    hipoteses: dict[str, Any]
    proposto_por: str
    proposto_em: datetime
    nota_destino: str | None
    aplicado_em: datetime | None

    @property
    def ref(self) -> str:
        return f"ajuste:{self.id}"

    @property
    def definitivo(self) -> bool:
        return not self.hipoteses


def _row(r) -> Ajuste:
    d = dict(r)
    d["evidencias"] = json.loads(d["evidencias"])
    d["hipoteses"] = json.loads(d["hipoteses"])
    return Ajuste(**d)


class ServicoAjustes:
    def __init__(self, repo: Repositorio, contratos: dict[str, ContratoVersao] | list[ContratoVersao],
                 fechamentos: ServicoFechamento | None = None, relogio=datetime.now):
        vs = contratos.values() if isinstance(contratos, dict) else contratos
        self.contratos = {c.contrato_id: c for c in vs}
        self.repo = repo
        self.fech = fechamentos
        self._agora = relogio

    # ---------------- consulta ----------------
    def obter(self, aid: str) -> Ajuste:
        r = self.repo.um("SELECT * FROM ajuste WHERE id=?", aid)
        if r is None:
            raise LookupError(aid)
        return _row(r)

    def listar(self, contrato_id: str | None = None, competencia_origem: str | None = None,
               status: tuple[str, ...] = ("proposto", "aprovado", "aplicado")) -> list[Ajuste]:
        sql = f"SELECT * FROM ajuste WHERE status IN ({','.join('?' * len(status))})"
        args: list = list(status)
        if contrato_id:
            sql += " AND contrato_id=?"
            args.append(contrato_id)
        if competencia_origem:
            sql += " AND competencia_origem=?"
            args.append(competencia_origem)
        return [_row(r) for r in self.repo.todos(sql + " ORDER BY id", *args)]

    def saldo(self, contrato_id: str, competencia_origem: str) -> Decimal:
        return sum((a.valor for a in self.listar(contrato_id, competencia_origem)), Z)

    # ---------------- proposta ----------------
    def propor(self, contrato_id: str, competencia_origem: str, componente: ComponenteAjuste, motivo: str,
               valor: Decimal, proposto_por: str, evidencias: dict, hipoteses: dict[str, Any] | None = None,
               chave_motivo: str | None = None, fechamento_origem: str | None = None) -> Ajuste:
        c = self.contratos[contrato_id]
        valor = Decimal(valor).quantize(Decimal("0.01"))
        if valor == 0:
            raise ValueError("ajuste de valor zero não existe: nada a lançar")
        if c.tipo_regra == "prepago_titulares" and componente not in ("exec", "4.4"):
            raise ValueError(f"{contrato_id}: '{componente}' na foto do dia 26 é absorvido pela cl. 4.4 "
                             "(refinamento v2, 1.3); use compensação 4.4 ou correção de erro")
        if c.tipo_regra == "prepago_titulares" and chave_motivo != CHAVES_BRAVO[componente]:
            # Uma chave por parcela e competência: o E_exec da conciliação (R$ 2.505 contra a foto da emissão) e a
            # correção do adiantamento (R$ 2.490) são o mesmo erro; aceitar os dois seria devolver duas vezes.
            raise ValueError(f"{contrato_id}: ajuste do pré-pago só entra por propor_bravo (chave {CHAVES_BRAVO[componente]})")
        if c.tipo_regra != "prepago_titulares" and componente == "4.4":
            raise ValueError("compensação 4.4 só existe no contrato pré-pago")
        chave = f"{contrato_id}:{competencia_origem}:{componente}:{chave_motivo or motivo}"
        hip = hipoteses or {}
        with self.repo.transacao() as con:
            ex = con.execute("SELECT * FROM ajuste WHERE idempotency_key=?", (chave,)).fetchone()
            if ex is not None:
                if Decimal(ex["valor"]) != valor:
                    raise ConflitoIdempotencia(f"{chave} já existe com valor {ex['valor']} (pedido: {valor})")
                return _row(ex)
            n = con.execute("SELECT COUNT(*) FROM ajuste").fetchone()[0] + 1
            aid = f"AJ-{competencia_origem}-{n:04d}"
            con.execute("INSERT INTO ajuste VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (aid, contrato_id, c.cliente, competencia_origem, None, componente, motivo, str(valor),
                         "proposto", chave, fechamento_origem, json.dumps(evidencias, ensure_ascii=False, default=str),
                         json.dumps(hip, sort_keys=True), proposto_por, self._agora().isoformat(), None, None))
        return self.obter(aid)

    def propor_da_conciliacao(self, linha: LinhaConciliada, componente: str, proposto_por: str) -> Ajuste:
        """Um componente de uma nota já emitida vira proposta de ajuste. Na Bravo, use propor_bravo."""
        comp = linha.componentes[componente]
        ln = linha.nota
        c = self.contratos[next(k for k, v in self.contratos.items() if v.cliente == ln.cliente)]
        hip = {} if comp.objetivo else {k: linha.hipoteses[k] for k in sorted(linha.hipoteses)}
        chave_motivo = f"{ln.nota_id}#{ln.chave_ref}"
        if componente == "D_retro":
            outros = [a for a in self.listar(c.contrato_id, ln.competencia) if a.componente == "retro"
                      and not a.idempotency_key.endswith(f":retro:{chave_motivo}")]
            if outros:
                raise ConflitoIdempotencia(f"retroativo de {c.contrato_id} {ln.competencia} já tratado em "
                                           f"{', '.join(a.id for a in outros)}: proponha só a diferença pelo fechamento")
        return self.propor(
            c.contrato_id, ln.competencia, DE_CONCILIACAO[componente],
            motivo=f"{componente} da {ln.nota_id} ({ln.chave}): {comp.quem_resolve}", valor=comp.valor,
            proposto_por=proposto_por, hipoteses=hip, chave_motivo=chave_motivo,
            evidencias={"refs": [linha.ref_componente(componente), comp.de, comp.para, ln.ref],
                        "objetivo": comp.objetivo, "faixa": [str(x) for x in comp.faixa],
                        "hipoteses_que_mexem": comp.hipoteses_que_mexem})

    def propor_bravo(self, comp: CompensacaoBravo, nota_origem: str, proposto_por: str,
                     contrato_id: str = "CT-BRAVO") -> list[Ajuste]:
        """Duas parcelas separadas (DA-14): correção do erro da nota antecipada e compensação 4.4.
        Chaves fixas por competência: não há como lançar uma segunda 4.4 'contra o cobrado'."""
        c = self.contratos[contrato_id]
        crit = {"criterio_efetivo": comp.criterio_efetivo}
        hip_base = {k: v for k, v in c.hipoteses().items() if k != "criterio_efetivo"}
        ev = {"refs": [Ref.nota(nota_origem)], "explicacao": comp.memoria,
              "devido": comp.devido, "cobrado": comp.cobrado, "efetivo": str(comp.efetivo), "preco": str(comp.preco)}
        out = []
        if comp.correcao_erro:
            out.append(self.propor(contrato_id, comp.competencia, "exec",
                                   f"correção do adiantamento da {nota_origem}: devido {comp.devido} contra cobrado "
                                   f"{comp.cobrado} titulares (cl. 4.3)", comp.correcao_erro, proposto_por, ev,
                                   hip_base, chave_motivo=CHAVES_BRAVO["exec"]))
        if comp.compensacao_44:
            out.append(self.propor(contrato_id, comp.competencia, "4.4",
                                   f"compensação cl. 4.4: efetivo {comp.efetivo} − devido {comp.devido} titulares",
                                   comp.compensacao_44, proposto_por, ev, {**hip_base, **crit},
                                   chave_motivo=CHAVES_BRAVO["4.4"]))
        return out

    def propor_retroativo(self, fechamento_id: str, K_novo: datetime, base: BaseVidas, proposto_por: str) -> Ajuste | None:
        """Retroativo sobre fechamento aprovado: recalcula com o conhecimento novo, mesmas hipóteses assinadas,
        e propõe só a diferença ainda não proposta. Mesmo conhecimento → mesma chave → nada novo."""
        if self.fech is None:
            raise RuntimeError("serviço de fechamento não configurado")
        f = self.fech.obter(fechamento_id)
        if f.status != "aprovado":
            raise ValueError("retroativo só existe sobre fechamento aprovado; antes disso, proponha nova versão")
        if K_novo <= f.conhecimento_ate:
            raise ValueError("conhecimento novo precisa ser posterior ao do fechamento")
        c0 = self.fech.versoes[(f.contrato_id, f.versao_contrato)]
        if c0.tipo_regra == "prepago_titulares":
            raise ValueError("na Bravo o retroativo é absorvido pela cl. 4.4: use propor_bravo")
        conhecimento = base.hash_conhecimento(K_novo, c0.cnpjs)
        chave = f"{f.contrato_id}:{f.competencia}:retro:{f.id}@{conhecimento[:16]}"
        ex = self.repo.um("SELECT * FROM ajuste WHERE idempotency_key=?", chave)
        if ex is not None:
            return _row(ex)
        troca = {k: v for k, v in f.params_hipotese_assinados.items() if c0.params[k].valor != v}
        novo = calcular(c0, f.competencia, K_novo, base, troca or None, detalhar=False)
        # todo retroativo ativo da competência conta, venha do fechamento ou da conciliação da nota
        ja = sum((a.valor for a in self.listar(f.contrato_id, f.competencia) if a.componente == "retro"), Z)
        delta = novo.total - f.total - ja
        if delta == 0:
            return None
        return self.propor(f.contrato_id, f.competencia, "retro",
                           f"retroativo sobre {f.id}: conhecimento até {K_novo:%Y-%m-%d %H:%M}", delta, proposto_por,
                           {"refs": [f.ref, novo.ref], "total_congelado": str(f.total), "total_novo": str(novo.total),
                            "retroativos_anteriores": str(ja), "hash_conhecimento": conhecimento},
                           f.params_hipotese_assinados, chave_motivo=f"{f.id}@{conhecimento[:16]}",
                           fechamento_origem=f.id)

    def registrar_no_rastreador(self, rast) -> int:
        """Cada ajuste vira uma ref `ajuste:AJ-...` navegável até componente, nota, fechamento e cálculo."""
        n = 0
        for a in self.listar(status=("proposto", "aprovado", "aplicado", "rejeitado")):
            d = a.model_dump(mode="json")
            aprov = self.repo.um("SELECT * FROM aprovacao WHERE entidade_ref=?", a.ref)
            d["decisao"] = dict(aprov) if aprov else None
            d["links"] = list(a.evidencias.get("refs", [])) + ([f"fechamento:{a.fechamento_origem}"]
                                                               if a.fechamento_origem else [])
            rast.registrar_objeto(a.ref, d)
            n += 1
        return n

    # ---------------- decisão humana ----------------
    def aprovar(self, aid: str, aprovado_por: str, hipoteses_assinadas: dict[str, Any]) -> Ajuste:
        a = self.obter(aid)
        if a.status != "proposto":
            raise ValueError(f"{aid} está {a.status}")
        if a.proposto_por.strip().lower() == aprovado_por.strip().lower():
            raise PermissionError("ajuste exige aprovador diferente de quem propôs")
        if hipoteses_assinadas != a.hipoteses:
            raise ValueError(f"hipóteses assinadas {hipoteses_assinadas} ≠ usadas {a.hipoteses}")
        self._decidir(a, aprovado_por, "aprovado", None)
        return self.obter(aid)

    def rejeitar(self, aid: str, rejeitado_por: str, motivo: str) -> Ajuste:
        a = self.obter(aid)
        if a.status != "proposto":
            raise ValueError(f"{aid} está {a.status}")
        if a.proposto_por.strip().lower() == rejeitado_por.strip().lower():
            raise PermissionError("ajuste exige decisor diferente de quem propôs")
        self._decidir(a, rejeitado_por, "rejeitado", motivo)
        return self.obter(aid)

    def _decidir(self, a: Ajuste, por: str, decisao: str, motivo: str | None) -> None:
        agora = self._agora().isoformat()
        with self.repo.transacao() as con:
            con.execute("UPDATE ajuste SET status=? WHERE id=? AND status='proposto'", (decisao, a.id))
            con.execute("INSERT INTO aprovacao VALUES (?,?,?,?,?,?,?,?)",
                        (f"APR-{a.id}", "decidir_ajuste", a.ref, a.proposto_por, por, agora, decisao, motivo))

    def aplicar(self, aid: str, nota_destino: str, competencia_destino: str) -> Ajuste:
        """Registra em qual nota o ajuste entrou. Aplicar de novo na mesma nota é idempotente."""
        a = self.obter(aid)
        if a.status == "aplicado":
            if a.nota_destino == nota_destino:
                return a
            raise ConflitoIdempotencia(f"{aid} já foi aplicado na {a.nota_destino}")
        if a.status != "aprovado":
            raise PermissionError(f"{aid} está {a.status}: só ajuste aprovado entra em nota")
        if competencia_destino <= a.competencia_origem:
            raise ValueError("ajuste entra numa competência posterior à de origem")
        with self.repo.transacao() as con:
            con.execute("UPDATE ajuste SET status='aplicado', nota_destino=?, competencia_destino=?, aplicado_em=? "
                        "WHERE id=? AND status='aprovado'",
                        (nota_destino, competencia_destino, self._agora().isoformat(), aid))
        return self.obter(aid)
