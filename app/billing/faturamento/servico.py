"""Do fechamento aprovado à nota paga (workflow W7 e a conciliação de recebimento).

    fechamento aprovado ──emitir──> nota simulada ──cobrar──> cobrança ──banco──> pagamento(s) ──conciliar──>
        quitada | parcial (saldo em aberto) | a_maior (devolver ou compensar: decisão humana) | em_aberto

Regras que valem aqui (todas de integridade, nenhuma de preço):
- só fechamento APROVADO vira nota, uma vez. Uma nota por CNPJ tomador das linhas congeladas: é o motor que
  já decide o tomador (Cedro, cl. 6.3: uma nota por empresa; Estrela, cl. 5.4: nota única contra a matriz).
  O valor de cada nota é a soma das linhas congeladas daquele tomador; ninguém digita valor.
- a conciliação compara centavos (Decimal). Diferença vira pendência da operação; nada é baixado ou devolvido
  sozinho.
- HIPÓTESE em aberto (também do D2): em qual nota entra um ajuste aprovado. Por isso a nota simulada leva só o
  fechamento, e os ajustes continuam no fluxo do D2.
"""
from __future__ import annotations

import json
from datetime import datetime
from decimal import Decimal

from ..fechamento import Repositorio, ServicoFechamento
from .adaptadores import BancoSimulado, CenarioPagamento, Cobrador, EmissorNota

ESQUEMA = """
CREATE TABLE IF NOT EXISTS fatura (
    id TEXT PRIMARY KEY, fechamento_id TEXT NOT NULL REFERENCES fechamento(id),
    contrato_id TEXT NOT NULL, competencia TEXT NOT NULL, tomador_cnpj TEXT NOT NULL, valor TEXT NOT NULL,
    hash_resultado TEXT NOT NULL, nota_numero TEXT NOT NULL, nota_protocolo TEXT NOT NULL,
    nosso_numero TEXT NOT NULL, simulado INTEGER NOT NULL, emitida_por TEXT NOT NULL, emitida_em TEXT NOT NULL,
    situacao TEXT NOT NULL CHECK (situacao IN ('em_aberto', 'parcial', 'quitada', 'a_maior')),
    recebido TEXT NOT NULL DEFAULT '0.00',
    UNIQUE (fechamento_id, tomador_cnpj)
);
CREATE TABLE IF NOT EXISTS pagamento (
    id TEXT PRIMARY KEY, fatura_id TEXT NOT NULL REFERENCES fatura(id), valor TEXT NOT NULL,
    recebido_em TEXT NOT NULL, simulado INTEGER NOT NULL
);
CREATE TRIGGER IF NOT EXISTS fatura_valor_imutavel BEFORE UPDATE OF valor, fechamento_id, nota_numero, hash_resultado
    ON fatura BEGIN SELECT RAISE(ABORT, 'nota emitida não muda: cancele e emita outra'); END;
CREATE TRIGGER IF NOT EXISTS fatura_sem_delete BEFORE DELETE ON fatura
    BEGIN SELECT RAISE(ABORT, 'nota emitida não se apaga'); END;
CREATE TRIGGER IF NOT EXISTS pagamento_imutavel BEFORE UPDATE ON pagamento
    BEGIN SELECT RAISE(ABORT, 'pagamento recebido não muda'); END;
"""


class ServicoFaturamento:
    def __init__(self, repo: Repositorio, fech: ServicoFechamento, emissor: EmissorNota, cobrador: Cobrador,
                 banco: BancoSimulado, relogio=datetime.now):
        self.repo, self.fech, self.emissor, self.cobrador, self.banco = repo, fech, emissor, cobrador, banco
        self.agora = relogio
        repo.con.executescript(ESQUEMA)

    def emitir(self, fechamento_id: str, por: str) -> list[dict]:
        f = self.fech.obter(fechamento_id)
        if f.status != "aprovado":
            raise ValueError(f"{fechamento_id} está {f.status}: só fechamento aprovado vira nota")
        ex = self.repo.todos("SELECT id FROM fatura WHERE fechamento_id=? ORDER BY id", fechamento_id)
        if ex:
            return [self.obter(r["id"]) for r in ex]                         # idempotente
        por_tomador: dict[str, Decimal] = {}
        for r in self.repo.todos("SELECT cnpj_tomador, valor FROM fechamento_linha WHERE fechamento_id=? "
                                 "ORDER BY linha_id", fechamento_id):
            por_tomador[r["cnpj_tomador"]] = por_tomador.get(r["cnpj_tomador"], Decimal("0.00")) + Decimal(r["valor"])
        if sum(por_tomador.values(), Decimal("0.00")) != f.total:
            raise ValueError(f"linhas de {fechamento_id} não somam o total congelado")
        criadas = []
        for i, (cnpj, valor) in enumerate(sorted(por_tomador.items()), start=1):
            nota = self.emissor.emitir(cnpj, f.competencia, valor,
                                       f"Benefício medicamento {f.competencia} ({f.ref}, {f.hash_resultado[:12]})")
            cob = self.cobrador.cobrar(nota.numero, valor)
            fid = f"FAT-{f.contrato_id}-{f.competencia}-{i}"
            with self.repo.transacao() as con:
                con.execute("INSERT INTO fatura VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                            (fid, f.id, f.contrato_id, f.competencia, cnpj, str(valor), f.hash_resultado,
                             nota.numero, nota.protocolo, cob.nosso_numero, int(nota.simulado), por,
                             self.agora().isoformat(), "em_aberto", "0.00"))
            criadas.append(self.obter(fid))
        return criadas

    def simular_pagamento(self, fatura_id: str, cenario: CenarioPagamento) -> dict:
        fa = self.obter(fatura_id)
        self.banco.simular(fa["nosso_numero"], Decimal(fa["valor"]), cenario)
        return self.conciliar(fatura_id)

    def conciliar(self, fatura_id: str) -> dict:
        """Lê o extrato do banco para a cobrança e grava o que for novo. Idempotente."""
        fa = self.obter(fatura_id)
        with self.repo.transacao() as con:
            ja = {r[0] for r in con.execute("SELECT id FROM pagamento WHERE fatura_id=?", (fatura_id,))}
            for p in self.banco.pagamentos(fa["nosso_numero"]):
                if p.pagamento_id not in ja:
                    con.execute("INSERT INTO pagamento VALUES (?,?,?,?,?)",
                                (p.pagamento_id, fatura_id, str(p.valor), self.agora().isoformat(), int(p.simulado)))
            recebido = sum((Decimal(r[0]) for r in con.execute("SELECT valor FROM pagamento WHERE fatura_id=?",
                                                               (fatura_id,))), Decimal("0.00"))
            valor = Decimal(fa["valor"])
            situacao = ("em_aberto" if recebido == 0 else "quitada" if recebido == valor
                        else "parcial" if recebido < valor else "a_maior")
            con.execute("UPDATE fatura SET situacao=?, recebido=? WHERE id=?", (situacao, str(recebido), fatura_id))
        return self.obter(fatura_id)

    def obter(self, fatura_id: str) -> dict:
        r = self.repo.um("SELECT * FROM fatura WHERE id=?", fatura_id)
        if r is None:
            raise LookupError(fatura_id)
        d = dict(r)
        d["simulado"] = bool(d["simulado"])
        d["pagamentos"] = [dict(p) for p in self.repo.todos(
            "SELECT id, valor, recebido_em, simulado FROM pagamento WHERE fatura_id=? ORDER BY id", fatura_id)]
        d["saldo"] = str(Decimal(d["valor"]) - Decimal(d["recebido"]))
        d["ref"] = f"fatura:{fatura_id}"
        d["fechamento_ref"] = f"fechamento:{d['fechamento_id']}"
        return d

    def todas(self, contratos: set[str] | None = None) -> list[dict]:
        ids = [r["id"] for r in self.repo.todos("SELECT id, contrato_id FROM fatura ORDER BY contrato_id, competencia")
               if contratos is None or r["contrato_id"] in contratos]
        return [self.obter(i) for i in ids]
