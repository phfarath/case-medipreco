"""Persistência dos fechamentos e ajustes (SQLite em dev; o mesmo SQL roda em Postgres com poucas trocas).

Imutabilidade garantida no banco, não só no código: gatilhos barram UPDATE e DELETE de fechamento aprovado,
das linhas e da memória congelada, de aprovações e de ajustes aplicados. Correção vira nova linha, nunca edição.

Revisão do D2 (PH, ponto 5), gatilhos novos:
- linha e memória só entram em fechamento 'proposto' (INSERT depois da aprovação é barrado);
- fechamento e ajuste nascem 'proposto', sem aprovador, congelamento ou nota;
- 'aprovado'/'rejeitado' só com o registro de aprovação gravado antes, com o proponente certo;
- ajuste só anda proposto → aprovado|rejeitado → (aprovado) → aplicado, e aplicado exige nota;
- aprovação não se apaga; quem pediu tem de ser quem propôs a entidade;
- autor, valores e hashes não mudam em nenhum estado.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

ESQUEMA = """
CREATE TABLE IF NOT EXISTS fechamento (
    id TEXT PRIMARY KEY,
    contrato_id TEXT NOT NULL, versao_contrato INTEGER NOT NULL, cliente TEXT NOT NULL,
    competencia TEXT NOT NULL, versao INTEGER NOT NULL,
    conhecimento_ate TEXT NOT NULL,
    params_hipotese_assinados TEXT NOT NULL,          -- JSON: hipóteses usadas, assinadas por quem aprova
    hash_entrada TEXT NOT NULL, hash_resultado TEXT NOT NULL, hash_memoria TEXT NOT NULL,
    total TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('proposto', 'substituido', 'aprovado')),
    proposto_por TEXT NOT NULL, proposto_em TEXT NOT NULL,
    aprovado_por TEXT, congelado_em TEXT,
    substitui TEXT REFERENCES fechamento(id), motivo TEXT,
    calculo_json TEXT NOT NULL,                       -- o Calculo inteiro (passos, parâmetros, vidas)
    UNIQUE (contrato_id, competencia, versao),
    CHECK (status <> 'aprovado' OR (aprovado_por IS NOT NULL AND aprovado_por <> proposto_por))
);
CREATE UNIQUE INDEX IF NOT EXISTS um_aprovado_por_competencia
    ON fechamento (contrato_id, competencia) WHERE status = 'aprovado';

CREATE TABLE IF NOT EXISTS fechamento_linha (
    fechamento_id TEXT NOT NULL REFERENCES fechamento(id), linha_id TEXT NOT NULL,
    cnpj_tomador TEXT NOT NULL, item TEXT NOT NULL, base_calculo TEXT NOT NULL,
    quantidade TEXT NOT NULL, valor_unitario TEXT, valor TEXT NOT NULL,
    clausulas TEXT NOT NULL, hipoteses TEXT NOT NULL,
    PRIMARY KEY (fechamento_id, linha_id)
);

CREATE TABLE IF NOT EXISTS memoria_linha (            -- refinamento v2, seção 5
    fechamento_id TEXT NOT NULL REFERENCES fechamento(id), linha_id TEXT NOT NULL,
    ref_opaca TEXT NOT NULL,                          -- o que pode sair para um LLM
    pessoa_id TEXT NOT NULL,                          -- fica no banco; nunca sai
    conceito TEXT NOT NULL, quantidade TEXT NOT NULL, unidade TEXT NOT NULL,
    eventos_ref TEXT NOT NULL,
    PRIMARY KEY (fechamento_id, linha_id, ref_opaca)
);

CREATE TABLE IF NOT EXISTS aprovacao (
    id TEXT PRIMARY KEY, acao TEXT NOT NULL, entidade_ref TEXT NOT NULL,
    solicitado_por TEXT NOT NULL, aprovado_por TEXT NOT NULL, decidido_em TEXT NOT NULL,
    decisao TEXT NOT NULL CHECK (decisao IN ('aprovado', 'rejeitado')), motivo TEXT,
    CHECK (lower(trim(solicitado_por)) <> lower(trim(aprovado_por)))
);

CREATE TABLE IF NOT EXISTS ajuste (
    id TEXT PRIMARY KEY, contrato_id TEXT NOT NULL, cliente TEXT NOT NULL,
    competencia_origem TEXT NOT NULL, competencia_destino TEXT,
    componente TEXT NOT NULL CHECK (componente IN ('exec', 'metodo', 'janela', 'retro', '4.4')),
    motivo TEXT NOT NULL, valor TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('proposto', 'aprovado', 'aplicado', 'rejeitado')),
    idempotency_key TEXT NOT NULL UNIQUE,
    fechamento_origem TEXT REFERENCES fechamento(id),
    evidencias TEXT NOT NULL,                         -- JSON: refs (componente, cálculos, nota)
    hipoteses TEXT NOT NULL,                          -- JSON: hipóteses de que o valor depende
    proposto_por TEXT NOT NULL, proposto_em TEXT NOT NULL,
    nota_destino TEXT, aplicado_em TEXT
);

CREATE TRIGGER IF NOT EXISTS fechamento_aprovado_imutavel BEFORE UPDATE ON fechamento
    WHEN OLD.status IN ('aprovado', 'substituido')
    BEGIN SELECT RAISE(ABORT, 'fechamento aprovado ou substituído é imutável'); END;
CREATE TRIGGER IF NOT EXISTS fechamento_sem_delete BEFORE DELETE ON fechamento
    BEGIN SELECT RAISE(ABORT, 'fechamento não se apaga'); END;
CREATE TRIGGER IF NOT EXISTS linha_imutavel BEFORE UPDATE ON fechamento_linha
    BEGIN SELECT RAISE(ABORT, 'linha de fechamento é imutável'); END;
CREATE TRIGGER IF NOT EXISTS linha_sem_delete BEFORE DELETE ON fechamento_linha
    BEGIN SELECT RAISE(ABORT, 'linha de fechamento não se apaga'); END;
CREATE TRIGGER IF NOT EXISTS memoria_imutavel BEFORE UPDATE ON memoria_linha
    BEGIN SELECT RAISE(ABORT, 'memória congelada é imutável'); END;
CREATE TRIGGER IF NOT EXISTS memoria_sem_delete BEFORE DELETE ON memoria_linha
    BEGIN SELECT RAISE(ABORT, 'memória congelada não se apaga'); END;
CREATE TRIGGER IF NOT EXISTS aprovacao_imutavel BEFORE UPDATE ON aprovacao
    BEGIN SELECT RAISE(ABORT, 'aprovação é imutável'); END;
CREATE TRIGGER IF NOT EXISTS ajuste_terminal_imutavel BEFORE UPDATE ON ajuste
    WHEN OLD.status IN ('aplicado', 'rejeitado')
    BEGIN SELECT RAISE(ABORT, 'ajuste aplicado ou rejeitado é imutável'); END;
CREATE TRIGGER IF NOT EXISTS ajuste_valor_fixo BEFORE UPDATE OF valor, componente, competencia_origem, idempotency_key ON ajuste
    BEGIN SELECT RAISE(ABORT, 'valor e origem do ajuste não mudam: proponha outro'); END;
CREATE TRIGGER IF NOT EXISTS ajuste_sem_delete BEFORE DELETE ON ajuste
    BEGIN SELECT RAISE(ABORT, 'ajuste não se apaga'); END;

-- revisão do D2, ponto 5 --------------------------------------------------------------------------------
CREATE TRIGGER IF NOT EXISTS linha_so_em_proposto BEFORE INSERT ON fechamento_linha
    WHEN (SELECT status FROM fechamento WHERE id = NEW.fechamento_id) IS NOT 'proposto'
    BEGIN SELECT RAISE(ABORT, 'linha só entra em fechamento proposto'); END;
CREATE TRIGGER IF NOT EXISTS memoria_so_em_proposto BEFORE INSERT ON memoria_linha
    WHEN (SELECT status FROM fechamento WHERE id = NEW.fechamento_id) IS NOT 'proposto'
    BEGIN SELECT RAISE(ABORT, 'memória só entra em fechamento proposto'); END;
CREATE TRIGGER IF NOT EXISTS fechamento_nasce_proposto BEFORE INSERT ON fechamento
    WHEN NEW.status <> 'proposto' OR NEW.aprovado_por IS NOT NULL OR NEW.congelado_em IS NOT NULL
    BEGIN SELECT RAISE(ABORT, 'fechamento nasce proposto'); END;
CREATE TRIGGER IF NOT EXISTS fechamento_campos_fixos BEFORE UPDATE OF id, contrato_id, versao_contrato, cliente,
    competencia, versao, conhecimento_ate, params_hipotese_assinados, hash_entrada, hash_resultado, hash_memoria,
    total, proposto_por, proposto_em, substitui, motivo, calculo_json ON fechamento
    BEGIN SELECT RAISE(ABORT, 'conteúdo e autor do fechamento não mudam: proponha nova versão'); END;
CREATE TRIGGER IF NOT EXISTS fechamento_aprovacao_registrada BEFORE UPDATE OF status ON fechamento
    WHEN NEW.status = 'aprovado' AND NOT EXISTS (
        SELECT 1 FROM aprovacao WHERE entidade_ref = 'fechamento:' || NEW.id AND decisao = 'aprovado'
           AND aprovado_por = NEW.aprovado_por AND solicitado_por = OLD.proposto_por)
    BEGIN SELECT RAISE(ABORT, 'fechamento só é aprovado com registro de aprovação'); END;
CREATE TRIGGER IF NOT EXISTS fechamento_transicao BEFORE UPDATE OF status ON fechamento
    WHEN NOT (OLD.status = NEW.status OR (OLD.status = 'proposto' AND NEW.status IN ('aprovado', 'substituido')))
    BEGIN SELECT RAISE(ABORT, 'transição de fechamento inválida'); END;
CREATE TRIGGER IF NOT EXISTS aprovacao_sem_delete BEFORE DELETE ON aprovacao
    BEGIN SELECT RAISE(ABORT, 'aprovação não se apaga'); END;
CREATE TRIGGER IF NOT EXISTS aprovacao_confere_entidade BEFORE INSERT ON aprovacao
    WHEN NOT (
        (NEW.entidade_ref LIKE 'fechamento:%' AND EXISTS (SELECT 1 FROM fechamento
            WHERE 'fechamento:' || id = NEW.entidade_ref AND status = 'proposto' AND proposto_por = NEW.solicitado_por))
     OR (NEW.entidade_ref LIKE 'ajuste:%' AND EXISTS (SELECT 1 FROM ajuste
            WHERE 'ajuste:' || id = NEW.entidade_ref AND status = 'proposto' AND proposto_por = NEW.solicitado_por)))
    BEGIN SELECT RAISE(ABORT, 'aprovação precisa de entidade proposta e do proponente certo'); END;
CREATE TRIGGER IF NOT EXISTS ajuste_nasce_proposto BEFORE INSERT ON ajuste
    WHEN NEW.status <> 'proposto' OR NEW.nota_destino IS NOT NULL OR NEW.aplicado_em IS NOT NULL
      OR NEW.competencia_destino IS NOT NULL
    BEGIN SELECT RAISE(ABORT, 'ajuste nasce proposto, sem nota'); END;
CREATE TRIGGER IF NOT EXISTS ajuste_campos_fixos BEFORE UPDATE OF id, contrato_id, cliente, motivo, fechamento_origem,
    evidencias, hipoteses, proposto_por, proposto_em ON ajuste
    BEGIN SELECT RAISE(ABORT, 'conteúdo e autor do ajuste não mudam: proponha outro'); END;
CREATE TRIGGER IF NOT EXISTS ajuste_transicao BEFORE UPDATE OF status ON ajuste
    WHEN NOT (OLD.status = NEW.status
           OR (OLD.status = 'proposto' AND NEW.status IN ('aprovado', 'rejeitado') AND EXISTS (
               SELECT 1 FROM aprovacao WHERE entidade_ref = 'ajuste:' || NEW.id AND decisao = NEW.status))
           OR (OLD.status = 'aprovado' AND NEW.status = 'aplicado' AND NEW.nota_destino IS NOT NULL
               AND NEW.aplicado_em IS NOT NULL AND NEW.competencia_destino IS NOT NULL))
    BEGIN SELECT RAISE(ABORT, 'transição de ajuste inválida'); END;
CREATE TRIGGER IF NOT EXISTS ajuste_nota_so_ao_aplicar BEFORE UPDATE OF nota_destino, aplicado_em, competencia_destino
    ON ajuste WHEN NEW.status <> 'aplicado'
    BEGIN SELECT RAISE(ABORT, 'nota de destino só entra ao aplicar'); END;
"""


class Repositorio:
    def __init__(self, caminho: str | Path = ":memory:"):
        # timeout: duas conexões no mesmo arquivo esperam a vez em vez de falhar com "database is locked"
        # A API compartilha a conexão entre threads. Cada leitura precisa do próprio statement
        # preparado para que consultas simultâneas preservem os parâmetros no Python 3.12.
        self.con = sqlite3.connect(str(caminho), isolation_level=None, timeout=30,
                                   check_same_thread=False, cached_statements=0)
        self.con.row_factory = sqlite3.Row
        self.con.execute("PRAGMA foreign_keys = ON")
        self.con.executescript(ESQUEMA)

    def transacao(self):
        return _Transacao(self.con)

    def um(self, sql: str, *args) -> sqlite3.Row | None:
        return self.con.execute(sql, args).fetchone()

    def todos(self, sql: str, *args) -> list[sqlite3.Row]:
        return self.con.execute(sql, args).fetchall()


class _Transacao:
    def __init__(self, con):
        self.con = con

    def __enter__(self):
        self.con.execute("BEGIN IMMEDIATE")
        return self.con

    def __exit__(self, tipo, *_):
        self.con.execute("ROLLBACK" if tipo else "COMMIT")
        return False
