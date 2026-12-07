"""Consultas do portal por diferentes organizações podem chegar ao mesmo tempo."""
from concurrent.futures import ThreadPoolExecutor

import pytest

from api.loja import Loja
from billing.fechamento.repositorio import Repositorio


@pytest.mark.parametrize("armazenamento", [Loja, Repositorio])
def test_leituras_paralelas_preservam_os_parametros(armazenamento):
    db = armazenamento()
    try:
        def consultar(numero):
            return [r["n"] for r in db.todos("SELECT ? AS n UNION ALL SELECT ?", numero, numero)]

        with ThreadPoolExecutor(max_workers=8) as pool:
            resultados = list(pool.map(consultar, range(100)))

        assert resultados == [[n, n] for n in range(100)]
    finally:
        db.con.close()
