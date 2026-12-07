"""Estado operacional persistente por organização (D4).

O "agente" de uma organização não é um processo de LLM rodando: é este conjunto de linhas no banco mais os
workflows em código que reagem a eventos e ao relógio (refinamento v2, 3.2). O LLM entra só quando precisa
redigir ou classificar texto livre, e tudo o que ele faz fica em `agente_chamada`.

Tabelas (no mesmo SQLite do workspace, para que uma mudança de lote e o registro dela entrem na mesma transação):
- atividade: o que alguém (cliente, operação, aprovação) precisa fazer, com prazo.
- conversa / mensagem: a conversa entre o RH e a Medipreço, que o agente pode abrir sozinho.
- workflow_execucao: cada execução de workflow, com chave única para não rodar duas vezes o mesmo gatilho.
- proposta_operacao: operação preparada pelo agente que só executa com duas pessoas (quem pede e quem aprova).
- agente_chamada: cada ferramenta, classificação, redação e verificação, com tokens, custo e latência.
- trilha: a linha do tempo de uma cadeia (do envio do arquivo até a mudança de valor), só com refs e agregados.

Nada aqui se apaga (triggers), e a aprovação de quem pediu é barrada no banco também.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from typing import Any

ESQUEMA = """
CREATE TABLE IF NOT EXISTS atividade (
    id TEXT PRIMARY KEY, org_id TEXT NOT NULL, tipo TEXT NOT NULL, titulo TEXT NOT NULL, detalhe TEXT NOT NULL,
    para TEXT NOT NULL CHECK (para IN ('cliente', 'operacao', 'aprovador')),
    status TEXT NOT NULL CHECK (status IN ('aberta', 'concluida', 'cancelada')),
    ref TEXT, cadeia TEXT, conversa_id TEXT, prazo TEXT, criada_em TEXT NOT NULL, concluida_em TEXT,
    concluida_por TEXT
);
CREATE TABLE IF NOT EXISTS conversa (
    id TEXT PRIMARY KEY, org_id TEXT NOT NULL, assunto TEXT NOT NULL, ref TEXT, cadeia TEXT,
    status TEXT NOT NULL CHECK (status IN ('aguardando_cliente', 'aguardando_operacao', 'aberta', 'encerrada')),
    iniciada_por TEXT NOT NULL CHECK (iniciada_por IN ('agente', 'cliente', 'operacao')),
    workflow TEXT, criada_em TEXT NOT NULL, atualizada_em TEXT NOT NULL, lembretes INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS mensagem (
    id INTEGER PRIMARY KEY AUTOINCREMENT, conversa_id TEXT NOT NULL REFERENCES conversa(id),
    autor_tipo TEXT NOT NULL CHECK (autor_tipo IN ('agente', 'cliente', 'operacao', 'sistema')),
    autor TEXT NOT NULL, texto TEXT NOT NULL, intencao TEXT, confianca REAL, flags TEXT NOT NULL DEFAULT '{}',
    dados TEXT NOT NULL DEFAULT '{}', redigida INTEGER NOT NULL DEFAULT 0, criada_em TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS workflow_execucao (
    id INTEGER PRIMARY KEY AUTOINCREMENT, workflow TEXT NOT NULL, org_id TEXT NOT NULL, chave TEXT NOT NULL UNIQUE,
    gatilho TEXT NOT NULL, ref TEXT, status TEXT NOT NULL CHECK (status IN ('em_andamento', 'aguardando', 'concluido',
    'cancelado')), passo TEXT NOT NULL, criada_em TEXT NOT NULL, atualizada_em TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS proposta_operacao (
    id TEXT PRIMARY KEY, org_id TEXT NOT NULL, tipo TEXT NOT NULL CHECK (tipo IN ('anular_lote')),
    ref TEXT NOT NULL, cadeia TEXT, motivo TEXT NOT NULL, conversa_id TEXT, evidencia TEXT NOT NULL DEFAULT '{}',
    impacto TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL CHECK (status IN ('proposta', 'solicitada', 'executada', 'rejeitada')),
    proposta_por TEXT NOT NULL, proposta_em TEXT NOT NULL, solicitada_por TEXT, solicitada_em TEXT,
    decidida_por TEXT, decidida_em TEXT, decisao_motivo TEXT
);
CREATE TABLE IF NOT EXISTS agente_chamada (
    id INTEGER PRIMARY KEY AUTOINCREMENT, org_id TEXT NOT NULL, conversa_id TEXT, workflow TEXT,
    tipo TEXT NOT NULL CHECK (tipo IN ('ferramenta', 'classificacao', 'redacao', 'verificacao')),
    nome TEXT NOT NULL, metodo TEXT NOT NULL, modelo TEXT, entrada TEXT NOT NULL DEFAULT '{}',
    resultado TEXT NOT NULL DEFAULT '{}', tokens_entrada INTEGER NOT NULL DEFAULT 0,
    tokens_saida INTEGER NOT NULL DEFAULT 0, custo_usd TEXT NOT NULL DEFAULT '0', latencia_ms REAL NOT NULL,
    ok INTEGER NOT NULL, erro TEXT, criada_em TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS trilha (
    id INTEGER PRIMARY KEY AUTOINCREMENT, org_id TEXT NOT NULL, cadeia TEXT NOT NULL, ref TEXT, tipo TEXT NOT NULL,
    descricao TEXT NOT NULL, dados TEXT NOT NULL DEFAULT '{}', autor TEXT NOT NULL, criada_em TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS trilha_cadeia ON trilha (cadeia, id);
CREATE TRIGGER IF NOT EXISTS mensagem_imutavel BEFORE UPDATE ON mensagem
    BEGIN SELECT RAISE(ABORT, 'mensagem é imutável'); END;
CREATE TRIGGER IF NOT EXISTS mensagem_sem_delete BEFORE DELETE ON mensagem
    BEGIN SELECT RAISE(ABORT, 'mensagem não se apaga'); END;
CREATE TRIGGER IF NOT EXISTS trilha_imutavel BEFORE UPDATE ON trilha
    BEGIN SELECT RAISE(ABORT, 'trilha é imutável'); END;
CREATE TRIGGER IF NOT EXISTS trilha_sem_delete BEFORE DELETE ON trilha
    BEGIN SELECT RAISE(ABORT, 'trilha não se apaga'); END;
CREATE TRIGGER IF NOT EXISTS chamada_imutavel BEFORE UPDATE ON agente_chamada
    BEGIN SELECT RAISE(ABORT, 'registro de chamada é imutável'); END;
CREATE TRIGGER IF NOT EXISTS chamada_sem_delete BEFORE DELETE ON agente_chamada
    BEGIN SELECT RAISE(ABORT, 'registro de chamada não se apaga'); END;
CREATE TRIGGER IF NOT EXISTS proposta_sem_delete BEFORE DELETE ON proposta_operacao
    BEGIN SELECT RAISE(ABORT, 'proposta não se apaga: rejeite'); END;
CREATE TRIGGER IF NOT EXISTS proposta_quatro_olhos BEFORE UPDATE ON proposta_operacao
    WHEN NEW.status = 'executada' AND (NEW.decidida_por IS NULL OR NEW.decidida_por = NEW.solicitada_por)
    BEGIN SELECT RAISE(ABORT, 'quem pediu a operação não pode aprová-la'); END;
CREATE TRIGGER IF NOT EXISTS proposta_final BEFORE UPDATE ON proposta_operacao
    WHEN OLD.status IN ('executada', 'rejeitada')
    BEGIN SELECT RAISE(ABORT, 'proposta já decidida'); END;
CREATE TRIGGER IF NOT EXISTS atividade_sem_delete BEFORE DELETE ON atividade
    BEGIN SELECT RAISE(ABORT, 'atividade não se apaga: cancele'); END;
CREATE TRIGGER IF NOT EXISTS conversa_sem_delete BEFORE DELETE ON conversa
    BEGIN SELECT RAISE(ABORT, 'conversa não se apaga: encerre'); END;
"""


def _j(v: Any) -> str:
    return json.dumps(v, ensure_ascii=False, default=str, sort_keys=True)


class RegistroOperacional:
    def __init__(self, con: sqlite3.Connection):
        self.con = con
        self.con.executescript(ESQUEMA)

    # ------------------------------------------------------------ leitura
    def um(self, sql: str, *a):
        r = self.con.execute(sql, a).fetchone()
        return dict(r) if r is not None else None

    def todos(self, sql: str, *a) -> list[dict]:
        return [dict(r) for r in self.con.execute(sql, a).fetchall()]

    def _novo_id(self, tabela: str, prefixo: str) -> str:
        n = self.con.execute(f"SELECT COUNT(*) FROM {tabela}").fetchone()[0] + 1
        return f"{prefixo}-{n:05d}"

    # ------------------------------------------------------------ escrita
    def workflow(self, workflow: str, org: str, chave: str, gatilho: str, ref: str | None, agora: datetime,
                 passo: str = "iniciado") -> int | None:
        """Registra o início; devolve None se esse gatilho já rodou (idempotência dos workflows)."""
        try:
            cur = self.con.execute(
                "INSERT INTO workflow_execucao (workflow, org_id, chave, gatilho, ref, status, passo, criada_em,"
                " atualizada_em) VALUES (?,?,?,?,?,?,?,?,?)",
                (workflow, org, chave, gatilho, ref, "em_andamento", passo, agora.isoformat(), agora.isoformat()))
        except sqlite3.IntegrityError:
            return None
        return cur.lastrowid

    def passo(self, wid: int, passo: str, status: str, agora: datetime) -> None:
        self.con.execute("UPDATE workflow_execucao SET passo=?, status=?, atualizada_em=? WHERE id=?",
                         (passo, status, agora.isoformat(), wid))

    def atividade(self, org: str, tipo: str, titulo: str, detalhe: str, para: str, agora: datetime,
                  ref: str | None = None, cadeia: str | None = None, conversa_id: str | None = None,
                  prazo: str | None = None) -> str:
        aid = self._novo_id("atividade", "ATV")
        self.con.execute("INSERT INTO atividade (id, org_id, tipo, titulo, detalhe, para, status, ref, cadeia,"
                         " conversa_id, prazo, criada_em) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                         (aid, org, tipo, titulo, detalhe, para, "aberta", ref, cadeia, conversa_id, prazo,
                          agora.isoformat()))
        return aid

    def concluir_atividades(self, *, ref: str, tipos: tuple[str, ...], por: str, agora: datetime,
                            status: str = "concluida") -> int:
        q = ",".join("?" * len(tipos))
        return self.con.execute(f"UPDATE atividade SET status=?, concluida_em=?, concluida_por=? WHERE ref=? AND "
                                f"status='aberta' AND tipo IN ({q})",
                                (status, agora.isoformat(), por, ref, *tipos)).rowcount

    def conversa(self, org: str, assunto: str, iniciada_por: str, agora: datetime, ref: str | None = None,
                 cadeia: str | None = None, workflow: str | None = None, status: str = "aberta") -> str:
        cid = self._novo_id("conversa", "CONV")
        self.con.execute("INSERT INTO conversa (id, org_id, assunto, ref, cadeia, status, iniciada_por, workflow,"
                         " criada_em, atualizada_em) VALUES (?,?,?,?,?,?,?,?,?,?)",
                         (cid, org, assunto, ref, cadeia, status, iniciada_por, workflow, agora.isoformat(),
                          agora.isoformat()))
        return cid

    def status_conversa(self, cid: str, status: str, agora: datetime, lembrete: bool = False) -> None:
        self.con.execute("UPDATE conversa SET status=?, atualizada_em=?, lembretes = lembretes + ? WHERE id=?",
                         (status, agora.isoformat(), 1 if lembrete else 0, cid))

    def mensagem(self, cid: str, autor_tipo: str, autor: str, texto: str, agora: datetime, intencao: str | None = None,
                 confianca: float | None = None, flags: dict | None = None, dados: dict | None = None,
                 redigida: bool = False) -> int:
        cur = self.con.execute("INSERT INTO mensagem (conversa_id, autor_tipo, autor, texto, intencao, confianca, flags,"
                               " dados, redigida, criada_em) VALUES (?,?,?,?,?,?,?,?,?,?)",
                               (cid, autor_tipo, autor, texto, intencao, confianca, _j(flags or {}), _j(dados or {}),
                                int(redigida), agora.isoformat()))
        self.con.execute("UPDATE conversa SET atualizada_em=? WHERE id=?", (agora.isoformat(), cid))
        return cur.lastrowid

    def proposta(self, org: str, tipo: str, ref: str, motivo: str, por: str, agora: datetime, cadeia: str | None,
                 conversa_id: str | None, evidencia: dict, impacto: dict) -> str:
        pid = self._novo_id("proposta_operacao", "OPR")
        self.con.execute("INSERT INTO proposta_operacao (id, org_id, tipo, ref, cadeia, motivo, conversa_id, evidencia,"
                         " impacto, status, proposta_por, proposta_em) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                         (pid, org, tipo, ref, cadeia, motivo, conversa_id, _j(evidencia), _j(impacto), "proposta",
                          por, agora.isoformat()))
        return pid

    def chamada(self, org: str, tipo: str, nome: str, metodo: str, latencia_ms: float, ok: bool, agora: datetime,
                conversa_id: str | None = None, workflow: str | None = None, modelo: str | None = None,
                entrada: dict | None = None, resultado: dict | None = None, tokens_entrada: int = 0,
                tokens_saida: int = 0, custo_usd: str = "0", erro: str | None = None) -> int:
        # Bancos D4 têm colunas NOT NULL. A disponibilidade fica no JSON já existente.
        if modelo and (tokens_entrada is None or tokens_saida is None):
            resultado = {**(resultado or {}), "tokens_indisponiveis": True}
        cur = self.con.execute(
            "INSERT INTO agente_chamada (org_id, conversa_id, workflow, tipo, nome, metodo, modelo, entrada, resultado,"
            " tokens_entrada, tokens_saida, custo_usd, latencia_ms, ok, erro, criada_em)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (org, conversa_id, workflow, tipo, nome, metodo, modelo, _j(entrada or {}), _j(resultado or {}),
             tokens_entrada or 0, tokens_saida or 0, custo_usd or "", round(latencia_ms, 3), int(ok), erro, agora.isoformat()))
        return cur.lastrowid

    def trilha(self, org: str, cadeia: str, tipo: str, descricao: str, autor: str, agora: datetime,
               ref: str | None = None, dados: dict | None = None) -> None:
        self.con.execute("INSERT INTO trilha (org_id, cadeia, ref, tipo, descricao, dados, autor, criada_em)"
                         " VALUES (?,?,?,?,?,?,?,?)",
                         (org, cadeia, ref, tipo, descricao, _j(dados or {}), autor, agora.isoformat()))

    # ------------------------------------------------------------ consultas prontas
    def trilha_de(self, cadeia: str) -> list[dict]:
        out = self.todos("SELECT * FROM trilha WHERE cadeia=? ORDER BY id", cadeia)
        for r in out:
            r["dados"] = json.loads(r["dados"])
        return out

    def mensagens(self, cid: str) -> list[dict]:
        out = self.todos("SELECT * FROM mensagem WHERE conversa_id=? ORDER BY id", cid)
        for r in out:
            r["flags"], r["dados"] = json.loads(r["flags"]), json.loads(r["dados"])
        return out

    def propostas(self, orgs: set[str], status: tuple[str, ...] | None = None) -> list[dict]:
        out = [r for r in self.todos("SELECT * FROM proposta_operacao ORDER BY proposta_em, id") if r["org_id"] in orgs
               and (status is None or r["status"] in status)]
        for r in out:
            r["evidencia"], r["impacto"] = json.loads(r["evidencia"]), json.loads(r["impacto"])
        return out

    def metricas(self, orgs: set[str]) -> dict:
        """Tracking sem plataforma: agregados de `agente_chamada` por tipo e método."""
        rows = [r for r in self.todos("SELECT * FROM agente_chamada ORDER BY id") if r["org_id"] in orgs]
        por: dict[tuple, dict] = {}
        for r in rows:
            k = (r["tipo"], r["metodo"], r["modelo"] or "")
            d = por.setdefault(k, {"tipo": r["tipo"], "metodo": r["metodo"], "modelo": r["modelo"], "chamadas": 0,
                                   "falhas": 0, "tokens_entrada": 0, "tokens_saida": 0, "custo_usd": 0.0,
                                   "latencias": []})
            d["chamadas"] += 1
            d["falhas"] += 0 if r["ok"] else 1
            d["tokens_entrada"] += r["tokens_entrada"]
            d["tokens_saida"] += r["tokens_saida"]
            d["custo_usd"] = (d["custo_usd"] + float(r["custo_usd"])
                              if r["custo_usd"] and d["custo_usd"] is not None else None)
            if json.loads(r["resultado"]).get("tokens_indisponiveis"):
                d["tokens_incompletos"] = True
            d["latencias"].append(r["latencia_ms"])
        out = []
        for d in por.values():
            lat = sorted(d.pop("latencias"))
            d["latencia_p50_ms"] = lat[len(lat) // 2]
            d["latencia_p95_ms"] = lat[min(len(lat) - 1, int(0.95 * len(lat)))]
            if d.pop("tokens_incompletos", False):
                d["tokens_entrada"] = d["tokens_saida"] = None
            if d["custo_usd"] is not None:
                d["custo_usd"] = f"{d['custo_usd']:.6f}"
            out.append(d)
        return {"chamadas": len(rows), "por_tipo": sorted(out, key=lambda x: (x["tipo"], x["metodo"])),
                "custo_total_usd": f"{sum(float(r['custo_usd']) for r in rows):.6f}" if all(r["custo_usd"] for r in rows) else None,
                "llm_chamadas": sum(1 for r in rows if r["modelo"])}
