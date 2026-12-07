"""Armazém do workspace (SQLite em dev): lotes recebidos, linhas, eventos aceitos, pendências, contestações e
idempotência das escritas (refinamento v2, 3.3: tabelas `lote` e `lote_linha`).

O payload de cada linha fica REDIGIDO: guardamos o que é preciso para o RH corrigir a linha (campos e motivo),
mas o pessoa_id aparece só nos eventos aceitos, que são a base de cálculo. Lote e pendência não se apagam.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

ESQUEMA = """
CREATE TABLE IF NOT EXISTS lote (
    id TEXT PRIMARY KEY, org_id TEXT NOT NULL, origem TEXT NOT NULL, arquivo_nome TEXT NOT NULL,
    arquivo_hash TEXT NOT NULL, recebido_em TEXT NOT NULL, recebido_por TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('recebido', 'validando', 'aceito', 'parcialmente_aceito', 'rejeitado',
                                           'suspeito', 'confirmado', 'anulado')),
    linhas_total INTEGER NOT NULL DEFAULT 0, aceitas INTEGER NOT NULL DEFAULT 0, rejeitadas INTEGER NOT NULL DEFAULT 0,
    corrigidas INTEGER NOT NULL DEFAULT 0, placar_suspeita REAL, motivos_suspeita TEXT NOT NULL DEFAULT '[]',
    UNIQUE (org_id, arquivo_hash)
);
CREATE TABLE IF NOT EXISTS lote_linha (
    lote_id TEXT NOT NULL REFERENCES lote(id), numero INTEGER NOT NULL,
    payload_redigido TEXT NOT NULL, status TEXT NOT NULL CHECK (status IN ('aceita', 'rejeitada', 'corrigida')),
    motivo_rejeicao TEXT, campo TEXT, evento_id INTEGER,
    PRIMARY KEY (lote_id, numero)
);
CREATE TABLE IF NOT EXISTS evento_aceito (
    evento_id INTEGER PRIMARY KEY, lote_id TEXT NOT NULL REFERENCES lote(id), numero INTEGER NOT NULL,
    pessoa_id TEXT NOT NULL, tipo_pessoa TEXT NOT NULL, titular_id TEXT, cnpj TEXT NOT NULL,
    tipo_evento TEXT NOT NULL, plano TEXT NOT NULL, processado_em TEXT NOT NULL, informado_em TEXT NOT NULL,
    origem TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS pendencia (
    id TEXT PRIMARY KEY, org_id TEXT NOT NULL, para TEXT NOT NULL CHECK (para IN ('cliente', 'operacao')),
    tipo TEXT NOT NULL, ref TEXT, titulo TEXT NOT NULL, detalhe TEXT NOT NULL, campos TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL CHECK (status IN ('aberta', 'resolvida')), criada_em TEXT NOT NULL,
    resolvida_em TEXT, resolvida_por TEXT
);
CREATE TABLE IF NOT EXISTS contestacao (
    id TEXT PRIMARY KEY, org_id TEXT NOT NULL, ref TEXT NOT NULL, motivo TEXT NOT NULL,
    criada_por TEXT NOT NULL, criada_em TEXT NOT NULL, pendencia_id TEXT NOT NULL REFERENCES pendencia(id)
);
CREATE TABLE IF NOT EXISTS idempotencia (
    chave TEXT NOT NULL, usuario TEXT NOT NULL, rota TEXT NOT NULL, corpo_hash TEXT NOT NULL,
    status INTEGER NOT NULL, resposta TEXT NOT NULL, criada_em TEXT NOT NULL,
    PRIMARY KEY (usuario, rota, chave)
);
CREATE TRIGGER IF NOT EXISTS lote_sem_delete BEFORE DELETE ON lote
    BEGIN SELECT RAISE(ABORT, 'lote não se apaga: anule'); END;
CREATE TRIGGER IF NOT EXISTS linha_lote_sem_delete BEFORE DELETE ON lote_linha
    BEGIN SELECT RAISE(ABORT, 'linha de lote não se apaga'); END;
CREATE TRIGGER IF NOT EXISTS evento_aceito_imutavel BEFORE UPDATE ON evento_aceito
    BEGIN SELECT RAISE(ABORT, 'evento aceito é imutável: envie outro evento'); END;
CREATE TRIGGER IF NOT EXISTS evento_aceito_sem_delete BEFORE DELETE ON evento_aceito
    BEGIN SELECT RAISE(ABORT, 'evento aceito não se apaga'); END;
CREATE TRIGGER IF NOT EXISTS pendencia_sem_delete BEFORE DELETE ON pendencia
    BEGIN SELECT RAISE(ABORT, 'pendência não se apaga: resolva'); END;
"""


class Loja:
    def __init__(self, caminho: str | Path = ":memory:"):
        # A API compartilha a conexão entre threads. Cada leitura precisa do próprio statement
        # preparado para que consultas simultâneas preservem os parâmetros no Python 3.12.
        self.con = sqlite3.connect(str(caminho), isolation_level=None, timeout=30,
                                   check_same_thread=False, cached_statements=0)
        self.con.row_factory = sqlite3.Row
        self.con.execute("PRAGMA foreign_keys = ON")
        self.con.executescript(ESQUEMA)
        self.versao = 0                     # sobe a cada evento aceito: invalida a base efetiva em cache

    def transacao(self):
        return _Transacao(self)

    def um(self, sql: str, *args):
        return self.con.execute(sql, args).fetchone()

    def todos(self, sql: str, *args):
        return self.con.execute(sql, args).fetchall()

    def proximo(self, tabela: str, prefixo: str, con=None) -> str:
        n = (con or self.con).execute(f"SELECT COUNT(*) FROM {tabela}").fetchone()[0] + 1
        return f"{prefixo}-{n:05d}"

    # idempotência das escritas (refinamento v2: toda escrita carrega idempotency_key)
    # Revisão do D3, ponto 7: a chave é RESERVADA numa transação antes da operação rodar. Antes, olhávamos se
    # havia resposta, rodávamos a operação e só então gravávamos; dois pedidos com a mesma chave em processos
    # diferentes podiam passar os dois pela verificação e criar duas contestações.
    EM_ANDAMENTO = 0

    def reservar(self, usuario: str, rota: str, chave: str, corpo_hash: str, agora: str):
        """('nova', None) quando este pedido ganhou a chave; senão ('repetida', (status, resposta)) para devolver."""
        with self.transacao() as con:
            r = con.execute("SELECT corpo_hash, status, resposta FROM idempotencia WHERE usuario=? AND rota=? AND chave=?",
                            (usuario, rota, chave)).fetchone()
            if r is None:
                con.execute("INSERT INTO idempotencia VALUES (?,?,?,?,?,?,?)",
                            (chave, usuario, rota, corpo_hash, self.EM_ANDAMENTO, "", agora))
                return "nova", None
        if r["corpo_hash"] != corpo_hash:
            return "repetida", (409, {"detail": "Idempotency-Key já usada com outro conteúdo"})
        if r["status"] == self.EM_ANDAMENTO:
            return "repetida", (409, {"detail": "uma escrita com esta Idempotency-Key ainda está em andamento; "
                                                "repita em instantes"})
        return "repetida", (r["status"], json.loads(r["resposta"]))

    def concluir(self, usuario, rota, chave, status: int, resposta) -> None:
        self.con.execute("UPDATE idempotencia SET status=?, resposta=? WHERE usuario=? AND rota=? AND chave=? AND status=?",
                         (status, json.dumps(resposta, default=str), usuario, rota, chave, self.EM_ANDAMENTO))

    def liberar(self, usuario, rota, chave) -> None:
        """A operação falhou sem efeito (erro de validação ou exceção): a chave volta a ficar livre."""
        self.con.execute("DELETE FROM idempotencia WHERE usuario=? AND rota=? AND chave=? AND status=?",
                         (usuario, rota, chave, self.EM_ANDAMENTO))

    def ja_respondido(self, usuario: str, rota: str, chave: str, corpo_hash: str):
        r = self.um("SELECT * FROM idempotencia WHERE usuario=? AND rota=? AND chave=?", usuario, rota, chave)
        if r is None or r["status"] == self.EM_ANDAMENTO:
            return None
        if r["corpo_hash"] != corpo_hash:
            return (409, {"detail": "Idempotency-Key já usada com outro conteúdo"})
        return (r["status"], json.loads(r["resposta"]))


class _Transacao:
    def __init__(self, loja):
        self.loja = loja

    def __enter__(self):
        self.loja.con.execute("BEGIN IMMEDIATE")
        return self.loja.con

    def __exit__(self, tipo, *_):
        self.loja.con.execute("ROLLBACK" if tipo else "COMMIT")
        return False
