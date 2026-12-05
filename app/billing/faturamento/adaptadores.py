"""Portas para os sistemas de fora (revisão do D3, ponto 2) e as implementações simuladas.

O kit não traz nota fiscal eletrônica, boleto nem extrato bancário. Em vez de inventar histórico, o fluxo fica
completo com adaptadores: o Billing Core só fala com estas três portas. Trocar o simulado pelo real (prefeitura
via provedor de NFS-e, banco ou gateway de cobrança, extrato/webhook do banco) não muda o resto do código.

Os simulados são deterministas (numeração sequencial, sem relógio próprio) e se identificam como simulados em
cada documento, para nunca serem confundidos com um documento fiscal ou bancário de verdade.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Literal, Protocol

CENARIOS_PAGAMENTO = ("integral", "parcial_metade", "duplicado", "nao_pago")
CenarioPagamento = Literal["integral", "parcial_metade", "duplicado", "nao_pago"]


@dataclass(frozen=True)
class NotaEmitida:
    numero: str
    protocolo: str
    simulado: bool


@dataclass(frozen=True)
class CobrancaGerada:
    nosso_numero: str
    linha_digitavel: str
    simulado: bool


@dataclass(frozen=True)
class PagamentoRecebido:
    pagamento_id: str
    nosso_numero: str
    valor: Decimal
    simulado: bool


class EmissorNota(Protocol):
    def emitir(self, tomador_cnpj: str, competencia: str, valor: Decimal, discriminacao: str) -> NotaEmitida: ...


class Cobrador(Protocol):
    def cobrar(self, nota_numero: str, valor: Decimal) -> CobrancaGerada: ...


class Banco(Protocol):
    def pagamentos(self, nosso_numero: str) -> list[PagamentoRecebido]: ...


class EmissorSimulado:
    def __init__(self):
        self.n = 0

    def emitir(self, tomador_cnpj, competencia, valor, discriminacao) -> NotaEmitida:
        self.n += 1
        return NotaEmitida(numero=f"SIM-NF-{self.n:05d}", protocolo=f"SIM-PROT-{self.n:05d}", simulado=True)


class CobradorSimulado:
    def __init__(self):
        self.n = 0

    def cobrar(self, nota_numero, valor) -> CobrancaGerada:
        self.n += 1
        return CobrancaGerada(nosso_numero=f"SIM-{self.n:08d}", linha_digitavel=f"00000.00000 SIMULADO {self.n:08d}",
                              simulado=True)


class BancoSimulado:
    """Extrato simulado. Um cenário escolhido entre opções fechadas (não existe campo de valor livre) gera os
    pagamentos daquela cobrança: integral, metade, em dobro ou nenhum. Serve para exercitar a conciliação."""

    def __init__(self):
        self._pag: dict[str, list[PagamentoRecebido]] = {}
        self.n = 0

    def simular(self, nosso_numero: str, valor_cobrado: Decimal, cenario: CenarioPagamento) -> list[PagamentoRecebido]:
        if cenario not in CENARIOS_PAGAMENTO:
            raise ValueError(f"cenário deve ser um de {CENARIOS_PAGAMENTO}")
        valores = {"integral": [valor_cobrado], "parcial_metade": [(valor_cobrado / 2).quantize(Decimal("0.01"))],
                   "duplicado": [valor_cobrado, valor_cobrado], "nao_pago": []}[cenario]
        novos = []
        for v in valores:
            self.n += 1
            novos.append(PagamentoRecebido(f"SIM-PAG-{self.n:05d}", nosso_numero, v, True))
        self._pag.setdefault(nosso_numero, []).extend(novos)
        return novos

    def pagamentos(self, nosso_numero: str) -> list[PagamentoRecebido]:
        return list(self._pag.get(nosso_numero, []))
