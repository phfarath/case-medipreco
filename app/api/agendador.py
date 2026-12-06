"""Agendador do agente (revisão do D4, ponto 3): quem chama o `tick` sem ninguém apertar botão.

Simples de propósito, sem Celery nem Redis:
- Dentro da API: uma tarefa asyncio no ciclo de vida do FastAPI chama `Agente.tick()` a cada
  MEDIPRECO_AGENDADOR_SEGUNDOS (padrão 60 quando a API sobe por `uvicorn api.app:app`; 0 desliga).
- Fora da API (cron do sistema, job agendado da nuvem): `python -m api.agendador --uma-vez` roda uma vez e sai.

Duas camadas contra notificação duplicada:
1. Idempotência no domínio: cada efeito do tick (lembrete, escalonamento, prévia antes do fechamento) só acontece
   depois de inserir a sua chave em `workflow_execucao` (coluna UNIQUE). Rodar o tick duas vezes, ou em dois
   processos ao mesmo tempo, não manda a mesma mensagem duas vezes: o segundo INSERT falha e o efeito é pulado.
2. Arrendamento (lease) numa linha do SQLite: só um processo roda o tick por vez. Se a API subir com vários
   workers, ou se o cron e a API rodarem juntos, os outros pulam enquanto o arrendamento valer.

O tick olha o relógio de negócio (`Estado.agora`); o arrendamento e os carimbos usam o relógio real.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import socket
import time
import uuid
from datetime import timedelta
from pathlib import Path

log = logging.getLogger("medipreco.agendador")

ESQUEMA = """
CREATE TABLE IF NOT EXISTS agendador (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    dono TEXT, arrendado_ate TEXT,
    execucoes INTEGER NOT NULL DEFAULT 0, puladas INTEGER NOT NULL DEFAULT 0,
    ultima_inicio TEXT, ultima_fim TEXT, ultima_origem TEXT, ultimo_resultado TEXT, ultimo_erro TEXT
);
INSERT OR IGNORE INTO agendador (id) VALUES (1);
"""
ARRENDAMENTO = timedelta(minutes=5)


class Agendador:
    def __init__(self, agente, intervalo_s: float = 0, dono: str | None = None):
        self.ag = agente
        self.e = agente.e
        self.intervalo = float(intervalo_s or 0)
        self.dono = dono or f"{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex[:6]}"
        self.e.loja.con.executescript(ESQUEMA)

    @property
    def ativo(self) -> bool:
        return self.intervalo > 0

    def _arrendar(self) -> bool:
        agora = self.e.agora_real()
        with self.e.loja.transacao() as con:
            r = con.execute("SELECT dono, arrendado_ate FROM agendador WHERE id=1").fetchone()
            livre = r["arrendado_ate"] is None or r["arrendado_ate"] < agora.isoformat() or r["dono"] == self.dono
            if not livre:
                con.execute("UPDATE agendador SET puladas = puladas + 1 WHERE id=1")
                return False
            con.execute("UPDATE agendador SET dono=?, arrendado_ate=?, ultima_inicio=? WHERE id=1",
                        (self.dono, (agora + ARRENDAMENTO).isoformat(), agora.isoformat()))
            return True

    def uma_vez(self, origem: str = "agendador") -> dict:
        """Roda o tick se este processo conseguir o arrendamento. Nunca levanta exceção para o laço."""
        if not self._arrendar():
            return {"executado": False, "motivo": "outro processo está rodando o tick"}
        t0, resultado, erro = time.perf_counter(), None, None
        try:
            resultado = self.ag.tick()
        except Exception as ex:                       # o laço segue; o erro fica registrado e no log
            erro = f"{type(ex).__name__}: {ex}"
            log.exception("tick do agente falhou")
        fim = self.e.agora_real().isoformat()
        with self.e.loja.transacao() as con:
            con.execute("UPDATE agendador SET execucoes = execucoes + 1, ultima_fim=?, ultima_origem=?, "
                        "ultimo_resultado=?, ultimo_erro=?, arrendado_ate=NULL WHERE id=1 AND dono=?",
                        (fim, origem, json.dumps(resultado, ensure_ascii=False) if resultado is not None else None,
                         erro, self.dono))
        return {"executado": erro is None, "origem": origem, "resultado": resultado, "erro": erro,
                "ms": round((time.perf_counter() - t0) * 1000, 1)}

    async def laco(self) -> None:
        log.info("agendador do agente ligado: a cada %ss", self.intervalo)
        while True:
            trava = getattr(self, "trava", None)        # D6: a mesma trava das escritas da API
            if trava is None:
                self.uma_vez()
            else:
                async with trava:
                    self.uma_vez()
            await asyncio.sleep(self.intervalo)

    def status(self) -> dict:
        r = dict(self.e.loja.um("SELECT * FROM agendador WHERE id=1"))
        r["ultimo_resultado"] = json.loads(r["ultimo_resultado"]) if r["ultimo_resultado"] else None
        return {"ativo": self.ativo, "intervalo_segundos": self.intervalo, "este_processo": self.dono, **r}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Roda o relógio do agente (para cron ou job agendado).")
    p.add_argument("--uma-vez", action="store_true", help="roda um tick e sai (padrão)")
    p.add_argument("--laco", type=float, metavar="SEGUNDOS", help="fica rodando a cada N segundos")
    a = p.parse_args(argv)
    from billing.operacao.llm import cliente_do_ambiente
    from .agente import Agente
    from .servicos import Estado
    pasta = os.environ.get("MEDIPRECO_DADOS") or Path(__file__).resolve().parents[1] / "dados" / "workspace"
    est = Estado(pasta=Path(pasta))
    ag = Agendador(Agente(est, llm=cliente_do_ambiente()), a.laco or 0)
    if a.laco:
        asyncio.run(ag.laco())
        return 0
    r = ag.uma_vez(origem="cli")
    print(json.dumps(r, ensure_ascii=False))
    return 0 if r["executado"] or r.get("motivo") else 1


if __name__ == "__main__":
    raise SystemExit(main())
