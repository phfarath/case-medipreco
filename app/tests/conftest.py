import sys
from datetime import date, datetime
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))

from billing.base import BaseVidas, Evento, Pessoa, carregar_base, carregar_notas  # noqa: E402
from billing.core import carregar_contratos  # noqa: E402

AURORA = "41.220.871/0001-16"
BRAVO = "52.907.316/0001-75"
DELTA = "60.184.533/0001-10"
FARO = "71.403.268/0001-22"
ESTRELA = ["27.645.190/0001-60", "27.645.190/0002-41"]
CEDRO = ["33.718.402/0001-95", "33.722.817/0001-32", "33.727.529/0001-70"]
CLIENTE = {AURORA: "Aurora Logística", BRAVO: "Bravo Tecnologia", DELTA: "Delta Benefícios", FARO: "Faro Serviços",
           **{c: "Estrela Indústria" for c in ESTRELA}, **{c: "Grupo Cedro" for c in CEDRO}}


def dt(s: str) -> datetime:
    return datetime.fromisoformat(s if len(s) > 10 else s + " 00:00:00")


class Sintetica:
    """Monta uma BaseVidas pequena: ev('p1', AURORA, 'entrada', informado='2026-10-10', processado='2026-10-10 09:00')."""

    def __init__(self):
        self.eventos: list[Evento] = []
        self.pessoas: dict[str, Pessoa] = {}
        self._id = 0

    def pessoa(self, pid, tipo="titular", titular=None):
        self.pessoas[pid] = Pessoa(pid, tipo, titular)
        return self

    def ev(self, pid, cnpj, tipo, informado, processado=None, plano="Base", origem="portal_rh", lote=None):
        self._id += 1
        if pid not in self.pessoas:
            self.pessoa(pid)
        proc = dt(processado or informado + " 09:00")
        lote = lote or f"{origem}:{CLIENTE[cnpj]}:{proc.date().isoformat()}"
        self.eventos.append(Evento(self._id, pid, cnpj, tipo, plano, proc, date.fromisoformat(informado), origem, lote))
        return self

    def base(self, anulacoes=(), reversoes=()):
        return BaseVidas(self.eventos, self.pessoas, CLIENTE, anulacoes, reversoes)


@pytest.fixture
def sint():
    return Sintetica()


@pytest.fixture(scope="session")
def contratos():
    return carregar_contratos()


@pytest.fixture(scope="session")
def base_real():
    return carregar_base()


@pytest.fixture(scope="session")
def notas():
    return carregar_notas()


@pytest.fixture(scope="session")
def conciliacao_real(notas, contratos, base_real):
    """Conciliação completa (com a grade de hipóteses) das notas reais: ~12 s, calculada uma vez por sessão."""
    from billing.conciliacao import conciliar
    return conciliar(notas, contratos, base_real)

